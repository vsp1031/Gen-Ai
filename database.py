import os
import re
import sqlite3
from datetime import datetime
from typing import Any, Dict, List, Optional
from dotenv import load_dotenv

load_dotenv()

SQLITE_DB_PATH = os.getenv("SQLITE_DB_PATH", "./tmbill_360.db")
USER_DB_DIR = os.getenv("USER_DB_DIR", "./user_databases")


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(SQLITE_DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def _sanitize_user_db_filename(user_id: str) -> str:
    safe = re.sub(r"[^a-zA-Z0-9_-]", "_", (user_id or "guest").strip())
    return os.path.join(USER_DB_DIR, f"{safe}.db")


def get_user_connection(user_id: str) -> sqlite3.Connection:
    os.makedirs(USER_DB_DIR, exist_ok=True)
    db_path = _sanitize_user_db_filename(user_id)
    conn = sqlite3.connect(db_path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_user_db(user_id: str, user_email: str = "", department: str = "") -> str:
    conn = get_user_connection(user_id)
    cur = conn.cursor()
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS user_profile_meta (
            user_id TEXT PRIMARY KEY,
            email TEXT NOT NULL,
            department TEXT NOT NULL,
            db_file TEXT NOT NULL,
            initialized_at TEXT NOT NULL
        )
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS user_chat_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            role TEXT NOT NULL CHECK(role IN ('user', 'assistant')),
            content TEXT NOT NULL,
            department TEXT NOT NULL,
            cosine_similarity REAL DEFAULT 0.0,
            created_at TEXT NOT NULL
        )
        """
    )
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
    db_path = _sanitize_user_db_filename(user_id)
    cur.execute(
        "INSERT OR IGNORE INTO user_profile_meta (user_id, email, department, db_file, initialized_at) VALUES (?, ?, ?, ?, ?)",
        (user_id, user_email, department, db_path, now),
    )
    conn.commit()
    conn.close()
    return db_path


def append_user_chat_message(user_id: str, role: str, content: str, department: str, cosine_similarity: float = 0.0) -> None:
    init_user_db(user_id, department=department)
    conn = get_user_connection(user_id)
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
    conn.execute(
        "INSERT INTO user_chat_history (role, content, department, cosine_similarity, created_at) VALUES (?, ?, ?, ?, ?)",
        (role, content, department, cosine_similarity, now),
    )
    conn.commit()
    conn.close()


def get_user_chat_history(user_id: str, limit: int = 100) -> List[Dict[str, Any]]:
    init_user_db(user_id)
    conn = get_user_connection(user_id)
    rows = conn.execute(
        "SELECT id, role, content, department, cosine_similarity, created_at FROM user_chat_history ORDER BY id ASC LIMIT ?",
        (limit,),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def clear_user_chat_history(user_id: str) -> None:
    init_user_db(user_id)
    conn = get_user_connection(user_id)
    conn.execute("DELETE FROM user_chat_history")
    conn.commit()
    conn.close()


def get_user_db_stats(user_id: str) -> Dict[str, Any]:
    db_path = init_user_db(user_id)
    conn = get_user_connection(user_id)
    total_msgs = conn.execute("SELECT COUNT(*) FROM user_chat_history").fetchone()[0]
    conn.close()
    return {"user_id": user_id, "db_file": db_path, "message_count": total_msgs}


def init_db() -> None:
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("CREATE TABLE IF NOT EXISTS departments (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT UNIQUE NOT NULL, description TEXT DEFAULT '', created_at TEXT NOT NULL)")
    cur.execute("CREATE TABLE IF NOT EXISTS users (id TEXT PRIMARY KEY, name TEXT NOT NULL, email TEXT UNIQUE NOT NULL, password TEXT NOT NULL, role TEXT NOT NULL CHECK(role IN ('admin', 'user')), department TEXT NOT NULL, created_at TEXT NOT NULL)")
    cur.execute("CREATE TABLE IF NOT EXISTS documents (id TEXT PRIMARY KEY, filename TEXT NOT NULL, department TEXT NOT NULL, file_type TEXT NOT NULL, chunk_count INTEGER DEFAULT 0, uploaded_at TEXT NOT NULL)")
    cur.execute("CREATE TABLE IF NOT EXISTS audit_logs (id INTEGER PRIMARY KEY AUTOINCREMENT, timestamp TEXT NOT NULL, actor_email TEXT NOT NULL, actor_role TEXT NOT NULL, department TEXT NOT NULL, action TEXT NOT NULL, detail TEXT NOT NULL)")
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
    for name, desc in [
        ("Support", "Technical POS troubleshooting, KOT printer setup, offline sync, and order types."),
        ("Sales", "POS licensing plans, add-on pricing, enterprise quotes, and renewal terms."),
        ("Onboarding", "Restaurant go-live checklists, aggregator mapping, and menu setup."),
    ]:
        cur.execute("INSERT OR IGNORE INTO departments (name, description, created_at) VALUES (?, ?, ?)", (name, desc, now))
    if cur.execute("SELECT 1 FROM users LIMIT 1").fetchone() is None:
        initial_user_password = os.getenv("INITIAL_USER_PASSWORD", "").strip()
        if len(initial_user_password) < 12:
            conn.close()
            raise RuntimeError(
                "Set INITIAL_USER_PASSWORD to a unique value of at least 12 characters before initializing a new database."
            )
        for uid, name, email, role, dept in [
            ("USR-ADMIN-01", "Viraj", "admin@tmbill.com", "admin", "All Departments"),
            ("USR-SUP-01", "Rohan", "support@tmbill.com", "user", "Support"),
            ("USR-SAL-01", "Junaid", "sales@tmbill.com", "user", "Sales"),
            ("USR-ONB-01", "Arshad", "onboarding@tmbill.com", "user", "Onboarding"),
        ]:
            cur.execute("INSERT INTO users (id, name, email, password, role, department, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)", (uid, name, email.lower(), initial_user_password, role, dept, now))
            init_user_db(uid, email.lower(), dept)
    conn.commit()
    conn.close()


def log_audit(actor_email: str, actor_role: str, department: str, action: str, detail: str) -> None:
    conn = get_connection()
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
    conn.execute("INSERT INTO audit_logs (timestamp, actor_email, actor_role, department, action, detail) VALUES (?, ?, ?, ?, ?, ?)", (now, actor_email, actor_role, department, action, detail))
    conn.commit()
    conn.close()


def authenticate_user(identifier: str, password: str) -> Optional[Dict[str, Any]]:
    conn = get_connection()
    ident = identifier.strip().lower()
    row = conn.execute("SELECT id, name, email, role, department FROM users WHERE (LOWER(email) = ? OR LOWER(name) = ?) AND password = ?", (ident, ident, password)).fetchone()
    conn.close()
    return dict(row) if row else None


def list_departments() -> List[Dict[str, Any]]:
    conn = get_connection()
    rows = conn.execute("SELECT id, name, description, created_at FROM departments ORDER BY name").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def ensure_department(name: str, description: str = "") -> str:
    clean = name.strip() or "Support"
    conn = get_connection()
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
    conn.execute("INSERT OR IGNORE INTO departments (name, description, created_at) VALUES (?, ?, ?)", (clean, description or f"{clean} department workspace.", now))
    conn.commit()
    conn.close()
    return clean


def upsert_user(user_id: str, name: str, email: str, password: str, role: str, department: str) -> None:
    dept = ensure_department(department) if role == "user" else department
    conn = get_connection()
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
    conn.execute(
        "INSERT INTO users (id, name, email, password, role, department, created_at) VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(email) DO UPDATE SET name = excluded.name, password = excluded.password, role = excluded.role, department = excluded.department",
        (user_id, name.strip(), email.strip().lower(), password.strip(), role, dept, now),
    )
    conn.commit()
    conn.close()
    init_user_db(user_id, email.strip().lower(), dept)


def update_user_name_and_department(user_id: str, name: str, department: str) -> Optional[Dict[str, Any]]:
    conn = get_connection()
    row = conn.execute("SELECT id, name, email, role, department FROM users WHERE id = ?", (user_id,)).fetchone()
    if not row:
        conn.close()
        return None
    existing = dict(row)
    clean_name = name.strip() or existing["name"]
    clean_dept = existing["department"] if existing["role"] == "admin" else ensure_department(department or existing["department"])
    conn.execute("UPDATE users SET name = ?, department = ? WHERE id = ?", (clean_name, clean_dept, user_id))
    conn.commit()
    updated = conn.execute("SELECT id, name, email, role, department, created_at FROM users WHERE id = ?", (user_id,)).fetchone()
    conn.close()
    uconn = get_user_connection(user_id)
    uconn.execute("UPDATE user_profile_meta SET department = ? WHERE user_id = ?", (clean_dept, user_id))
    uconn.commit()
    uconn.close()
    return dict(updated) if updated else None


def list_users() -> List[Dict[str, Any]]:
    conn = get_connection()
    rows = conn.execute("SELECT id, name, email, role, department, created_at FROM users ORDER BY role, name").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def register_document(doc_id: str, filename: str, department: str, file_type: str, chunk_count: int) -> None:
    conn = get_connection()
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
    conn.execute("INSERT OR REPLACE INTO documents (id, filename, department, file_type, chunk_count, uploaded_at) VALUES (?, ?, ?, ?, ?, ?)", (doc_id, filename, department, file_type, chunk_count, now))
    conn.commit()
    conn.close()


def list_documents(department: Optional[str] = None) -> List[Dict[str, Any]]:
    conn = get_connection()
    rows = conn.execute("SELECT * FROM documents WHERE department = ? ORDER BY uploaded_at DESC", (department,)).fetchall() if department else conn.execute("SELECT * FROM documents ORDER BY uploaded_at DESC").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def delete_document_record(doc_id: str) -> Optional[Dict[str, Any]]:
    conn = get_connection()
    row = conn.execute("SELECT * FROM documents WHERE id = ?", (doc_id,)).fetchone()
    if row:
        conn.execute("DELETE FROM documents WHERE id = ?", (doc_id,))
        conn.commit()
    conn.close()
    return dict(row) if row else None


def list_audit_logs(limit: int = 100) -> List[Dict[str, Any]]:
    conn = get_connection()
    rows = conn.execute("SELECT id, timestamp, actor_email, actor_role, department, action, detail FROM audit_logs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]
