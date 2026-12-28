import os
import re
import csv
import hashlib
import sqlite3

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)

SQLITE_PATH = os.getenv("SQLITE_PATH", os.path.join(BASE_DIR, "honos_offline_suite.db"))
USE_POSTGRES = bool(DATABASE_URL)

CSV_CANDIDATES = [
    os.getenv("EMPLOYEES_CSV_PATH", "").strip(),
    os.path.join(BASE_DIR, "vinsup_employees.csv"),
    "/home/praveen/Downloads/Team Matrix.xlsx - Vinsup Details.csv",
]


def hash_pw(pw: str) -> str:
    return hashlib.sha256((pw or "").encode("utf-8")).hexdigest()


def norm_date(d_str: str) -> str:
    if not d_str:
        return ""
    d_str = d_str.strip().replace("-", "/")
    parts = d_str.split("/")
    if len(parts) == 3:
        dd, mm, yyyy = parts
        if len(yyyy) == 5 and yyyy.startswith("2020"):
            yyyy = "2026"
        return f"{dd.zfill(2)}/{mm.zfill(2)}/{yyyy}"
    return d_str


def find_csv():
    for p in CSV_CANDIDATES:
        if p and os.path.exists(p):
            return p
    return None


def build_rows():
    csv_path = find_csv()
    rows = []
    if not csv_path:
        print("[SYNC] No CSV file found.")
        return rows

    with open(csv_path, "r", encoding="utf-8", errors="replace") as f:
        reader = csv.DictReader(f)
        used_usernames = set()
        for idx, r in enumerate(reader):
            cols = {k: (v or "").strip() for k, v in r.items() if k}
            no_raw = re.sub(r"\D", "", cols.get("No", "")) or str(idx + 1)
            no_str = no_raw.zfill(2)
            roll_no = f"EMP-{no_str}"
            full_name = " ".join(cols.get("NAME", "").split()) or f"Employee {no_str}"

            tokens = [re.sub(r"[^a-z0-9]", "", t.lower()) for t in full_name.split()]
            tokens = [t for t in tokens if t]
            base = tokens[0] if tokens else f"emp{no_str}"
            if len(base) <= 2 and len(tokens) > 1:
                base = tokens[1]
            uname = f"{base}{no_str}"
            while uname in used_usernames:
                uname = f"{base}{no_str}_{idx}"
            used_usernames.add(uname)

            mob = cols.get("MOBILE NO", "")
            pw_plain = mob[-4:] if len(mob) >= 4 else "1234"
            bank_acc = cols.get("Bank Account No", "")
            ifsc = cols.get("Bank IFSC No", "").upper()
            bank_name = cols.get("Bank Name", "")
            bank_details = " | ".join([x for x in [bank_name, bank_acc, ifsc] if x])
            addr = cols.get("ADDRESS FOR COMMUNICATION", "")
            pan = cols.get("PAN", "")

            docs = []
            if cols.get("Resume", "").lower() == "yes":
                docs.append("Resume")
            if pan:
                docs.append(f"PAN ({pan})")
            if cols.get("Mark Sheet", "").lower() == "yes":
                docs.append("Mark Sheet")
            if bank_acc or ifsc:
                docs.append("Bank")
            kyc_docs = ", ".join(docs)
            kyc_status = "Verified" if (bank_acc and ifsc and pan and addr) else "Pending"

            rows.append((
                roll_no, full_name, uname, hash_pw(pw_plain), pw_plain, "EMPLOYEE",
                "Tagging", "0", "Tamil Nadu", 4000, 108000, 124000, 0,
                mob, "", cols.get("E-Mail-ID", ""), norm_date(cols.get("DOB", "")),
                "", addr, norm_date(cols.get("DOJ", "")), "Day Shift",
                bank_acc, ifsc, bank_details, cols.get("Em.Person", ""),
                kyc_status, kyc_docs, "Active"
            ))
    return rows


def sync_all():
    rows = build_rows()
    if not rows:
        return 0

    if USE_POSTGRES:
        import psycopg2
        conn = psycopg2.connect(DATABASE_URL)
        cur = conn.cursor()
        for rec in rows:
            cur.execute("""
                INSERT INTO users (
                    roll_no, full_name, username, password_hash, old_password, role,
                    project, process, state, d_target, m_target, s_target, hours_worked,
                    phone, friend_phone, email, dob, gender, address, joining_date, shift,
                    bank_account, ifsc_code, bank_details, emergency_contact,
                    kyc_status, kyc_docs, status
                ) VALUES (
                    %s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s
                )
                ON CONFLICT (username) DO UPDATE SET
                    roll_no = EXCLUDED.roll_no,
                    full_name = EXCLUDED.full_name,
                    phone = EXCLUDED.phone,
                    email = EXCLUDED.email,
                    dob = EXCLUDED.dob,
                    address = EXCLUDED.address,
                    joining_date = EXCLUDED.joining_date,
                    bank_account = EXCLUDED.bank_account,
                    ifsc_code = EXCLUDED.ifsc_code,
                    bank_details = EXCLUDED.bank_details,
                    emergency_contact = EXCLUDED.emergency_contact,
                    kyc_status = EXCLUDED.kyc_status,
                    kyc_docs = EXCLUDED.kyc_docs,
                    status = EXCLUDED.status
            """, rec)
        conn.commit()
        cur.execute("SELECT COUNT(*) FROM users")
        total = cur.fetchone()[0]
        cur.close()
        conn.close()
        print(f"[POSTGRES] Synced {len(rows)} CSV records. Total users in DB: {total}")
        return total
    else:
        conn = sqlite3.connect(SQLITE_PATH)
        cur = conn.cursor()
        for rec in rows:
            cur.execute("""
                INSERT INTO users (
                    roll_no, full_name, username, password_hash, old_password, role,
                    project, process, state, d_target, m_target, s_target, hours_worked,
                    phone, friend_phone, email, dob, gender, address, joining_date, shift,
                    bank_account, ifsc_code, bank_details, emergency_contact,
                    kyc_status, kyc_docs, status
                ) VALUES (
                    ?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?
                )
                ON CONFLICT(username) DO UPDATE SET
                    roll_no = excluded.roll_no,
                    full_name = excluded.full_name,
                    phone = excluded.phone,
                    email = excluded.email,
                    dob = excluded.dob,
                    address = excluded.address,
                    joining_date = excluded.joining_date,
                    bank_account = excluded.bank_account,
                    ifsc_code = excluded.ifsc_code,
                    bank_details = excluded.bank_details,
                    emergency_contact = excluded.emergency_contact,
                    kyc_status = excluded.kyc_status,
                    kyc_docs = excluded.kyc_docs,
                    status = excluded.status
            """, rec)
        conn.commit()
        cur.execute("SELECT COUNT(*) FROM users")
        total = cur.fetchone()[0]
        cur.close()
        conn.close()
        print(f"[SQLITE] Synced {len(rows)} CSV records. Total users in DB: {total}")
        return total


if __name__ == "__main__":
    sync_all()
