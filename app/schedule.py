"""Simplified India Universal Immunisation Programme schedule (0-5 years).

Used only to build the "due this week" list in the demo. Due age is in days.
"""
from datetime import date, timedelta

SCHEDULE = [
    ("BCG", 0), ("OPV-0", 0), ("Hep B birth", 0),
    ("Penta-1", 42), ("OPV-1", 42), ("Rota-1", 42), ("IPV-1", 42),
    ("Penta-2", 70), ("OPV-2", 70), ("Rota-2", 70),
    ("Penta-3", 98), ("OPV-3", 98), ("Rota-3", 98), ("IPV-2", 98),
    ("MR-1", 274), ("Vitamin A-1", 274),
    ("MR-2", 487), ("DPT booster-1", 487), ("OPV booster", 487), ("Vitamin A-2", 487),
    ("DPT booster-2", 1826),
]

# Spoken family name -> scheduled doses it can satisfy, in order.
FAMILY = {
    "BCG": ["BCG"],
    "OPV": ["OPV-0", "OPV-1", "OPV-2", "OPV-3", "OPV booster"],
    "Hep B": ["Hep B birth"],
    "Penta": ["Penta-1", "Penta-2", "Penta-3"],
    "Rota": ["Rota-1", "Rota-2", "Rota-3"],
    "IPV": ["IPV-1", "IPV-2"],
    "MR": ["MR-1", "MR-2"],
    "Vitamin A": ["Vitamin A-1", "Vitamin A-2"],
    "DPT": ["DPT booster-1", "DPT booster-2"],
    "JE": [],
}


def resolve_doses(spoken, already_given):
    """Map spoken vaccine families to the next dose not yet given."""
    doses = []
    for fam in spoken:
        for dose in FAMILY.get(fam, []):
            if dose not in already_given and dose not in doses:
                doses.append(dose)
                break
    return doses


def follow_up(dob, given, on=None):
    """Doses already due but not given (within the last year), and the next scheduled dose after today."""
    if isinstance(dob, str):
        dob = date.fromisoformat(dob)
    on = on or date.today()
    pending, upcoming = [], None
    for dose, age_days in SCHEDULE:
        if dose in given:
            continue
        due = dob + timedelta(days=age_days)
        if due <= on:
            if (on - due).days < 365:
                pending.append(dose)
        elif upcoming is None or due < date.fromisoformat(upcoming[1]):
            upcoming = (dose, due.isoformat())
    return pending, upcoming


def due_doses(dob, given, on=None, horizon_days=7):
    """Doses due by on+horizon that are not given. Returns list of (dose, due_date, overdue)."""
    if isinstance(dob, str):
        dob = date.fromisoformat(dob)
    on = on or date.today()
    out = []
    for dose, age_days in SCHEDULE:
        if dose in given:
            continue
        due = dob + timedelta(days=age_days)
        # Doses more than a year overdue are left to the supervisor, not the weekly list.
        if due <= on + timedelta(days=horizon_days) and (on - due).days < 365:
            out.append((dose, due.isoformat(), due < on))
    return out
