"""WHO weight-for-age z-scores (WHO Child Growth Standards 2006, 0-60 months).

Uses the LMS method with WHO's restricted application beyond +/-3 SD.
The result is a screening flag for human review, never a diagnosis.
"""
import json
import math
import os
from datetime import date

_DATA = os.path.join(os.path.dirname(__file__), "data", "who_wfa_lms.json")
with open(_DATA, encoding="utf-8") as fh:
    _TABLES = json.load(fh)

DAYS_PER_MONTH = 30.4375


def _lms(sex, age_months):
    rows = _TABLES["boys" if sex == "M" else "girls"]
    if age_months <= 0:
        return rows[0][1:]
    if age_months >= 60:
        return rows[60][1:]
    lo = int(math.floor(age_months))
    frac = age_months - lo
    a, b = rows[lo], rows[lo + 1]
    return tuple(a[i] + (b[i] - a[i]) * frac for i in (1, 2, 3))


def _value_at(L, M, S, z):
    return M * (1 + L * S * z) ** (1 / L)


def weight_for_age_z(sex, age_months, weight_kg):
    """Return the WHO weight-for-age z-score, or None if out of scope."""
    if sex not in ("M", "F") or age_months is None or weight_kg is None:
        return None
    if age_months < 0 or age_months > 60 or weight_kg <= 0:
        return None
    L, M, S = _lms(sex, age_months)
    z = ((weight_kg / M) ** L - 1) / (L * S)
    if z > 3:
        sd3 = _value_at(L, M, S, 3)
        sd23 = sd3 - _value_at(L, M, S, 2)
        z = 3 + (weight_kg - sd3) / sd23
    elif z < -3:
        sd3 = _value_at(L, M, S, -3)
        sd23 = _value_at(L, M, S, -2) - sd3
        z = -3 + (weight_kg - sd3) / sd23
    return round(z, 2)


def classify(z):
    """normal / moderate (below -2 SD) / severe (below -3 SD)."""
    if z is None:
        return None
    if z < -3:
        return "severe"
    if z < -2:
        return "moderate"
    return "normal"


def age_in_months(dob, on=None):
    if isinstance(dob, str):
        dob = date.fromisoformat(dob)
    on = on or date.today()
    return round((on - dob).days / DAYS_PER_MONTH, 2)


def cutoffs(sex, age_months):
    """Weights at -3 SD and -2 SD, for explaining a flag."""
    L, M, S = _lms(sex, age_months)
    return round(_value_at(L, M, S, -3), 2), round(_value_at(L, M, S, -2), 2)
