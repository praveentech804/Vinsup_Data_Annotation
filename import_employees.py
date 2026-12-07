import sqlite3
import hashlib
import os
import re
import csv

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "honos_offline_suite.db")
CSV_PATH = "/home/praveen/Downloads/Team Matrix.xlsx - Vinsup Details.csv"


def hash_pw(pw: str) -> str:
    return hashlib.sha256(pw.encode("utf-8")).hexdigest()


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


def build_rows():
    rows = []
    if os.path.exists(CSV_PATH):
        with open(CSV_PATH, "r", encoding="utf-8", errors="replace") as f:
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
                    roll_no, full_name, uname, hash_pw(pw_plain), "employee",
                    "Tagging", "0", "Tamil Nadu", 4000, 108000, 124000,
                    mob, cols.get("E-Mail-ID", ""), norm_date(cols.get("DOB", "")),
                    "", addr, norm_date(cols.get("DOJ", "")), "Day Shift",
                    bank_acc, ifsc, bank_details, cols.get("Em.Person", ""),
                    kyc_status, kyc_docs, "Active"
                ))
    else:
        print(f"CSV file not found at: {CSV_PATH}")
    return rows


def import_all():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    rows = build_rows()
    inserted = 0
    for rec in rows:
        c.execute("""
            INSERT OR IGNORE INTO users (
                roll_no, full_name, username, password_hash, role,
                project, process, state, d_target, m_target, s_target,
                phone, email, dob, gender, address, joining_date, shift,
                bank_account, ifsc_code, bank_details, emergency_contact,
                kyc_status, kyc_docs, status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, rec)
        inserted += c.rowcount

    conn.commit()
    conn.close()
    print(f"Processed {len(rows)} records. Newly inserted: {inserted}.")


if __name__ == "__main__":
    import_all()