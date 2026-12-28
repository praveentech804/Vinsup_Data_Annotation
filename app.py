import os
import sqlite3
import hashlib
import secrets
import json
import urllib.request
from datetime import datetime
from flask import Flask, render_template, request, jsonify, session, send_from_directory

app = Flask(__name__, template_folder="templates")
app.secret_key = os.getenv("SECRET_KEY", "change-this-in-render-env")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TEMPLATES_DIR = os.path.join(BASE_DIR, "templates")
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
SQLITE_PATH = os.getenv("SQLITE_PATH", os.path.join(BASE_DIR, "honos_offline_suite.db"))

if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)

USE_POSTGRES = bool(DATABASE_URL)

ALERT_WEBHOOK_URL = os.getenv("ALERT_WEBHOOK_URL", "").strip()
SMS_API_URL = os.getenv("SMS_API_URL", "").strip()
SMS_API_KEY = os.getenv("SMS_API_KEY", "").strip()

LINE_COLORS = [
    "#2563eb", "#16a34a", "#ea580c", "#9333ea", "#dc2626",
    "#0891b2", "#ca8a04", "#db2777", "#4f46e5", "#0d9488"
]


def hash_pw(pw: str) -> str:
    return hashlib.sha256((pw or "").encode("utf-8")).hexdigest()


def q(sql: str, ph: str) -> str:
    return sql.replace("?", ph)


def get_db():
    if USE_POSTGRES:
        import psycopg2
        from psycopg2.extras import RealDictCursor
        conn = psycopg2.connect(DATABASE_URL, cursor_factory=RealDictCursor)
        return conn, "%s"
    conn = sqlite3.connect(SQLITE_PATH)
    conn.row_factory = sqlite3.Row
    return conn, "?"


def dispatch_mobile_alert(recipients, message_text, alert_type="ALERT", otp_code=""):
    clean_numbers = []
    for num in recipients:
        n = (num or "").strip()
        if n and n not in clean_numbers:
            clean_numbers.append(n)
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    delivered_via = []

    if ALERT_WEBHOOK_URL:
        try:
            payload = json.dumps({
                "type": alert_type,
                "recipients": clean_numbers,
                "message": message_text,
                "otp": otp_code,
                "timestamp": now_str
            }).encode("utf-8")
            req = urllib.request.Request(
                ALERT_WEBHOOK_URL,
                data=payload,
                headers={"Content-Type": "application/json"},
                method="POST"
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                if 200 <= resp.status < 300:
                    delivered_via.append("WEBHOOK")
        except Exception as e:
            print(f"[ALERT WEBHOOK ERROR] {e}")

    if SMS_API_URL and clean_numbers:
        try:
            payload = json.dumps({
                "numbers": ",".join(clean_numbers),
                "message": message_text,
                "otp": otp_code
            }).encode("utf-8")
            headers = {"Content-Type": "application/json"}
            if SMS_API_KEY:
                headers["Authorization"] = SMS_API_KEY
                headers["X-API-Key"] = SMS_API_KEY
            req = urllib.request.Request(
                SMS_API_URL,
                data=payload,
                headers=headers,
                method="POST"
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                if 200 <= resp.status < 300:
                    delivered_via.append("SMS_GATEWAY")
        except Exception as e:
            print(f"[SMS GATEWAY ERROR] {e}")

    status_label = "+".join(delivered_via) if delivered_via else "DISPATCHED_LOCAL"
    return clean_numbers, status_label, now_str


def init_db():
    conn, ph = get_db()
    cur = conn.cursor()
    pk = "SERIAL PRIMARY KEY" if USE_POSTGRES else "INTEGER PRIMARY KEY AUTOINCREMENT"

    cur.execute(f"""
        CREATE TABLE IF NOT EXISTS users (
            id {pk},
            roll_no TEXT UNIQUE NOT NULL,
            full_name TEXT NOT NULL,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            old_password TEXT DEFAULT '',
            role TEXT NOT NULL DEFAULT 'EMPLOYEE',
            project TEXT DEFAULT 'Tagging',
            process TEXT DEFAULT '0',
            state TEXT DEFAULT 'Madurai',
            d_target INTEGER DEFAULT 4000,
            m_target INTEGER DEFAULT 108000,
            s_target INTEGER DEFAULT 124000,
            hours_worked REAL DEFAULT 0,
            phone TEXT DEFAULT '',
            friend_phone TEXT DEFAULT '',
            email TEXT DEFAULT '',
            dob TEXT DEFAULT '',
            gender TEXT DEFAULT '',
            address TEXT DEFAULT '',
            joining_date TEXT DEFAULT '',
            shift TEXT DEFAULT 'Day Shift',
            bank_account TEXT DEFAULT '',
            ifsc_code TEXT DEFAULT '',
            bank_details TEXT DEFAULT '',
            emergency_contact TEXT DEFAULT '',
            kyc_status TEXT DEFAULT 'Pending',
            kyc_docs TEXT DEFAULT '',
            status TEXT DEFAULT 'Active'
        )
    """)

    cur.execute(f"""
        CREATE TABLE IF NOT EXISTS auth_tokens (
            token TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL,
            created_at TEXT DEFAULT ''
        )
    """)

    cur.execute(f"""
        CREATE TABLE IF NOT EXISTS attendance (
            id {pk},
            user_id INTEGER NOT NULL,
            att_date TEXT NOT NULL,
            check_in TEXT DEFAULT '',
            check_out TEXT DEFAULT '',
            status TEXT DEFAULT 'Present',
            approval_status TEXT DEFAULT 'Pending',
            approved_by TEXT DEFAULT '',
            remarks TEXT DEFAULT ''
        )
    """)

    cur.execute(f"""
        CREATE TABLE IF NOT EXISTS hourly_production (
            id {pk},
            user_id INTEGER NOT NULL,
            work_date TEXT NOT NULL,
            project TEXT DEFAULT 'Tagging',
            process TEXT DEFAULT '0',
            target INTEGER DEFAULT 4000,
            s_09_10 INTEGER DEFAULT 0,
            s_10_11 INTEGER DEFAULT 0,
            s_11_12 INTEGER DEFAULT 0,
            s_12_01 INTEGER DEFAULT 0,
            s_01_02 INTEGER DEFAULT 0,
            s_02_03 INTEGER DEFAULT 0,
            s_03_04 INTEGER DEFAULT 0,
            s_04_05 INTEGER DEFAULT 0,
            s_05_06 INTEGER DEFAULT 0,
            s_06_07 INTEGER DEFAULT 0,
            hours REAL DEFAULT 0,
            updated_by TEXT DEFAULT '',
            UNIQUE(user_id, work_date)
        )
    """)

    cur.execute(f"""
        CREATE TABLE IF NOT EXISTS sent_reports (
            id {pk},
            employee_id INTEGER,
            employee_name TEXT DEFAULT '',
            roll_no TEXT DEFAULT '',
            recipient TEXT DEFAULT 'ADMIN',
            title TEXT DEFAULT '',
            units INTEGER DEFAULT 0,
            hours_worked REAL DEFAULT 0,
            month TEXT DEFAULT '',
            summary TEXT DEFAULT '',
            sent_at TEXT DEFAULT ''
        )
    """)

    cur.execute(f"""
        CREATE TABLE IF NOT EXISTS security_alerts (
            id {pk},
            alert_time TEXT DEFAULT '',
            username TEXT DEFAULT '',
            role TEXT DEFAULT '',
            phone TEXT DEFAULT '',
            friend_phone TEXT DEFAULT '',
            otp_code TEXT DEFAULT '',
            message TEXT DEFAULT '',
            status TEXT DEFAULT ''
        )
    """)

    cur.execute(q("SELECT id FROM users WHERE username = ?", ph), ("admin",))
    if not cur.fetchone():
        cur.execute(
            q("""INSERT INTO users (roll_no, full_name, username, password_hash, old_password, role, project, process, state, status)
                 VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""", ph),
            ("ADM-01", "System Administrator", "admin", hash_pw("admin"), "admin", "ADMIN",
             "Tagging", "All", "Madurai", "Active")
        )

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
    if auth:
        return auth
    return (request.args.get("token") or request.cookies.get("auth_token") or "").strip()


def current_user():
    token = extract_token()
    conn, ph = get_db()
    cur = conn.cursor()
    user = None
    if token:
        cur.execute(
            q("""SELECT u.id, u.roll_no, u.full_name, u.username, u.role, u.project, u.status
                 FROM auth_tokens t JOIN users u ON t.user_id = u.id
                 WHERE t.token = ?""", ph),
            (token,)
        )
        row = cur.fetchone()
        if row:
            user = dict(row)
    if not user and session.get("user_id"):
        cur.execute(
            q("""SELECT id, roll_no, full_name, username, role, project, status
                 FROM users WHERE id = ?""", ph),
            (session["user_id"],)
        )
        row = cur.fetchone()
        if row:
            user = dict(row)
    cur.close()
    conn.close()
    if user:
        user["role"] = str(user.get("role", "EMPLOYEE")).upper()
    return user


def build_leaderboard(conn, ph, month_str):
    cur = conn.cursor()
    cur.execute("""
        SELECT id, roll_no, full_name, username, role, project, state, m_target, hours_worked
        FROM users WHERE UPPER(role) = 'EMPLOYEE' ORDER BY id ASC
    """)
    employees = [dict(r) for r in cur.fetchall()]

    like_pat = f"{month_str}%"
    cur.execute(q("""
        SELECT user_id,
               SUM(s_09_10 + s_10_11 + s_11_12 + s_12_01 + s_01_02 +
                   s_02_03 + s_03_04 + s_04_05 + s_05_06 + s_06_07) AS h_total
        FROM hourly_production WHERE work_date LIKE ? GROUP BY user_id
    """, ph), (like_pat,))
    hourly_map = {r["user_id"]: (r["h_total"] or 0) for r in cur.fetchall()}

    cur.execute(q("""
        SELECT employee_id, SUM(units) AS r_total
        FROM sent_reports WHERE (? = '' OR month = ? OR month LIKE ?)
        GROUP BY employee_id
    """, ph), (month_str, month_str, like_pat))
    report_map = {r["employee_id"]: (r["r_total"] or 0) for r in cur.fetchall()}
    cur.close()

    rows = []
    for emp in employees:
        uid = emp["id"]
        target = emp.get("m_target") or 108000
        total_score = (hourly_map.get(uid, 0) or 0) + (report_map.get(uid, 0) or 0)
        pct = round((total_score / target) * 100, 2) if target > 0 else 0.0
        rows.append({
            "user_id": uid,
            "roll_no": emp.get("roll_no", ""),
            "full_name": emp.get("full_name", ""),
            "username": emp.get("username", ""),
            "project": emp.get("project", "Tagging"),
            "state": emp.get("state", "Madurai"),
            "hours_worked": emp.get("hours_worked", 0),
            "m_target": target,
            "total_score": total_score,
            "percentage": pct
        })

    rows.sort(key=lambda x: (-x["percentage"], -x["total_score"], x["full_name"]))
    for idx, item in enumerate(rows, start=1):
        item["rank"] = idx
        item["color"] = LINE_COLORS[(idx - 1) % len(LINE_COLORS)]
    return rows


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
    allowed = {"admin.html", "manager.html", "hr.html", "employee.html", "performance.html"}
    if page_name in allowed:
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
    pw_hash = hash_pw(raw_pw)

    conn, ph = get_db()
    cur = conn.cursor()
    cur.execute(
        q("""SELECT id, roll_no, full_name, username, role, project, status
             FROM users
             WHERE (username = ? OR LOWER(full_name) = LOWER(?)) AND password_hash = ?""", ph),
        (identifier, identifier, pw_hash)
    )
    row = cur.fetchone()
    if not row:
        cur.execute(
            q("SELECT username, role, phone, friend_phone FROM users WHERE username = ? OR LOWER(full_name) = LOWER(?)", ph),
            (identifier, identifier)
        )
        u_rec = cur.fetchone()
        cur.execute("SELECT phone, friend_phone FROM users WHERE username = 'admin'")
        a_rec = cur.fetchone()
        p_num = (u_rec["phone"] if u_rec and u_rec["phone"] else "") or (a_rec["phone"] if a_rec and a_rec["phone"] else "")
        f_num = (u_rec["friend_phone"] if u_rec and u_rec["friend_phone"] else "") or (a_rec["friend_phone"] if a_rec and a_rec["friend_phone"] else "")
        detected_role = str(u_rec["role"]).upper() if u_rec and u_rec["role"] else "UNKNOWN"
        otp_code = f"{secrets.randbelow(900000) + 100000:06d}"
        alert_msg = f"Failed login attempt for '{identifier}' ({detected_role}). Security OTP: {otp_code}"
        _, status_label, now_str = dispatch_mobile_alert([p_num, f_num], alert_msg, "WRONG_PASSWORD_OTP", otp_code)
        cur.execute(
            q("""INSERT INTO security_alerts
                 (alert_time, username, role, phone, friend_phone, otp_code, message, status)
                 VALUES (?, ?, ?, ?, ?, ?, ?, ?)""", ph),
            (now_str, identifier, detected_role, p_num, f_num, otp_code, alert_msg, status_label)
        )
        conn.commit()
        cur.close()
        conn.close()
        return jsonify({"ok": False, "error": "Invalid Name/Username or Password.", "otp": otp_code}), 401

    user_obj = dict(row)
    user_obj["role"] = str(user_obj.get("role", "EMPLOYEE")).upper()
    if user_obj.get("status") != "Active":
        cur.close()
        conn.close()
        return jsonify({"ok": False, "error": "Account is Inactive."}), 403

    token = secrets.token_hex(24)
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cur.execute(q("UPDATE users SET old_password = ? WHERE id = ?", ph), (raw_pw, user_obj["id"]))
    cur.execute(
        q("INSERT INTO auth_tokens (token, user_id, created_at) VALUES (?, ?, ?)", ph),
        (token, user_obj["id"], now_str)
    )
    conn.commit()
    cur.close()
    conn.close()

    session["user_id"] = user_obj["id"]
    session["role"] = user_obj["role"]
    session["username"] = user_obj["username"]

    resp = jsonify({"ok": True, "token": token, "user": user_obj})
    resp.set_cookie("auth_token", token, httponly=True, samesite="Lax")
    return resp


@app.route("/api/logout", methods=["POST"])
def api_logout():
    token = extract_token()
    if token:
        conn, ph = get_db()
        cur = conn.cursor()
        cur.execute(q("DELETE FROM auth_tokens WHERE token = ?", ph), (token,))
        conn.commit()
        cur.close()
        conn.close()
    session.clear()
    resp = jsonify({"ok": True})
    resp.delete_cookie("auth_token")
    return resp


@app.route("/api/me")
def api_me():
    user = current_user()
    if not user:
        return jsonify({"error": "Unauthorized"}), 401
    return jsonify({"user": user})


@app.route("/api/state")
def api_state():
    if not current_user():
        return jsonify({"error": "Unauthorized"}), 401
    work_date = request.args.get("date", "")
    month_str = request.args.get("month", datetime.now().strftime("%Y-%m"))

    conn, ph = get_db()
    cur = conn.cursor()
    cur.execute("""
        SELECT id, roll_no, full_name, username, old_password, role, project, process, state,
               d_target, m_target, s_target, hours_worked, phone, friend_phone, email, dob, gender, address,
               joining_date, shift, bank_account, ifsc_code, bank_details,
               emergency_contact, kyc_status, kyc_docs, status FROM users ORDER BY id ASC
    """)
    users = []
    for r in cur.fetchall():
        d = dict(r)
        d["role"] = str(d.get("role", "EMPLOYEE")).upper()
        users.append(d)

    cur.execute("""
        SELECT a.*, u.roll_no, u.full_name, u.project, u.role
        FROM attendance a JOIN users u ON a.user_id = u.id
        WHERE UPPER(u.role) = 'EMPLOYEE' ORDER BY a.id DESC
    """)
    attendance = [dict(r) for r in cur.fetchall()]

    cur.execute(q("SELECT * FROM hourly_production WHERE work_date = ?", ph), (work_date,))
    hourly = [dict(r) for r in cur.fetchall()]

    cur.execute(q("""
        SELECT user_id,
               SUM(s_09_10 + s_10_11 + s_11_12 + s_12_01 + s_01_02 +
                   s_02_03 + s_03_04 + s_04_05 + s_05_06 + s_06_07) AS m_total
        FROM hourly_production WHERE work_date LIKE ? GROUP BY user_id
    """, ph), (f"{month_str}%",))
    monthly_totals = {r["user_id"]: (r["m_total"] or 0) for r in cur.fetchall()}

    cur.execute("SELECT * FROM sent_reports ORDER BY id DESC")
    sent_reports = [dict(r) for r in cur.fetchall()]

    cur.execute("SELECT * FROM security_alerts ORDER BY id DESC LIMIT 100")
    security_alerts = [dict(r) for r in cur.fetchall()]

    leaderboard = build_leaderboard(conn, ph, month_str)
    cur.close()
    conn.close()

    return jsonify({
        "users": users,
        "attendance": attendance,
        "hourly": hourly,
        "monthly_totals": monthly_totals,
        "sent_reports": sent_reports,
        "security_alerts": security_alerts,
        "leaderboard": leaderboard
    })


@app.route("/api/performance/leaderboard")
def api_leaderboard():
    user = current_user()
    if not user:
        return jsonify({"error": "Unauthorized"}), 401
    if str(user.get("role", "")).upper() not in ("ADMIN", "MANAGER", "HR"):
        return jsonify({"ok": False, "error": "Forbidden"}), 403
    month_str = request.args.get("month", datetime.now().strftime("%Y-%m"))
    conn, ph = get_db()
    lb = build_leaderboard(conn, ph, month_str)
    conn.close()
    return jsonify({"ok": True, "month": month_str, "leaderboard": lb})


@app.route("/api/security/alerts")
def api_security_alerts():
    if not current_user():
        return jsonify({"error": "Unauthorized"}), 401
    conn, _ = get_db()
    cur = conn.cursor()
    cur.execute("SELECT * FROM security_alerts ORDER BY id DESC LIMIT 100")
    alerts = [dict(r) for r in cur.fetchall()]
    cur.close()
    conn.close()
    return jsonify({"ok": True, "alerts": alerts})


@app.route("/api/security/alert", methods=["POST"])
def api_security_alert():
    body = request.get_json(silent=True) or {}
    username = (body.get("username") or "").strip()
    role = (body.get("role") or "EMPLOYEE").strip().upper()
    otp_code = (body.get("otp") or body.get("otp_code") or "").strip() or f"{secrets.randbelow(900000) + 100000:06d}"

    conn, ph = get_db()
    cur = conn.cursor()
    cur.execute(q("SELECT phone, friend_phone FROM users WHERE username = ? OR LOWER(full_name) = LOWER(?)", ph), (username, username))
    u_row = cur.fetchone()
    cur.execute("SELECT phone, friend_phone FROM users WHERE username = 'admin'")
    a_row = cur.fetchone()
    target_phone = (body.get("phone") or "").strip() or (u_row["phone"] if u_row and u_row["phone"] else "") or (a_row["phone"] if a_row and a_row["phone"] else "")
    target_friend = (body.get("friend_phone") or "").strip() or (u_row["friend_phone"] if u_row and u_row["friend_phone"] else "") or (a_row["friend_phone"] if a_row and a_row["friend_phone"] else "")
    msg = body.get("message") or f"Alert for user '{username}' ({role}). Verification OTP: {otp_code}"
    sent_to, status_label, now_str = dispatch_mobile_alert([target_phone, target_friend], msg, "ALERT_OTP", otp_code)
    cur.execute(
        q("""INSERT INTO security_alerts
             (alert_time, username, role, phone, friend_phone, otp_code, message, status)
             VALUES (?, ?, ?, ?, ?, ?, ?, ?)""", ph),
        (now_str, username, role, target_phone, target_friend, otp_code, msg, status_label)
    )
    conn.commit()
    cur.close()
    conn.close()
    return jsonify({"ok": True, "otp": otp_code, "sent_to": sent_to, "status": status_label})


@app.route("/api/users/add", methods=["POST"])
def api_users_add():
    user = current_user()
    if not user:
        return jsonify({"error": "Unauthorized"}), 401
    if str(user.get("role", "")).upper() not in ("ADMIN", "MANAGER", "HR"):
        return jsonify({"ok": False, "error": "Permission denied."}), 403
    body = request.get_json(silent=True) or {}
    suffix = secrets.token_hex(3)
    roll_no = (body.get("roll_no") or "").strip() or f"EMP-{suffix.upper()}"
    full_name = (body.get("full_name") or "").strip() or f"Employee {suffix.upper()}"
    username = (body.get("username") or "").strip() or f"user_{suffix}"
    raw_pw = body.get("password") or "1234"
    role = (body.get("role") or "EMPLOYEE").strip().upper()

    conn, ph = get_db()
    cur = conn.cursor()
    cur.execute(
        q("""INSERT INTO users (
             roll_no, full_name, username, password_hash, old_password, role, project, process, state,
             d_target, m_target, s_target, hours_worked, phone, friend_phone, email, dob, gender, joining_date,
             shift, emergency_contact, status
             ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""", ph),
        (
            roll_no, full_name, username, hash_pw(raw_pw), raw_pw, role,
            body.get("project") or "Tagging", body.get("process") or "0",
            body.get("state") or "Madurai", 4000, int(body.get("m_target") or 108000), 124000,
            float(body.get("hours_worked") or 0), body.get("phone") or "", body.get("friend_phone") or "",
            body.get("email") or "", body.get("dob") or "", body.get("gender") or "",
            body.get("joining_date") or "", body.get("shift") or "Day Shift",
            body.get("emergency_contact") or "", body.get("status") or "Active"
        )
    )
    conn.commit()
    cur.close()
    conn.close()
    return jsonify({"ok": True})


@app.route("/api/kyc/save", methods=["POST"])
def api_kyc_save():
    user = current_user()
    if not user:
        return jsonify({"error": "Unauthorized"}), 401
    body = request.get_json(silent=True) or {}
    target_uid = int(body.get("user_id", user["id"]))
    if str(user.get("role", "")).upper() == "EMPLOYEE" and user["id"] != target_uid:
        return jsonify({"ok": False, "error": "Forbidden"}), 403

    bank_acc = (body.get("bank_account") or "").strip()
    ifsc = (body.get("ifsc_code") or "").strip().upper()
    conn, ph = get_db()
    cur = conn.cursor()
    cur.execute(
        q("""UPDATE users SET
             bank_account=?, ifsc_code=?, bank_details=?, address=?, kyc_status=?, kyc_docs=?,
             hours_worked=?
             WHERE id=?""", ph),
        (
            bank_acc, ifsc, f"{bank_acc} / {ifsc}".strip(" /"),
            (body.get("address") or "").strip(),
            (body.get("kyc_status") or "Pending").strip(),
            (body.get("kyc_docs") or "").strip(),
            float(body.get("hours_worked") or 0), target_uid
        )
    )
    conn.commit()
    cur.close()
    conn.close()
    return jsonify({"ok": True})


@app.route("/api/users/inline_update", methods=["POST"])
def api_inline_update():
    user = current_user()
    if not user:
        return jsonify({"error": "Unauthorized"}), 401
    if str(user.get("role", "")).upper() not in ("ADMIN", "MANAGER"):
        return jsonify({"ok": False, "error": "Admin/Manager only."}), 403
    body = request.get_json(silent=True) or {}
    uid = int(body["id"])
    bank_acc = (body.get("bank_account") or "").strip()
    ifsc = (body.get("ifsc_code") or "").strip().upper()

    conn, ph = get_db()
    cur = conn.cursor()
    cur.execute(
        q("""UPDATE users SET
             roll_no=?, full_name=?, role=?, username=?, project=?, process=?, state=?,
             hours_worked=?, m_target=?, phone=?, friend_phone=?,
             bank_account=?, ifsc_code=?, bank_details=?, address=?,
             kyc_status=?
             WHERE id=?""", ph),
        (
            (body.get("roll_no") or "").strip(),
            (body.get("full_name") or "").strip(),
            (body.get("role") or "EMPLOYEE").strip().upper(),
            (body.get("username") or "").strip(),
            (body.get("project") or "Tagging").strip(),
            (body.get("process") or "0").strip(),
            (body.get("state") or "Madurai").strip(),
            float(body.get("hours_worked") or 0),
            int(body.get("m_target") or 108000),
            (body.get("phone") or "").strip(),
            (body.get("friend_phone") or "").strip(),
            bank_acc, ifsc, f"{bank_acc} / {ifsc}".strip(" /"),
            (body.get("address") or "").strip(),
            (body.get("kyc_status") or "Pending").strip(),
            uid
        )
    )
    conn.commit()
    cur.close()
    conn.close()
    return jsonify({"ok": True})


if __name__ == "__main__":
    port = int(os.getenv("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=not USE_POSTGRES)
