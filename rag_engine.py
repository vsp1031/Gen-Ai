import io
import os
import re
import uuid
from typing import Any, Dict, List

import chromadb
import pandas as pd
from dotenv import load_dotenv
from langchain.schema import Document
from langchain.text_splitter import RecursiveCharacterTextSplitter
from langchain_google_genai import ChatGoogleGenerativeAI, GoogleGenerativeAIEmbeddings
from pypdf import PdfReader

load_dotenv()

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3-flash-preview")
GEMINI_EMBEDDING_MODEL = os.getenv("GEMINI_EMBEDDING_MODEL", "gemini-embedding-001")
CHROMA_PERSIST_DIR = os.getenv("CHROMA_PERSIST_DIR", "./chroma_store")

_chroma_client = chromadb.PersistentClient(path=CHROMA_PERSIST_DIR)
_collection = _chroma_client.get_or_create_collection(name="tmbill_360_departments", metadata={"hnsw:space": "cosine"})


def _get_embeddings_model() -> GoogleGenerativeAIEmbeddings:
    return GoogleGenerativeAIEmbeddings(model=GEMINI_EMBEDDING_MODEL, google_api_key=GEMINI_API_KEY)


def _get_llm() -> ChatGoogleGenerativeAI:
    return ChatGoogleGenerativeAI(model=GEMINI_MODEL, google_api_key=GEMINI_API_KEY, temperature=0.1)


def parse_file_to_documents(file_bytes: bytes, filename: str, departments: List[str], doc_id: str) -> List[Document]:
    lower = filename.lower()
    base_title = os.path.splitext(filename)[0].replace("_", " ").strip()
    docs: List[Document] = []
    if lower.endswith((".xlsx", ".xls", ".csv")):
        df = pd.read_csv(io.BytesIO(file_bytes)) if lower.endswith(".csv") else pd.read_excel(io.BytesIO(file_bytes))
        df = df.fillna("")
        for row_idx, row in df.iterrows():
            pairs = [f"{str(col).strip()}: {str(row[col]).strip()}" for col in df.columns if str(row[col]).strip()]
            if not pairs:
                continue
            row_text = f"[{base_title}] " + " | ".join(pairs)
            for dept in departments:
                docs.append(Document(page_content=row_text, metadata={"doc_id": doc_id, "filename": filename, "department": dept, "is_spreadsheet": True, "row_index": int(row_idx)}))
        return docs

    if lower.endswith(".pdf"):
        reader = PdfReader(io.BytesIO(file_bytes))
        raw_text = "\n\n".join([page.extract_text() or "" for page in reader.pages]).strip()
    else:
        raw_text = file_bytes.decode("utf-8", errors="ignore").strip()
    if not raw_text:
        return []

    chunks = RecursiveCharacterTextSplitter(chunk_size=520, chunk_overlap=80).split_text(raw_text)
    for idx, chunk in enumerate(chunks):
        for dept in departments:
            docs.append(Document(page_content=f"[{base_title}] {chunk}", metadata={"doc_id": doc_id, "filename": filename, "department": dept, "is_spreadsheet": False, "chunk_index": idx}))
    return docs


def ingest_file_into_departments(file_bytes: bytes, filename: str, departments: List[str]) -> Dict[str, Any]:
    doc_id = f"DOC-{uuid.uuid4().hex[:10].upper()}"
    lc_docs = parse_file_to_documents(file_bytes, filename, departments, doc_id)
    if not lc_docs:
        raise ValueError(f"No readable content extracted from '{filename}'.")
    texts = [d.page_content for d in lc_docs]
    vectors = _get_embeddings_model().embed_documents(texts)
    ids = [f"{doc_id}_{d.metadata['department']}_{i}" for i, d in enumerate(lc_docs)]
    _collection.add(ids=ids, embeddings=vectors, documents=texts, metadatas=[d.metadata for d in lc_docs])
    return {"doc_id": doc_id, "filename": filename, "departments": departments, "chunk_count": max(1, len(lc_docs) // max(1, len(departments)))}


def delete_document_vectors(doc_id: str) -> None:
    _collection.delete(where={"doc_id": doc_id})


def format_spreadsheet_row_multiline(text: str) -> str:
    cleaned = re.sub(r"^\[[^\]]+\]\s*", "", text).strip()
    if " | " not in cleaned:
        return cleaned
    lines = []
    for part in cleaned.split(" | "):
        part = part.strip()
        if ":" in part:
            col, val = part.split(":", 1)
            lines.append(f"**{col.strip()}:** {val.strip()}")
        elif part:
            lines.append(part)
    return "\n".join(lines)


def query_department_rag(question: str, department: str) -> Dict[str, Any]:
    clean_q = re.sub(r"\[Notebook sources\][\s\S]*$", "", question or "").strip()
    query_vec = _get_embeddings_model().embed_query(clean_q)
    results = _collection.query(query_embeddings=[query_vec], n_results=4, where={"department": department}, include=["documents", "metadatas", "distances"])
    docs = (results.get("documents") or [[]])[0]
    metas = (results.get("metadatas") or [[]])[0]
    distances = (results.get("distances") or [[]])[0]
    if not docs:
        return {"status": "QUERY_MISS", "answer": f"I do not have information on that in the {department} knowledge base.", "cosine_similarity": 0.0}
    top_similarity = max(0.0, 1.0 - float(distances[0]))
    if top_similarity < 0.35:
        return {"status": "QUERY_MISS", "answer": f"I do not have information on that in the {department} knowledge base.", "cosine_similarity": round(top_similarity, 4)}
    if metas and metas[0].get("is_spreadsheet"):
        return {"status": "SUCCESS", "answer": "\n\n---\n\n".join([format_spreadsheet_row_multiline(d) for d in docs[:3]]), "cosine_similarity": round(top_similarity, 4)}
    context_block = "\n\n".join(docs[:3])
    prompt = f"You are TMBill 360 assistant for the {department} department. Answer strictly from the verified context below. Do not mention internal file names.\n\nContext:\n{context_block}\n\nQuestion: {clean_q}"
    ai_msg = _get_llm().invoke(prompt)
    return {"status": "SUCCESS", "answer": ai_msg.content.strip(), "cosine_similarity": round(top_similarity, 4)}
