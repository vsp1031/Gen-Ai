# Gen-Ai
# TMBill 360 — Windows Setup & Run Guide (VS Code)

**TMBill 360** is a department-isolated Enterprise RAG & Knowledge Platform built with **Next.js** (Port `3000`), **FastAPI** (Port `8000`), **Google Gemini**, **ChromaDB**, and **Per-User SQLite Databases**.

---

## Project Structure

```text
tmbill_docs_360/
├── .env
├── requirements.txt
├── database.py          # Central SQLite + Per-User SQLite DBs (user_databases/<user_id>.db)
├── rag_engine.py        # Gemini embeddings + ChromaDB cosine similarity + RAG synthesis
├── backend.py           # FastAPI REST API server (Port 8000)
└── frontend/            # Next.js 14 App Router + Tailwind CSS UI (Port 3000)
```

---

## Prerequisites (Windows)

* **Python 3.10+** installed and added to Windows `PATH`
* **Node.js 18+** (includes `npm`)
* **Visual Studio Code**

---

## Step 1: Extract & Open the Project in VS Code

1. Unzip the downloaded `tmbill_docs_360_v0.1.zip` archive.
2. Open **Visual Studio Code**.
3. Click **File → Open Folder...** and select the extracted `tmbill_docs_360` folder.

---

## Step 2: Add Your Gemini API Key in `.env`

1. In the VS Code Explorer, open `tmbill_docs_360/.env`.
2. Replace `your_gemini_api_key_here` with your real Google Gemini API key and save (`Ctrl + S`):

```env
APP_VERSION=v0.1
GEMINI_API_KEY=your_gemini_api_key_here
GEMINI_MODEL=gemini-3-flash-preview
GEMINI_EMBEDDING_MODEL=gemini-embedding-001
CHROMA_PERSIST_DIR=./chroma_store
SQLITE_DB_PATH=./tmbill_360.db
USER_DB_DIR=./user_databases
LOG_FILE_PATH=./tmbill_360.log
```

---

## Step 3: Start the FastAPI Python Backend (Terminal 1 — Windows PowerShell)

1. Open the integrated terminal in VS Code by pressing **`Ctrl + ~`** (or **Terminal → New Terminal**).
2. Run the following commands in PowerShell:

```powershell
python -m venv venv
Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope Process
.\venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt
python -m uvicorn backend:app --reload --host 0.0.0.0 --port 8000
```

* Verify the backend is live at: `http://localhost:8000/health` (and Swagger docs at `http://localhost:8000/docs`).

---

## Step 4: Start the Next.js Frontend (Terminal 2 — Windows PowerShell)

1. Click the **`+`** icon in the top-right corner of the VS Code terminal panel to open a **second terminal** (keep Terminal 1 running).
2. Navigate into `frontend/`, install Node dependencies, and start the Next.js dev server:

```powershell
cd frontend
npm install
npm run dev
```

3. Open **`http://localhost:3000`** in your browser.

---

## Step 5: Sign In & Start Using TMBill 360

Use any of the pre-seeded accounts on the login page:

| Role / Tab | Email | Password | Department Scope |
| :--- | :--- | :--- | :--- |
| **Admin Portal** (`Admin` tab) | `admin@tmbill.com` | `Password123!` | All Departments |
| **Support User** (`User` tab) | `support@tmbill.com` | `Password123!` | Support |
| **Sales User** (`User` tab) | `sales@tmbill.com` | `Password123!` | Sales |
| **Onboarding User** (`User` tab) | `onboarding@tmbill.com` | `Password123!` | Onboarding |
