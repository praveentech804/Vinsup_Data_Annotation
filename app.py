import os, sqlite3, hashlib, secrets
from datetime import datetime
from flask import Flask, render_template, request, jsonify, session, send_from_directory

app = Flask(__name__, template_folder="templates")
app.secret_key = os.getenv("SECRET_KEY", "change-this-in-render-env")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TEMPLATES_DIR = os.path.join(BASE_DIR, "templates")
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)
SQLITE_PATH = os.getenv("SQLITE_PATH", os.path.join(BASE_DIR, "honos_offline_suite.db"))
USE_POSTGRES = bool(DATABASE_URL)

def hash_pw(pw: str) -> str:
    return hashlib.sha256((pw or "").encode("utf-8")).hexdigest()

def q(sql: str, ph: str) -> str:
    return sql.replace("?", ph)

def get_db():
    if USE_POSTGRES:
        import psycopg2
        from psycopg2.extras import RealDictCursor
        return psycopg2.connect(DATABASE_URL, cursor_factory=RealDictCursor), "%s"
    conn = sqlite3.connect(SQLITE_PATH)
    conn.row_factory = sqlite3.Row
    return conn, "?"

def init_db():
    conn, ph = get_db()
    cur = conn.cursor()
    pk = "SERIAL PRIMARY KEY" if USE_POSTGRES else "INTEGER PRIMARY KEY AUTOINCREMENT"
    cur.execute(f"""
        CREATE TABLE IF NOT EXISTS users (
            id {pk}, roll_no TEXT UNIQUE NOT NULL, full_name TEXT NOT NULL,
            username TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL,
            old_password TEXT DEFAULT '', role TEXT NOT NULL DEFAULT 'EMPLOYEE',
            project TEXT DEFAULT 'Tagging', process TEXT DEFAULT '0', state TEXT DEFAULT 'Madurai',
            d_target INTEGER DEFAULT 4000, m_target INTEGER DEFAULT 108000, s_target INTEGER DEFAULT 124000,
            hours_worked REAL DEFAULT 0, phone TEXT DEFAULT '', friend_phone TEXT DEFAULT '',
            email TEXT DEFAULT '', dob TEXT DEFAULT '', gender TEXT DEFAULT '', address TEXT DEFAULT '',
            joining_date TEXT DEFAULT '', shift TEXT DEFAULT 'Day Shift',
            bank_account TEXT DEFAULT '', ifsc_code TEXT DEFAULT '', bank_details TEXT DEFAULT '',
            emergency_contact TEXT DEFAULT '', kyc_status TEXT DEFAULT 'Pending',
            kyc_docs TEXT DEFAULT '', status TEXT DEFAULT 'Active'
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS auth_tokens (
            token TEXT PRIMARY KEY, user_id INTEGER NOT NULL, created_at TEXT DEFAULT ''
        )
    """)
    cur.execute(q("SELECT id FROM users WHERE username = ?", ph), ("admin",))
    if not cur.fetchone():
        cur.execute(q("""
            INSERT INTO users (roll_no, full_name, username, password_hash, old_password, role, status)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, ph), ("ADM-01", "System Administrator", "admin", hash_pw("admin"), "admin", "ADMIN", "Active"))
    conn.commit()
    cur.close()
    conn.close()

try:
    init_db()
except Exception as e:
    print(f"[INIT_DB WARNING] {e}")

def extract_token() -> str:
    auth = (request.headers.get("Authorization") or "").strip()
    if auth.lower().startswith("bearer "):
        auth = auth[7:].strip()
    return auth or (request.args.get("token") or request.cookies.get("auth_token") or "").strip()

def current_user():
    token = extract_token()
    conn, ph = get_db()
    cur = conn.cursor()
    user = None
    if token:
        cur.execute(q("""
            SELECT u.id, u.roll_no, u.full_name, u.username, u.role, u.project, u.status
            FROM auth_tokens t JOIN users u ON t.user_id = u.id WHERE t.token = ?
        """, ph), (token,))
        row = cur.fetchone()
        if row:
            user = dict(row)
    if not user and session.get("user_id"):
        cur.execute(q("""
            SELECT id, roll_no, full_name, username, role, project, status
            FROM users WHERE id = ?
        """, ph), (session["user_id"],))
        row = cur.fetchone()
        if row:
            user = dict(row)
    cur.close()
    conn.close()
    if user:
        user["role"] = str(user.get("role", "EMPLOYEE")).upper()
    return user

@app.route("/health")
def health():
    try:
        conn, _ = get_db()
        cur = conn.cursor()
        cur.execute("SELECT COUNT(*) AS total FROM users")
        row = cur.fetchone()
        total = row["total"] if isinstance(row, dict) or hasattr(row, "keys") else row[0]
        cur.close()
        conn.close()
        return jsonify({"status": "ok", "db_engine": "postgresql" if USE_POSTGRES else "sqlite", "users_count": total})
    except Exception as e:
        return jsonify({"status": "error", "error": str(e)}), 500

@app.route("/")
@app.route("/index.html")
def index_page():
    return render_template("index.html")

@app.route("/<page_name>")
def html_pages(page_name):
    if page_name in {"admin.html", "manager.html", "hr.html", "employee.html", "performance.html"}:
        return render_template(page_name)
    if page_name in {"image_f53d5d.png", "logo.png"}:
        for fname in ("image_f53d5d.png", "image_f53d5d.png.jpeg"):
            if os.path.exists(os.path.join(TEMPLATES_DIR, fname)):
                return send_from_directory(TEMPLATES_DIR, fname)
    return jsonify({"error": "Not found"}), 404

@app.route("/api/login", methods=["POST"])
def api_login():
    body = request.get_json(silent=True) or request.form or {}
    identifier = (body.get("name") or body.get("username") or "").strip()
    raw_pw = body.get("password", "")
    conn, ph = get_db()
    cur = conn.cursor()
    cur.execute(q("""
        SELECT id, roll_no, full_name, username, role, project, status
        FROM users WHERE (username = ? OR LOWER(full_name) = LOWER(?)) AND password_hash = ?
    """, ph), (identifier, identifier, hash_pw(raw_pw)))
    row = cur.fetchone()
    if not row:
        cur.close()
        conn.close()
        return jsonify({"ok": False, "error": "Invalid credentials"}), 401
    user_obj = dict(row)
    user_obj["role"] = str(user_obj.get("role", "EMPLOYEE")).upper()
    token = secrets.token_hex(24)
    cur.execute(q("INSERT INTO auth_tokens (token, user_id, created_at) VALUES (?, ?, ?)", ph),
                (token, user_obj["id"], datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
    conn.commit()
    cur.close()
    conn.close()
    session["user_id"] = user_obj["id"]
    resp = jsonify({"ok": True, "token": token, "user": user_obj})
    resp.set_cookie("auth_token", token, httponly=True, samesite="Lax")
    return resp

@app.route("/api/state")
def api_state():
    if not current_user():
        return jsonify({"error": "Unauthorized"}), 401
    conn, _ = get_db()
    cur = conn.cursor()
    cur.execute("""
        SELECT id, roll_no, full_name, username, role, project, process, state,
               d_target, m_target, s_target, hours_worked, phone, email,
               bank_account, ifsc_code, kyc_status, status
        FROM users ORDER BY id ASC
    """)
    users = [dict(r) for r in cur.fetchall()]
    cur.close()
    conn.close()
    return jsonify({"users": users, "attendance": [], "hourly": [], "monthly_totals": {}, "sent_reports": [], "security_alerts": [], "leaderboard": []})

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", 5000)), debug=not USE_POSTGRES)
