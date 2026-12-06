import io
import os
import uuid
from typing import List

import pandas as pd
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel

from database import (
    append_user_chat_message,
    authenticate_user,
    clear_user_chat_history,
    delete_document_record,
    get_user_chat_history,
    get_user_db_stats,
    init_db,
    init_user_db,
    list_audit_logs,
    list_departments,
    list_documents,
    list_users,
    log_audit,
    register_document,
    update_user_name_and_department,
    upsert_user,
)
from rag_engine import (
    delete_document_vectors,
    ingest_file_into_departments,
    query_department_rag,
)

init_db()

APP_VERSION = os.getenv("APP_VERSION", "v0.1")

app = FastAPI(title="TMBill 360 Enterprise RAG API", version=APP_VERSION.lstrip("v"))

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class LoginRequest(BaseModel):
    identifier: str
    password: str
    mode: str = "admin"


class SingleUserRequest(BaseModel):
    name: str
    email: str
    password: str
    department: str


class UpdateUserRequest(BaseModel):
    name: str
    department: str


class RagQueryRequest(BaseModel):
    question: str
    department: str
    user_id: str = "USR-GUEST"
    actor_email: str = "user@tmbill.com"


@app.get("/health")
def health_check():
    return {"status": "healthy", "service": "TMBill 360", "version": APP_VERSION}


@app.get("/", include_in_schema=False)
def serve_exact_web_ui():
    html_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "index.html")
    if not os.path.exists(html_path):
        raise HTTPException(status_code=404, detail="index.html not found.")
    return FileResponse(html_path, media_type="text/html")


@app.post("/auth/login")
def login(req: LoginRequest):
    user = authenticate_user(req.identifier, req.password)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid username/email or password.")
    if req.mode == "admin" and user["role"] != "admin":
        raise HTTPException(status_code=403, detail="Admin role required.")
    if req.mode == "user" and user["role"] == "admin":
        raise HTTPException(status_code=403, detail="Switch to Admin login mode.")
    db_path = init_user_db(user["id"], user["email"], user["department"])
    log_audit(user["email"], user["role"], user["department"], "USER_LOGIN", f"Signed in (User DB: {db_path})")
    return {"user": user, "user_db": get_user_db_stats(user["id"])}


@app.get("/user/{user_id}/history")
def fetch_user_history(user_id: str):
    return {"user_db": get_user_db_stats(user_id), "history": get_user_chat_history(user_id)}


@app.delete("/user/{user_id}/history")
def reset_user_history(user_id: str):
    clear_user_chat_history(user_id)
    return {"cleared": True, "user_db": get_user_db_stats(user_id)}


@app.get("/admin/departments")
def get_departments():
    return {"departments": list_departments()}


@app.get("/admin/documents")
def get_documents():
    return {"documents": list_documents()}


@app.post("/admin/documents/upload")
async def upload_document(file: UploadFile = File(...), departments: str = Form(...)):
    dept_list: List[str] = [d.strip() for d in departments.split(",") if d.strip()]
    if not dept_list:
        raise HTTPException(status_code=400, detail="At least one department must be selected.")
    raw_bytes = await file.read()
    try:
        result = ingest_file_into_departments(raw_bytes, file.filename, dept_list)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    ext = os.path.splitext(file.filename)[1].lstrip(".").upper() or "DOC"
    for dept in dept_list:
        register_document(f"{result['doc_id']}_{dept}", file.filename, dept, ext, result["chunk_count"])
    log_audit("admin@tmbill.com", "admin", ", ".join(dept_list), "MULTI_DEPT_DOCUMENT_INGESTED", f"Indexed '{file.filename}'")
    return result


@app.delete("/admin/documents/{doc_id}")
def delete_document(doc_id: str):
    record = delete_document_record(doc_id)
    delete_document_vectors(doc_id.split("_")[0])
    if record:
        log_audit("admin@tmbill.com", "admin", record["department"], "DOCUMENT_DELETED", f"Deleted {record['filename']}")
    return {"deleted": True, "doc_id": doc_id}


@app.get("/admin/users")
def get_users():
    return {"users": list_users()}


@app.post("/admin/users")
def create_user(req: SingleUserRequest):
    uid = f"USR-{uuid.uuid4().hex[:6].upper()}"
    upsert_user(uid, req.name, req.email, req.password, "user", req.department)
    log_audit("admin@tmbill.com", "admin", req.department, "USER_PROVISIONED", f"Created {req.email}")
    return {"id": uid, "email": req.email, "department": req.department}


@app.patch("/admin/users/{user_id}")
def edit_user(user_id: str, req: UpdateUserRequest):
    updated = update_user_name_and_department(user_id, req.name, req.department)
    if not updated:
        raise HTTPException(status_code=404, detail="User not found.")
    log_audit("admin@tmbill.com", "admin", updated["department"], "USER_UPDATED", f"Updated {user_id}")
    return {"user": updated}


@app.post("/admin/users/bulk-excel")
async def bulk_upload_users(file: UploadFile = File(...)):
    raw = await file.read()
    df = pd.read_csv(io.BytesIO(raw)) if file.filename.lower().endswith(".csv") else pd.read_excel(io.BytesIO(raw))
    df = df.fillna("")
    normalized_cols = {str(c).strip().lower().replace(" ", ""): c for c in df.columns}
    id_col = normalized_cols.get("id")
    name_col = normalized_cols.get("username") or normalized_cols.get("name")
    mail_col = normalized_cols.get("mailid") or normalized_cols.get("email")
    pass_col = normalized_cols.get("password")
    dept_col = normalized_cols.get("department") or normalized_cols.get("depertment")
    count = 0
    for _, row in df.iterrows():
        email = str(row[mail_col]).strip().lower() if mail_col else ""
        if "@" not in email:
            continue
        uid = str(row[id_col]).strip() if id_col and str(row[id_col]).strip() else f"USR-{uuid.uuid4().hex[:6].upper()}"
        uname = str(row[name_col]).strip() if name_col and str(row[name_col]).strip() else email.split("@")[0]
        pwd = str(row[pass_col]).strip() if pass_col and str(row[pass_col]).strip() else "Password123!"
        dept = str(row[dept_col]).strip() if dept_col and str(row[dept_col]).strip() else "Support"
        upsert_user(uid, uname, email, pwd, "user", dept)
        count += 1
    log_audit("admin@tmbill.com", "admin", "All Departments", "BULK_USER_EXCEL_IMPORT", f"Imported {count} users")
    return {"imported_count": count}


@app.get("/admin/audit-logs")
def get_audit_logs():
    return {"logs": list_audit_logs(150)}


@app.post("/rag/query")
def rag_query(req: RagQueryRequest):
    append_user_chat_message(req.user_id, "user", req.question, req.department, 1.0)
    result = query_department_rag(req.question, req.department)
    append_user_chat_message(req.user_id, "assistant", result["answer"], req.department, float(result.get("cosine_similarity", 0.0)))
    log_audit(req.actor_email, "user", req.department, f"RAG_{result['status']}", f"UserDB={req.user_id}.db | Q: '{req.question}'")
    return result
