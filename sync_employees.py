import os, re, csv, hashlib, sqlite3

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)
SQLITE_PATH = os.getenv("SQLITE_PATH", os.path.join(BASE_DIR, "honos_offline_suite.db"))
USE_POSTGRES = bool(DATABASE_URL)

def hash_pw(pw: str) -> str:
    return hashlib.sha256((pw or "").encode("utf-8")).hexdigest()

def find_csv():
    for p in [
        os.getenv("EMPLOYEES_CSV_PATH", "").strip(),
        os.path.join(BASE_DIR, "vinsup_employees.csv"),
        os.path.expanduser("~/Downloads/Team Matrix.xlsx - Vinsup Details.csv"),
    ]:
        if p and os.path.exists(p):
            return p
    return None

def build_rows():
    p = find_csv()
    if not p:
        print("[SYNC] No CSV file found.")
        return []
    rows = []
    with open(p, "r", encoding="utf-8", errors="replace") as f:
        reader = csv.DictReader(f)
        seen = set()
        for idx, r in enumerate(reader):
            cols = {k.strip(): (v or "").strip() for k, v in r.items() if k}
            name = " ".join((cols.get("NAME") or cols.get("Name") or cols.get("Employee") or "").split())
            if not name:
                continue
            no_raw = re.sub(r"\D", "", cols.get("No", "")) or str(idx + 1)
            no_str = no_raw.zfill(2)
            roll_no = f"EMP-{no_str}"
            parts = [re.sub(r"[^a-z0-9]", "", t.lower()) for t in name.split()]
            parts = [t for t in parts if t]
            base = parts[0] if parts else f"emp{no_str}"
            uname = f"{base}{no_str}"
            while uname in seen:
                uname = f"{base}{no_str}_{idx}"
            seen.add(uname)
            mob = cols.get("MOBILE NO", "") or cols.get("Phone", "")
            pw_plain = mob[-4:] if len(mob) >= 4 else "1234"
            bank_acc = cols.get("Bank Account No", "")
            ifsc = cols.get("Bank IFSC No", "").upper()
            addr = cols.get("ADDRESS FOR COMMUNICATION", "")
            kyc_status = "Verified" if (bank_acc and ifsc and addr) else "Pending"
            rows.append((
                roll_no, name, uname, hash_pw(pw_plain), pw_plain, "EMPLOYEE",
                "Tagging", "0", "Tamil Nadu", 4000, 108000, 124000, 0,
                mob, "", cols.get("E-Mail-ID", ""), cols.get("DOB", ""),
                "", addr, cols.get("DOJ", ""), "Day Shift",
                bank_acc, ifsc, f"{bank_acc} | {ifsc}".strip(" |"),
                cols.get("Em.Person", ""), kyc_status, "", "Active"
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
                ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (username) DO UPDATE SET
                    full_name = EXCLUDED.full_name,
                    phone = EXCLUDED.phone,
                    email = EXCLUDED.email,
                    address = EXCLUDED.address,
                    bank_account = EXCLUDED.bank_account,
                    ifsc_code = EXCLUDED.ifsc_code,
                    kyc_status = EXCLUDED.kyc_status,
                    status = EXCLUDED.status
            """, rec)
        conn.commit()
        cur.execute("SELECT COUNT(*) FROM users")
        total = cur.fetchone()[0]
        cur.close()
        conn.close()
        print(f"[POSTGRES] Synced {len(rows)} rows. Total users: {total}")
        return total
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
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(username) DO UPDATE SET
                full_name = excluded.full_name,
                phone = excluded.phone,
                email = excluded.email,
                address = excluded.address,
                bank_account = excluded.bank_account,
                ifsc_code = excluded.ifsc_code,
                kyc_status = excluded.kyc_status,
                status = excluded.status
        """, rec)
    conn.commit()
    cur.execute("SELECT COUNT(*) FROM users")
    total = cur.fetchone()[0]
    cur.close()
    conn.close()
    print(f"[SQLITE] Synced {len(rows)} rows. Total users: {total}")
    return total

if __name__ == "__main__":
    sync_all()
