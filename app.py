import sqlite3
import json
import hashlib
import secrets
import os
import urllib.request
from datetime import datetime
from http.server import HTTPServer, BaseHTTPRequestHandler
import webbrowser
import threading

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TEMPLATES_DIR = os.path.join(BASE_DIR, "templates")
DB_PATH = os.path.join(BASE_DIR, "honos_offline_suite.db")
SESSIONS = {}

ALERT_WEBHOOK_URL = os.environ.get("ALERT_WEBHOOK_URL", "").strip()
SMS_API_URL = os.environ.get("SMS_API_URL", "").strip()
SMS_API_KEY = os.environ.get("SMS_API_KEY", "").strip()

LINE_COLORS = [
    "#2563eb", "#16a34a", "#ea580c", "#9333ea", "#dc2626",
    "#0891b2", "#ca8a04", "#db2777", "#4f46e5", "#0d9488"
]

def hash_pw(pw: str) -> str:
    return hashlib.sha256(pw.encode("utf-8")).hexdigest()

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
    print(f"[{alert_type} -> {clean_numbers}] {message_text} | OTP={otp_code or '-'} | STATUS={status_label}")
    return clean_numbers, status_label, now_str

def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    c.execute('''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            roll_no TEXT UNIQUE NOT NULL,
            full_name TEXT NOT NULL,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            old_password TEXT DEFAULT '',
            role TEXT NOT NULL,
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
            status TEXT DEFAULT 'Active',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    c.execute("PRAGMA table_info(users)")
    existing_cols = {row[1] for row in c.fetchall()}
    for col, col_def in [
        ("bank_account", "TEXT DEFAULT ''"),
        ("ifsc_code", "TEXT DEFAULT ''"),
        ("old_password", "TEXT DEFAULT ''"),
        ("hours_worked", "REAL DEFAULT 0"),
        ("friend_phone", "TEXT DEFAULT ''")
    ]:
        if col not in existing_cols:
            c.execute(f"ALTER TABLE users ADD COLUMN {col} {col_def}")

    c.execute("SELECT id FROM users WHERE username = ?", ("admin",))
    if not c.fetchone():
        c.execute(
            """INSERT INTO users (roll_no, full_name, username, password_hash, old_password, role, project, process, state, status)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            ("ADM-01", "System Administrator", "admin", hash_pw("admin"), "admin", "ADMIN",
             "Tagging", "All", "Madurai", "Active")
        )

    c.execute('''
        CREATE TABLE IF NOT EXISTS attendance (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            att_date TEXT NOT NULL,
            check_in TEXT DEFAULT '',
            check_out TEXT DEFAULT '',
            status TEXT DEFAULT 'Present',
            approval_status TEXT DEFAULT 'Pending',
            approved_by TEXT DEFAULT '',
            remarks TEXT DEFAULT ''
        )
    ''')

    c.execute("PRAGMA table_info(attendance)")
    att_cols = {row[1] for row in c.fetchall()}
    for col, col_def in [
        ("approval_status", "TEXT DEFAULT 'Pending'"),
        ("approved_by", "TEXT DEFAULT ''")
    ]:
        if col not in att_cols:
            c.execute(f"ALTER TABLE attendance ADD COLUMN {col} {col_def}")

    c.execute('''
        CREATE TABLE IF NOT EXISTS hourly_production (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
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
    ''')

    c.execute('''
        CREATE TABLE IF NOT EXISTS sent_reports (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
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
    ''')

    c.execute('''
        CREATE TABLE IF NOT EXISTS security_alerts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            alert_time TEXT DEFAULT '',
            username TEXT DEFAULT '',
            role TEXT DEFAULT '',
            phone TEXT DEFAULT '',
            friend_phone TEXT DEFAULT '',
            otp_code TEXT DEFAULT '',
            message TEXT DEFAULT '',
            status TEXT DEFAULT ''
        )
    ''')

    conn.commit()
    conn.close()

def build_leaderboard(conn, month_str):
    conn.row_factory = sqlite3.Row
    c = conn.cursor()

    c.execute("""SELECT id, roll_no, full_name, username, role, project, state, m_target, hours_worked
                 FROM users WHERE UPPER(role) = 'EMPLOYEE' ORDER BY id ASC""")
    employees = [dict(r) for r in c.fetchall()]

    c.execute("""SELECT user_id,
                 SUM(s_09_10 + s_10_11 + s_11_12 + s_12_01 + s_01_02 +
                     s_02_03 + s_03_04 + s_04_05 + s_05_06 + s_06_07) AS h_total
                 FROM hourly_production WHERE work_date LIKE ? GROUP BY user_id""",
              (f"{month_str}%",))
    hourly_map = {row["user_id"]: (row["h_total"] or 0) for row in c.fetchall()}

    c.execute("""SELECT employee_id, SUM(units) AS r_total
                 FROM sent_reports WHERE (? = '' OR month = ? OR month LIKE ?)
                 GROUP BY employee_id""",
              (month_str, month_str, f"{month_str}%"))
    report_map = {row["employee_id"]: (row["r_total"] or 0) for row in c.fetchall()}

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

class Handler(BaseHTTPRequestHandler):
    def get_user(self):
        token = self.headers.get("Authorization", "")
        return SESSIONS.get(token)

    def send_json(self, code, data):
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.end_headers()
        self.wfile.write(json.dumps(data).encode("utf-8"))

    def serve_image(self, filename):
        candidate_paths = [
            os.path.join(TEMPLATES_DIR, filename),
            os.path.join(BASE_DIR, filename)
        ]
        found_path = next((p for p in candidate_paths if os.path.exists(p)), None)
        if not found_path:
            self.send_response(404)
            self.end_headers()
            return
        with open(found_path, "rb") as f:
            data = f.read()
        self.send_response(200)
        self.send_header("Content-Type", "image/png")
        self.end_headers()
        self.wfile.write(data)

    def serve_template(self, filename):
        candidate_paths = [
            os.path.join(TEMPLATES_DIR, filename),
            os.path.join(BASE_DIR, filename)
        ]
        found_path = next((p for p in candidate_paths if os.path.exists(p)), None)

        if found_path:
            with open(found_path, "r", encoding="utf-8") as f:
                content = f.read()
        else:
            content = f"""<!DOCTYPE html>
            <html><head><meta charset="UTF-8"><title>{filename}</title></head>
            <body style="font-family:Arial;padding:24px;">
              <h3>{filename} not found in templates/</h3>
              <p>Create <code>{os.path.join(TEMPLATES_DIR, filename)}</code> and paste the HTML code there.</p>
              <a href="/">Back to Login</a>
            </body></html>"""

        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(content.encode("utf-8"))

    def do_GET(self):
        path = self.path.split("?")[0]
        if path in ("/image_f53d5d.png", "/logo.png"):
            self.serve_image("image_f53d5d.png")
            return

        html_routes = {
            "/": "index.html",
            "/index.html": "index.html",
            "/admin.html": "admin.html",
            "/manager.html": "manager.html",
            "/hr.html": "hr.html",
            "/employee.html": "employee.html",
            "/performance.html": "performance.html"
        }
        if path in html_routes:
            self.serve_template(html_routes[path])
            return

        user = self.get_user()
        if not user:
            self.send_json(401, {"error": "Unauthorized"})
            return

        if path == "/api/me":
            self.send_json(200, {"user": user})
            return

        if path == "/api/performance/leaderboard":
            user_role = str(user.get("role", "")).upper()
            if user_role not in ("ADMIN", "MANAGER", "HR"):
                self.send_json(403, {"ok": False, "error": "Performance leaderboard is for ADMIN, MANAGER, and HR."})
                return
            qs = self.path.split("?")[1] if "?" in self.path else ""
            params = dict(p.split("=") for p in qs.split("&") if "=" in p)
            month_str = params.get("month", datetime.now().strftime("%Y-%m"))
            conn = sqlite3.connect(DB_PATH)
            leaderboard = build_leaderboard(conn, month_str)
            conn.close()
            self.send_json(200, {"ok": True, "month": month_str, "leaderboard": leaderboard})
            return

        if path == "/api/security/alerts":
            conn = sqlite3.connect(DB_PATH)
            conn.row_factory = sqlite3.Row
            c = conn.cursor()
            c.execute("SELECT * FROM security_alerts ORDER BY id DESC LIMIT 100")
            alerts = [dict(r) for r in c.fetchall()]
            conn.close()
            self.send_json(200, {"ok": True, "alerts": alerts})
            return

        if path == "/api/state":
            qs = self.path.split("?")[1] if "?" in self.path else ""
            params = dict(p.split("=") for p in qs.split("&") if "=" in p)
            work_date = params.get("date", "")
            month_str = params.get("month", "")

            conn = sqlite3.connect(DB_PATH)
            conn.row_factory = sqlite3.Row
            c = conn.cursor()

            c.execute("""SELECT id, roll_no, full_name, username, old_password, role, project, process, state,
                         d_target, m_target, s_target, hours_worked, phone, friend_phone, email, dob, gender, address,
                         joining_date, shift, bank_account, ifsc_code, bank_details,
                         emergency_contact, kyc_status, kyc_docs, status FROM users ORDER BY id ASC""")
            users = []
            for r in c.fetchall():
                d = dict(r)
                d["role"] = str(d.get("role", "EMPLOYEE")).upper()
                users.append(d)

            c.execute("""SELECT a.*, u.roll_no, u.full_name, u.project, u.role
                         FROM attendance a JOIN users u ON a.user_id = u.id
                         WHERE UPPER(u.role) = 'EMPLOYEE' ORDER BY a.id DESC""")
            attendance = [dict(r) for r in c.fetchall()]

            c.execute("SELECT * FROM hourly_production WHERE work_date = ?", (work_date,))
            hourly = [dict(r) for r in c.fetchall()]

            c.execute("""SELECT user_id,
                         SUM(s_09_10 + s_10_11 + s_11_12 + s_12_01 + s_01_02 +
                             s_02_03 + s_03_04 + s_04_05 + s_05_06 + s_06_07) AS m_total
                         FROM hourly_production WHERE work_date LIKE ? GROUP BY user_id""",
                      (f"{month_str}%",))
            monthly_totals = {row["user_id"]: (row["m_total"] or 0) for row in c.fetchall()}

            c.execute("SELECT * FROM sent_reports ORDER BY id DESC")
            sent_reports = [dict(r) for r in c.fetchall()]

            c.execute("SELECT * FROM security_alerts ORDER BY id DESC LIMIT 100")
            security_alerts = [dict(r) for r in c.fetchall()]

            leaderboard = build_leaderboard(conn, month_str)

            conn.close()
            self.send_json(200, {
                "users": users,
                "attendance": attendance,
                "hourly": hourly,
                "monthly_totals": monthly_totals,
                "sent_reports": sent_reports,
                "security_alerts": security_alerts,
                "leaderboard": leaderboard
            })

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}

        if self.path == "/api/security/alert":
            username = (body.get("username") or "").strip()
            role = (body.get("role") or "EMPLOYEE").strip().upper()
            req_phone = (body.get("phone") or "").strip()
            req_friend = (body.get("friend_phone") or "").strip()
            otp_code = (body.get("otp") or body.get("otp_code") or "").strip() or f"{secrets.randbelow(900000) + 100000:06d}"

            conn = sqlite3.connect(DB_PATH)
            conn.row_factory = sqlite3.Row
            c = conn.cursor()
            c.execute("SELECT phone, friend_phone FROM users WHERE username = ? OR LOWER(full_name) = LOWER(?)",
                      (username, username))
            u_row = c.fetchone()
            c.execute("SELECT phone, friend_phone FROM users WHERE username = 'admin'")
            a_row = c.fetchone()

            target_phone = req_phone or (u_row["phone"] if u_row and u_row["phone"] else "") or (a_row["phone"] if a_row and a_row["phone"] else "")
            target_friend = req_friend or (u_row["friend_phone"] if u_row and u_row["friend_phone"] else "") or (a_row["friend_phone"] if a_row and a_row["friend_phone"] else "")

            msg = body.get("message") or f"Alert for user '{username}' ({role}). Verification OTP: {otp_code}"
            sent_to, status_label, now_str = dispatch_mobile_alert(
                [target_phone, target_friend], msg, alert_type="ALERT_OTP", otp_code=otp_code
            )

            c.execute("""INSERT INTO security_alerts
                         (alert_time, username, role, phone, friend_phone, otp_code, message, status)
                         VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                      (now_str, username, role, target_phone, target_friend, otp_code, msg, status_label))
            conn.commit()
            conn.close()
            self.send_json(200, {"ok": True, "otp": otp_code, "sent_to": sent_to, "status": status_label})
            return

        if self.path == "/api/login":
            identifier = (body.get("name") or body.get("username") or "").strip()
            raw_pw = body.get("password", "")
            pw_hash = hash_pw(raw_pw)

            conn = sqlite3.connect(DB_PATH)
            conn.row_factory = sqlite3.Row
            c = conn.cursor()
            c.execute("""SELECT id, roll_no, full_name, username, role, project, status
                         FROM users
                         WHERE (username = ? OR LOWER(full_name) = LOWER(?)) AND password_hash = ?""",
                      (identifier, identifier, pw_hash))
            row = c.fetchone()

            if not row:
                c.execute("""SELECT username, role, phone, friend_phone FROM users
                             WHERE username = ? OR LOWER(full_name) = LOWER(?)""",
                          (identifier, identifier))
                u_rec = c.fetchone()
                c.execute("SELECT phone, friend_phone FROM users WHERE username = 'admin'")
                a_rec = c.fetchone()

                p_num = (u_rec["phone"] if u_rec and u_rec["phone"] else "") or (a_rec["phone"] if a_rec and a_rec["phone"] else "")
                f_num = (u_rec["friend_phone"] if u_rec and u_rec["friend_phone"] else "") or (a_rec["friend_phone"] if a_rec and a_rec["friend_phone"] else "")
                detected_role = str(u_rec["role"]).upper() if u_rec and u_rec["role"] else "UNKNOWN"
                otp_code = f"{secrets.randbelow(900000) + 100000:06d}"
                alert_msg = f"Failed login attempt for '{identifier}' ({detected_role}). Security OTP: {otp_code}"
                _, status_label, now_str = dispatch_mobile_alert(
                    [p_num, f_num], alert_msg, alert_type="WRONG_PASSWORD_OTP", otp_code=otp_code
                )
                c.execute("""INSERT INTO security_alerts
                             (alert_time, username, role, phone, friend_phone, otp_code, message, status)
                             VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                          (now_str, identifier, detected_role, p_num, f_num, otp_code, alert_msg, status_label))
                conn.commit()
                conn.close()
                self.send_json(401, {
                    "ok": False,
                    "error": "Invalid Name/Username or Password.",
                    "alert_sent_to": [n for n in (p_num, f_num) if n],
                    "otp": otp_code
                })
                return

            c.execute("UPDATE users SET old_password = ? WHERE id = ?", (raw_pw, row["id"]))
            conn.commit()
            conn.close()

            if row["status"] != "Active":
                self.send_json(403, {"ok": False, "error": "Account is Inactive."})
                return

            token = secrets.token_hex(24)
            user_obj = dict(row)
            user_obj["role"] = str(user_obj["role"]).upper()
            SESSIONS[token] = user_obj
            self.send_json(200, {"ok": True, "token": token, "user": user_obj})
            return

        user = self.get_user()
        if not user:
            self.send_json(401, {"error": "Unauthorized"})
            return

        user_role = str(user.get("role", "")).upper()

        if self.path == "/api/logout":
            SESSIONS.pop(self.headers.get("Authorization", ""), None)
            self.send_json(200, {"ok": True})
            return

        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()

        if self.path == "/api/admin/credentials":
            if user_role not in ("ADMIN", "MANAGER"):
                conn.close()
                self.send_json(403, {"ok": False, "error": "Admin/Manager only."})
                return
            new_user = body.get("username", "").strip()
            new_pw = body.get("password", "")
            if new_pw:
                c.execute("UPDATE users SET username = ?, password_hash = ?, old_password = ? WHERE id = ?",
                          (new_user, hash_pw(new_pw), new_pw, user["id"]))
            else:
                c.execute("UPDATE users SET username = ? WHERE id = ?", (new_user, user["id"]))
            user["username"] = new_user

        elif self.path == "/api/users/add":
            if user_role not in ("ADMIN", "MANAGER", "HR"):
                conn.close()
                self.send_json(403, {"ok": False, "error": "Permission denied."})
                return

            suffix = secrets.token_hex(3)
            roll_no = (body.get("roll_no") or "").strip() or f"EMP-{suffix.upper()}"
            full_name = (body.get("full_name") or "").strip() or f"Employee {suffix.upper()}"
            username = (body.get("username") or "").strip() or f"user_{suffix}"
            raw_pw = body.get("password") or "1234"
            role = (body.get("role") or "EMPLOYEE").strip().upper()
            m_target = int(body.get("m_target") or 108000)
            hours_worked = float(body.get("hours_worked") or 0)

            c.execute("SELECT id FROM users WHERE roll_no = ?", (roll_no,))
            if c.fetchone():
                roll_no = f"{roll_no}-{secrets.token_hex(2)}"

            c.execute("SELECT id FROM users WHERE username = ?", (username,))
            if c.fetchone():
                username = f"{username}_{secrets.token_hex(2)}"

            try:
                c.execute("""INSERT INTO users (
                    roll_no, full_name, username, password_hash, old_password, role, project, process, state,
                    d_target, m_target, s_target, hours_worked, phone, friend_phone, email, dob, gender, joining_date,
                    shift, emergency_contact, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""", (
                    roll_no, full_name, username, hash_pw(raw_pw), raw_pw, role,
                    body.get("project") or "Tagging", body.get("process") or "0",
                    body.get("state") or "Madurai", 4000, m_target, 124000, hours_worked,
                    body.get("phone") or "", body.get("friend_phone") or "",
                    body.get("email") or "", body.get("dob") or "",
                    body.get("gender") or "", body.get("joining_date") or "",
                    body.get("shift") or "Day Shift", body.get("emergency_contact") or "",
                    body.get("status") or "Active"
                ))
            except sqlite3.IntegrityError as e:
                conn.close()
                self.send_json(400, {"ok": False, "error": f"Database constraint error: {e}"})
                return

        elif self.path == "/api/kyc/save":
            target_uid = int(body.get("user_id", user["id"]))
            if user_role == "EMPLOYEE" and user["id"] != target_uid:
                conn.close()
                self.send_json(403, {"ok": False, "error": "Employees can only update their own record."})
                return

            bank_acc = body.get("bank_account", "").strip()
            ifsc = body.get("ifsc_code", "").strip().upper()
            address = body.get("address", "").strip()
            kyc_status = body.get("kyc_status", "Pending").strip()
            kyc_docs = body.get("kyc_docs", "").strip()
            hours_worked = float(body.get("hours_worked", 0))
            phone = body.get("phone", "").strip()
            friend_phone = body.get("friend_phone", "").strip()

            c.execute("""UPDATE users SET
                bank_account=?, ifsc_code=?, bank_details=?, address=?, kyc_status=?, kyc_docs=?,
                hours_worked=?,
                phone=CASE WHEN ?!='' THEN ? ELSE phone END,
                friend_phone=CASE WHEN ?!='' THEN ? ELSE friend_phone END
                WHERE id=?""", (
                bank_acc, ifsc, f"{bank_acc} / {ifsc}".strip(" /"),
                address, kyc_status, kyc_docs, hours_worked,
                phone, phone, friend_phone, friend_phone, target_uid
            ))

        elif self.path == "/api/users/inline_update":
            if user_role not in ("ADMIN", "MANAGER"):
                conn.close()
                self.send_json(403, {"ok": False, "error": "Only Admin/Manager can edit summary rows."})
                return

            uid = int(body["id"])
            roll_no = body.get("roll_no", "").strip()
            full_name = body.get("full_name", "").strip()
            username = body.get("username", "").strip()
            role_val = body.get("role", "EMPLOYEE").strip().upper()
            bank_acc = body.get("bank_account", "").strip()
            ifsc = body.get("ifsc_code", "").strip().upper()
            hours_worked = float(body.get("hours_worked", 0))
            m_target = int(body.get("m_target", 108000))
            phone = body.get("phone", "").strip()
            friend_phone = body.get("friend_phone", "").strip()

            c.execute("SELECT id FROM users WHERE roll_no = ? AND id != ?", (roll_no, uid))
            if c.fetchone():
                conn.close()
                self.send_json(400, {"ok": False, "error": f"Roll No '{roll_no}' already exists."})
                return

            c.execute("SELECT id FROM users WHERE username = ? AND id != ?", (username, uid))
            if c.fetchone():
                conn.close()
                self.send_json(400, {"ok": False, "error": f"Username '{username}' already exists."})
                return

            c.execute("""UPDATE users SET
                roll_no=?, full_name=?, role=?, username=?, project=?, process=?, state=?,
                hours_worked=?, m_target=?, phone=?, friend_phone=?,
                bank_account=?, ifsc_code=?, bank_details=?, address=?,
                kyc_status=?, kyc_docs=?, status=?
                WHERE id=?""", (
                roll_no, full_name, role_val, username, body.get("project", "Tagging"),
                body.get("process", "0"), body.get("state", "Madurai"),
                hours_worked, m_target, phone, friend_phone,
                bank_acc, ifsc, f"{bank_acc} / {ifsc}".strip(" /"),
                body.get("address", ""), body.get("kyc_status", "Pending"),
                body.get("kyc_docs", ""), body.get("status", "Active"), uid
            ))

            if body.get("new_password"):
                npw = body["new_password"]
                c.execute("UPDATE users SET password_hash=?, old_password=? WHERE id=?", (hash_pw(npw), npw, uid))

        elif self.path == "/api/users/delete":
            if user_role not in ("ADMIN", "MANAGER"):
                conn.close()
                self.send_json(403, {"ok": False, "error": "Permission denied."})
                return
            c.execute("DELETE FROM users WHERE id = ? AND username != 'admin'", (body["id"],))

        elif self.path == "/api/users/kyc":
            if user_role not in ("ADMIN", "MANAGER", "HR"):
                conn.close()
                self.send_json(403, {"ok": False, "error": "Permission denied."})
                return
            c.execute("UPDATE users SET kyc_status=?, kyc_docs=? WHERE id=?",
                      (body.get("kyc_status", "Pending"), body.get("kyc_docs", ""), body["id"]))

        elif self.path == "/api/attendance/request":
            att_status = (body.get("status") or "Present").strip()
            if att_status not in ("Present", "Absent", "Half Day", "Work From Home"):
                att_status = "Present"
            att_date = (body.get("att_date") or datetime.now().strftime("%Y-%m-%d")).strip()
            target_uid = int(body.get("user_id", user["id"]))
            if user_role == "EMPLOYEE":
                target_uid = int(user["id"])

            check_in = body.get("check_in") or ("09:00" if att_status != "Absent" else "")
            check_out = body.get("check_out") or ("19:00" if att_status != "Absent" else "")
            remarks = body.get("remarks", "").strip()

            c.execute("SELECT id FROM attendance WHERE user_id = ? AND att_date = ?", (target_uid, att_date))
            existing = c.fetchone()
            if existing:
                c.execute("""UPDATE attendance SET check_in=?, check_out=?, status=?, approval_status='Pending', approved_by='', remarks=?
                             WHERE id=?""",
                          (check_in, check_out, att_status, remarks, existing[0]))
            else:
                c.execute("""INSERT INTO attendance (user_id, att_date, check_in, check_out, status, approval_status, approved_by, remarks)
                             VALUES (?, ?, ?, ?, ?, 'Pending', '', ?)""",
                          (target_uid, att_date, check_in, check_out, att_status, remarks))

        elif self.path == "/api/attendance/approve":
            if user_role not in ("ADMIN", "MANAGER", "HR"):
                conn.close()
                self.send_json(403, {"ok": False, "error": "Only Manager, Admin, or HR can approve attendance."})
                return
            att_id = body.get("attendance_id") or body.get("id")
            decision = (body.get("decision") or body.get("approval_status") or "Approved").strip()
            if decision not in ("Approved", "Rejected", "Pending"):
                decision = "Approved"
            approver_label = f"{user_role} ({user.get('full_name') or user.get('username')})"
            c.execute("UPDATE attendance SET approval_status=?, approved_by=? WHERE id=?",
                      (decision, approver_label, int(att_id)))

        elif self.path == "/api/attendance/add":
            if user_role not in ("ADMIN", "MANAGER", "HR"):
                conn.close()
                self.send_json(403, {"ok": False, "error": "Only HR, Manager, or Admin can mark attendance."})
                return
            c.execute("SELECT role FROM users WHERE id = ?", (body["user_id"],))
            r = c.fetchone()
            if not r or str(r[0]).upper() != "EMPLOYEE":
                conn.close()
                self.send_json(400, {"ok": False, "error": "Attendance applies only to employees."})
                return
            auto_approval = "Approved" if user_role == "MANAGER" else "Pending"
            approver = f"{user_role} ({user.get('full_name') or user.get('username')})" if auto_approval == "Approved" else ""
            c.execute("""INSERT INTO attendance (user_id, att_date, check_in, check_out, status, approval_status, approved_by, remarks)
                         VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                      (body["user_id"], body["att_date"], body.get("check_in", ""),
                       body.get("check_out", ""), body["status"], auto_approval, approver, body.get("remarks", "")))

        elif self.path == "/api/monthly/update":
            if user_role not in ("ADMIN", "MANAGER"):
                conn.close()
                self.send_json(403, {"ok": False, "error": "Only Admin/Manager can edit Monthly Sheet fields."})
                return
            c.execute("""UPDATE users SET project=?, state=?, hours_worked=?, m_target=?
                         WHERE id=?""",
                      (body["project"], body["state"], float(body.get("hours_worked", 0)),
                       int(body["m_target"]), int(body["user_id"])))

        elif self.path == "/api/reports/send":
            c.execute("""INSERT INTO sent_reports (
                employee_id, employee_name, roll_no, recipient, title, units, hours_worked, month, summary, sent_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""", (
                body.get("employee_id"), body.get("employee_name", ""), body.get("roll_no", ""),
                body.get("recipient", "ADMIN"), body.get("title", ""), int(body.get("units", 0)),
                float(body.get("hours_worked", 0)), body.get("month", ""), body.get("summary", ""),
                body.get("sent_at", "")
            ))
            if body.get("employee_id") and body.get("hours_worked") is not None:
                c.execute("UPDATE users SET hours_worked = ? WHERE id = ?",
                          (float(body["hours_worked"]), int(body["employee_id"])))

        conn.commit()
        conn.close()
        self.send_json(200, {"ok": True})

    def log_message(self, format, *args):
        pass

if __name__ == "__main__":
    init_db()
    port = 5574
    server = HTTPServer(("127.0.0.1", port), Handler)
    print(f"HONOS_OFFLINE_SUITE running at http://127.0.0.1:{port}")
    print(f"Templates directory: {TEMPLATES_DIR}")
    threading.Timer(0.8, lambda: webbrowser.open(f"http://127.0.0.1:{port}")).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")