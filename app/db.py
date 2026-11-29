"""SQLite storage and synthetic demo data. No real beneficiary data is ever stored here."""
import json
import os
import sqlite3
import threading
from datetime import date, datetime, timedelta

import growth
import schedule

DB_PATH = os.environ.get("BOLVAANI_DB", os.path.join(os.path.dirname(__file__), "..", "data", "bolvaani.db"))
_lock = threading.Lock()

CENTRES = ["Kendra 1 – Shivaji Nagar", "Kendra 2 – Rampur"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS beneficiaries (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  centre TEXT NOT NULL,
  name TEXT NOT NULL, name_local TEXT,
  guardian TEXT, guardian_local TEXT,
  type TEXT NOT NULL,              -- child | pregnant | lactating
  sex TEXT,                        -- M | F (children)
  dob TEXT,                        -- ISO date (children)
  dob_approx INTEGER DEFAULT 0,
  pregnancy_months REAL,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS entries (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  client_id TEXT UNIQUE,
  beneficiary_id INTEGER NOT NULL REFERENCES beneficiaries(id),
  created_at TEXT NOT NULL,
  recorded_at TEXT,                -- when the worker spoke (may be earlier if synced later)
  transcript TEXT, lang TEXT, source TEXT,
  weight_kg REAL, height_cm REAL, age_months REAL,
  z_score REAL, growth_flag TEXT,
  vaccines TEXT DEFAULT '[]',
  ration_given INTEGER, ration_next_due TEXT,
  deleted INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS vaccinations (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  beneficiary_id INTEGER NOT NULL REFERENCES beneficiaries(id),
  dose TEXT NOT NULL, given_on TEXT NOT NULL, entry_id INTEGER
);
"""

# (name, name_local, guardian, guardian_local, sex, age_days, centre_index, skipped_doses, weights_kg_history)
SEED_CHILDREN = [
    ("Pari", "परी", "Sunita", "सुनीता", "F", 731, 0, ["MR-2", "DPT booster-1", "OPV booster", "Vitamin A-2"], [9.0, 8.9]),
    ("Aman", "अमन", "Rekha", "रेखा", "M", 426, 0, [], [9.1, 9.4]),
    ("Riya", "रिया", "Pooja", "पूजा", "F", 305, 0, ["MR-1", "Vitamin A-1"], [7.2, 7.1]),
    ("Riya", "रिया", "Kavita", "कविता", "F", 912, 1, [], [11.6, 11.9]),
    ("Arjun", "अर्जुन", "Lakshmi", "लक्ष्मी", "M", 120, 0, ["Penta-3", "OPV-3", "Rota-3", "IPV-2"], [5.6, 6.1]),
    ("Sana", "सना", "Nasreen", "नसरीन", "F", 1096, 1, [], [10.4, 10.3]),
    ("Kabir", "कबीर", "Anjali", "अंजलि", "M", 1461, 1, [], [15.2, 15.6]),
    ("Ishita", "इशिता", "Geeta", "गीता", "F", 183, 0, [], [6.9, 7.3]),
    ("Rohan", "रोहन", "Savita", "सविता", "M", 609, 1, [], [10.8, 11.1]),
    ("Anaya", "अनाया", "Priya", "प्रिया", "F", 65, 0, [], [4.6, 5.0]),
    ("Vihaan", "विहान", "Shabnam", "शबनम", "M", 270, 1, [], [8.3, 8.6]),
    ("Diya", "दिया", "Usha", "उषा", "F", 1218, 1, [], [13.1, 13.5]),
    ("Om", "ओम", "Mamta", "ममता", "M", 548, 0, ["MR-2"], [9.6, 9.8]),
    ("Gauri", "गौरी", "Shobha", "शोभा", "F", 1644, 1, [], [15.0, 15.4]),
]
# (name, name_local, type, pregnancy_months, centre_index, weight history)
SEED_WOMEN = [
    ("Meena", "मीना", "pregnant", 6, 0, [50.5, 51.8]),
    ("Farzana", "फ़रज़ाना", "pregnant", 4, 1, [47.0, 47.9]),
    ("Kiran", "किरण", "pregnant", 8, 0, [55.2, 56.9]),
    ("Priya", "प्रिया", "lactating", None, 0, [52.0, 51.5]),
    ("Lakshmi", "लक्ष्मी", "lactating", None, 0, [49.0, 48.6]),
    ("Geeta", "गीता", "lactating", None, 0, [54.0, 53.2]),
]


def connect():
    os.makedirs(os.path.dirname(os.path.abspath(DB_PATH)), exist_ok=True)
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init(conn, reset=False):
    with _lock:
        if reset:
            conn.executescript("DROP TABLE IF EXISTS vaccinations; DROP TABLE IF EXISTS entries; DROP TABLE IF EXISTS beneficiaries;")
        conn.executescript(SCHEMA)
        if conn.execute("SELECT COUNT(*) FROM beneficiaries").fetchone()[0] == 0:
            _seed(conn)
        conn.commit()


def _now():
    return datetime.now().isoformat(timespec="seconds")


def _seed(conn, today=None):
    today = today or date.today()
    now = _now()
    for i, (name, local, guardian, g_local, sex, age_days, centre, skipped, weights) in enumerate(SEED_CHILDREN):
        dob = today - timedelta(days=age_days)
        cur = conn.execute(
            "INSERT INTO beneficiaries (centre, name, name_local, guardian, guardian_local, type, sex, dob, created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (CENTRES[centre], name, local, guardian, g_local, "child", sex, dob.isoformat(), now))
        bid = cur.lastrowid
        for dose, due_days in schedule.SCHEDULE:
            if due_days <= age_days - 10 and dose not in skipped:
                conn.execute("INSERT INTO vaccinations (beneficiary_id, dose, given_on) VALUES (?,?,?)",
                             (bid, dose, (dob + timedelta(days=due_days + 3)).isoformat()))
        # Two past growth measurements: ~5 weeks ago and 1-6 days ago
        for k, w in enumerate(weights):
            when = today - timedelta(days=(36 if k == 0 else 1 + (i % 6)))
            age_m = growth.age_in_months(dob, when)
            z = growth.weight_for_age_z(sex, age_m, w)
            ts = datetime.combine(when, datetime.min.time()).replace(hour=10 + (i % 6)).isoformat(timespec="seconds")
            conn.execute(
                "INSERT INTO entries (beneficiary_id, created_at, recorded_at, transcript, lang, source, weight_kg, age_months, "
                "z_score, growth_flag, ration_given) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (bid, ts, ts, "(demo history)", "hi", "seed", w, age_m, z, growth.classify(z),
                 1 if (k == 0 and 6 <= age_m <= 36) else None))
    for i, (name, local, typ, preg_m, centre, weights) in enumerate(SEED_WOMEN):
        cur = conn.execute(
            "INSERT INTO beneficiaries (centre, name, name_local, type, pregnancy_months, created_at) VALUES (?,?,?,?,?,?)",
            (CENTRES[centre], name, local, typ, preg_m, now))
        bid = cur.lastrowid
        for k, w in enumerate(weights):
            when = today - timedelta(days=(33 if k == 0 else 2 + (i % 5)))
            ts = datetime.combine(when, datetime.min.time()).replace(hour=11).isoformat(timespec="seconds")
            conn.execute(
                "INSERT INTO entries (beneficiary_id, created_at, recorded_at, transcript, lang, source, weight_kg, ration_given) "
                "VALUES (?,?,?,?,?,?,?,?)", (bid, ts, ts, "(demo history)", "hi", "seed", w, 1 if k == 0 else None))


# ---------- queries ----------

def beneficiary_dict(row, conn=None, today=None):
    b = dict(row)
    if b.get("dob"):
        b["age_months"] = growth.age_in_months(b["dob"], today)
    if conn is not None:
        b["vaccines_given"] = [r["dose"] for r in conn.execute(
            "SELECT dose FROM vaccinations WHERE beneficiary_id=? ORDER BY given_on", (b["id"],))]
        last = conn.execute(
            "SELECT weight_kg, z_score, growth_flag, recorded_at FROM entries WHERE beneficiary_id=? AND deleted=0 "
            "AND weight_kg IS NOT NULL ORDER BY recorded_at DESC LIMIT 1", (b["id"],)).fetchone()
        b["last_weight"] = dict(last) if last else None
    return b


def all_beneficiaries(conn):
    rows = conn.execute("SELECT * FROM beneficiaries ORDER BY centre, type, name").fetchall()
    return [beneficiary_dict(r, conn) for r in rows]


def get_beneficiary(conn, bid):
    row = conn.execute("SELECT * FROM beneficiaries WHERE id=?", (bid,)).fetchone()
    return beneficiary_dict(row, conn) if row else None


def history(conn, bid):
    rows = conn.execute("SELECT * FROM entries WHERE beneficiary_id=? AND deleted=0 ORDER BY recorded_at DESC", (bid,))
    return [_entry_dict(r) for r in rows]


def _entry_dict(r):
    e = dict(r)
    e["vaccines"] = json.loads(e.get("vaccines") or "[]")
    return e


def add_beneficiary(conn, name, guardian=None, sex=None, age_months=None, typ="child", centre=None, name_local=None,
                    guardian_local=None, pregnancy_months=None):
    dob = None
    if typ == "child" and age_months is not None:
        dob = (date.today() - timedelta(days=round(age_months * growth.DAYS_PER_MONTH))).isoformat()
    with _lock:
        cur = conn.execute(
            "INSERT INTO beneficiaries (centre, name, name_local, guardian, guardian_local, type, sex, dob, dob_approx, "
            "pregnancy_months, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (centre or CENTRES[0], name, name_local, guardian, guardian_local, typ, sex, dob, 1 if dob else 0,
             pregnancy_months, _now()))
        conn.commit()
    return get_beneficiary(conn, cur.lastrowid)


def save_entry(conn, bid, fields, transcript="", lang="hi", source="rules", client_id=None, recorded_at=None):
    """Save one confirmed entry. Idempotent on client_id (offline sync retries)."""
    if client_id:
        existing = conn.execute("SELECT * FROM entries WHERE client_id=?", (client_id,)).fetchone()
        if existing:
            return _entry_dict(existing), True
    b = get_beneficiary(conn, bid)
    if b is None:
        raise ValueError("unknown beneficiary")
    now = _now()
    recorded_at = recorded_at or now
    age_m = growth.age_in_months(b["dob"], date.fromisoformat(recorded_at[:10])) if b.get("dob") else None
    weight = fields.get("weight_kg")
    z = growth.weight_for_age_z(b.get("sex"), age_m, weight) if b["type"] == "child" else None
    flag = growth.classify(z)
    doses = schedule.resolve_doses(fields.get("vaccines_given") or [], set(b["vaccines_given"]))
    ration_next = None
    if fields.get("ration_next_month"):
        d = date.today()
        ration_next = (d.replace(day=1) + timedelta(days=32)).replace(day=1).isoformat()
    with _lock:
        cur = conn.execute(
            "INSERT INTO entries (client_id, beneficiary_id, created_at, recorded_at, transcript, lang, source, weight_kg, "
            "height_cm, age_months, z_score, growth_flag, vaccines, ration_given, ration_next_due) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (client_id, bid, now, recorded_at, transcript, lang, source, weight, fields.get("height_cm"), age_m, z, flag,
             json.dumps(doses), 1 if fields.get("ration_given") else (0 if fields.get("ration_given") is False else None),
             ration_next))
        eid = cur.lastrowid
        for dose in doses:
            conn.execute("INSERT INTO vaccinations (beneficiary_id, dose, given_on, entry_id) VALUES (?,?,?,?)",
                         (bid, dose, recorded_at[:10], eid))
        conn.commit()
    return _entry_dict(conn.execute("SELECT * FROM entries WHERE id=?", (eid,)).fetchone()), False


def undo_last(conn, minutes=5):
    cutoff = (datetime.now() - timedelta(minutes=minutes)).isoformat(timespec="seconds")
    row = conn.execute("SELECT * FROM entries WHERE deleted=0 AND source!='seed' AND created_at>=? "
                       "ORDER BY id DESC LIMIT 1", (cutoff,)).fetchone()
    if not row:
        return None
    with _lock:
        conn.execute("UPDATE entries SET deleted=1 WHERE id=?", (row["id"],))
        conn.execute("DELETE FROM vaccinations WHERE entry_id=?", (row["id"],))
        conn.commit()
    return _entry_dict(row)


def due_this_week(conn, today=None):
    today = today or date.today()
    out = {"vaccines": [], "ration": []}
    month_start = today.replace(day=1).isoformat()
    for b in all_beneficiaries(conn):
        if b["type"] == "child" and b.get("dob"):
            for dose, due, overdue in schedule.due_doses(b["dob"], set(b["vaccines_given"]), today):
                out["vaccines"].append({"beneficiary_id": b["id"], "name": b["name"], "name_local": b["name_local"],
                                        "guardian": b["guardian"], "dose": dose, "due": due, "overdue": overdue})
        eligible = (b["type"] in ("pregnant", "lactating") or
                    (b["type"] == "child" and 6 <= (b.get("age_months") or 0) <= 36))
        if eligible:
            got = conn.execute("SELECT 1 FROM entries WHERE beneficiary_id=? AND deleted=0 AND ration_given=1 "
                               "AND recorded_at>=?", (b["id"], month_start)).fetchone()
            if not got:
                out["ration"].append({"beneficiary_id": b["id"], "name": b["name"], "name_local": b["name_local"],
                                      "type": b["type"]})
    return out


def flagged(conn):
    """Latest growth measurement per child that is below -2 SD."""
    out = []
    for b in all_beneficiaries(conn):
        lw = b.get("last_weight")
        if b["type"] == "child" and lw and lw["growth_flag"] in ("moderate", "severe"):
            out.append({"beneficiary_id": b["id"], "name": b["name"], "name_local": b["name_local"],
                        "guardian": b["guardian"], "centre": b["centre"], "weight_kg": lw["weight_kg"],
                        "z_score": lw["z_score"], "flag": lw["growth_flag"], "recorded_at": lw["recorded_at"]})
    out.sort(key=lambda f: f["z_score"])
    return out


def registers(conn, kind):
    base = ("SELECT e.*, b.name, b.name_local, b.guardian, b.type AS btype, b.centre FROM entries e "
            "JOIN beneficiaries b ON b.id=e.beneficiary_id WHERE e.deleted=0 ")
    if kind == "growth":
        q = base + "AND e.weight_kg IS NOT NULL AND b.type='child' ORDER BY e.recorded_at DESC"
    elif kind == "immunisation":
        rows = conn.execute("SELECT v.*, b.name, b.name_local, b.guardian, b.centre FROM vaccinations v "
                            "JOIN beneficiaries b ON b.id=v.beneficiary_id ORDER BY v.given_on DESC LIMIT 300")
        return [dict(r) for r in rows]
    elif kind == "ration":
        q = base + "AND (e.ration_given IS NOT NULL OR e.ration_next_due IS NOT NULL) ORDER BY e.recorded_at DESC"
    elif kind == "visits":
        q = base + "ORDER BY e.recorded_at DESC"
    elif kind == "women":
        q = base + "AND b.type IN ('pregnant','lactating') ORDER BY e.recorded_at DESC"
    else:
        raise ValueError(kind)
    return [_entry_dict(r) for r in conn.execute(q + " LIMIT 300")]


def dashboard(conn, today=None):
    today = today or date.today()
    since = (today - timedelta(days=6)).isoformat()
    per_day = {}
    for r in conn.execute("SELECT b.centre, substr(e.recorded_at,1,10) AS day, COUNT(*) AS n FROM entries e "
                          "JOIN beneficiaries b ON b.id=e.beneficiary_id WHERE e.deleted=0 AND e.recorded_at>=? "
                          "GROUP BY b.centre, day", (since,)):
        per_day.setdefault(r["centre"], {})[r["day"]] = r["n"]
    days = [(today - timedelta(days=d)).isoformat() for d in range(6, -1, -1)]
    due = due_this_week(conn, today)
    voice_entries = conn.execute("SELECT COUNT(*) FROM entries WHERE deleted=0 AND source!='seed'").fetchone()[0]
    same_day = conn.execute("SELECT COUNT(*) FROM entries WHERE deleted=0 AND source!='seed' "
                            "AND substr(created_at,1,10)=substr(recorded_at,1,10)").fetchone()[0]
    return {
        "centres": CENTRES,
        "days": days,
        "entries_per_day": {c: [per_day.get(c, {}).get(d, 0) for d in days] for c in CENTRES},
        "flagged": flagged(conn),
        "overdue_vaccines": [v for v in due["vaccines"] if v["overdue"]],
        "ration_pending": len(due["ration"]),
        "voice_entries": voice_entries,
        "same_day_rate": round(same_day / voice_entries, 2) if voice_entries else None,
        "beneficiaries": conn.execute("SELECT COUNT(*) FROM beneficiaries").fetchone()[0],
    }
