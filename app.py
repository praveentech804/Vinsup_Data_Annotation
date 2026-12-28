import os
import sqlite3
import hashlib
from flask import Flask, render_template, request, jsonify, session

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "change-this-in-render-env")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
SQLITE_PATH = os.getenv("SQLITE_PATH", os.path.join(BASE_DIR, "honos_offline_suite.db"))

if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)

USE_POSTGRES = bool(DATABASE_URL)


def hash_pw(pw: str) -> str:
    return hashlib.sha256(pw.encode("utf-8")).hexdigest()


def get_db():
    if USE_POSTGRES:
        import psycopg2
        from psycopg2.extras import RealDictCursor
        conn = psycopg2.connect(DATABASE_URL, cursor_factory=RealDictCursor)
        return conn, "%s"
    conn = sqlite3.connect(SQLITE_PATH)
    conn.row_factory = sqlite3.Row
    return conn, "?"


def init_db():
    conn, _ = get_db()
    cur = conn.cursor()
    if USE_POSTGRES:
        cur.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id SERIAL PRIMARY KEY,
                roll_no TEXT UNIQUE,
                full_name TEXT NOT NULL,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                role TEXT DEFAULT 'employee',
                project TEXT,
                process TEXT,
                state TEXT,
                d_target INTEGER DEFAULT 4000,
                m_target INTEGER DEFAULT 108000,
                s_target INTEGER DEFAULT 124000,
                phone TEXT,
                email TEXT,
                dob TEXT,
                gender TEXT,
                address TEXT,
                joining_date TEXT,
                shift TEXT,
                bank_account TEXT,
                ifsc_code TEXT,
                bank_details TEXT,
                emergency_contact TEXT,
                kyc_status TEXT,
                kyc_docs TEXT,
                status TEXT DEFAULT 'Active'
            )
        """)
    else:
        cur.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                roll_no TEXT UNIQUE,
                full_name TEXT NOT NULL,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                role TEXT DEFAULT 'employee',
                project TEXT,
                process TEXT,
                state TEXT,
                d_target INTEGER DEFAULT 4000,
                m_target INTEGER DEFAULT 108000,
                s_target INTEGER DEFAULT 124000,
                phone TEXT,
                email TEXT,
                dob TEXT,
                gender TEXT,
                address TEXT,
                joining_date TEXT,
                shift TEXT,
                bank_account TEXT,
                ifsc_code TEXT,
                bank_details TEXT,
                emergency_contact TEXT,
                kyc_status TEXT,
                kyc_docs TEXT,
                status TEXT DEFAULT 'Active'
            )
        """)
    conn.commit()
    cur.close()
    conn.close()


init_db()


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
        return jsonify({
            "status": "ok",
            "db_engine": "postgresql" if USE_POSTGRES else "sqlite",
            "users_count": total
        })
    except Exception as e:
        return jsonify({"status": "error", "error": str(e)}), 500


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/login", methods=["POST"])
def login():
    data = request.get_json(silent=True) or request.form
    username = (data.get("username") or "").strip()
    password = (data.get("password") or "").strip()

    if not username or not password:
        return jsonify({"error": "Username and password required"}), 400

    conn, ph = get_db()
    cur = conn.cursor()
    cur.execute(
        f"SELECT id, roll_no, full_name, username, role, password_hash, status "
        f"FROM users WHERE username = {ph}",
        (username,)
    )
    user = cur.fetchone()
    cur.close()
    conn.close()

    if not user or user["password_hash"] != hash_pw(password):
        return jsonify({"error": "Invalid credentials"}), 401

    session["user_id"] = user["id"]
    session["role"] = user["role"]
    session["username"] = user["username"]
    return jsonify({
        "message": "Login successful",
        "role": user["role"],
        "full_name": user["full_name"]
    })


@app.route("/api/users")
def list_users():
    conn, _ = get_db()
    cur = conn.cursor()
    cur.execute("""
        SELECT id, roll_no, full_name, username, role, project, state,
               d_target, m_target, s_target, phone, email, kyc_status, status
        FROM users
        ORDER BY id ASC
    """)
    rows = [dict(r) for r in cur.fetchall()]
    cur.close()
    conn.close()
    return jsonify(rows)


@app.route("/admin")
def admin_page():
    return render_template("admin.html")


@app.route("/employee")
def employee_page():
    return render_template("employee.html")


@app.route("/hr")
def hr_page():
    return render_template("hr.html")


@app.route("/manager")
def manager_page():
    return render_template("manager.html")


@app.route("/performance")
def performance_page():
    return render_template("performance.html")


if __name__ == "__main__":
    port = int(os.getenv("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=not USE_POSTGRES)
