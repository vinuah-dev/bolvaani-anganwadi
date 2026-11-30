"""Spoken replies in Hindi, Marathi and English, plus beneficiary matching."""
import difflib
import re

LANGS = ("hi", "mr", "en")


def _nm(b, lang):
    if b is None:
        return ""
    return (b.get("name_local") if lang in ("hi", "mr") and b.get("name_local") else b.get("name")) or ""


def _gd(b, lang):
    return (b.get("guardian_local") if lang in ("hi", "mr") and b.get("guardian_local") else b.get("guardian")) or ""


def _num(v):
    if v is None:
        return ""
    return str(int(v)) if float(v).is_integer() else str(round(v, 1))


def age_phrase(months, lang):
    if months is None:
        return ""
    months = int(round(months))
    y, m = divmod(months, 12)
    words = {
        "hi": ("साल", "महीने"), "mr": ("वर्षे", "महिने"), "en": ("years", "months"),
    }[lang]
    if y and m:
        return f"{y} {words[0]} {m} {words[1]}"
    if y:
        return f"{y} {words[0]}"
    return f"{m} {words[1]}"


def relation(b, lang):
    g = _gd(b, lang)
    if not g:
        return ""
    if b.get("type") != "child":
        return ""
    if lang == "hi":
        return f"{g} की {'बेटी' if b.get('sex') == 'F' else 'बेटा' if b.get('sex') == 'M' else 'संतान'}"
    if lang == "mr":
        return f"{g}{'ची मुलगी' if b.get('sex') == 'F' else 'चा मुलगा' if b.get('sex') == 'M' else 'चे बाळ'}"
    return f"{'daughter' if b.get('sex') == 'F' else 'son' if b.get('sex') == 'M' else 'child'} of {g}"


def readback(b, fields, lang):
    """Read the interpreted entry back for confirmation."""
    parts = [_nm(b, lang)]
    rel = relation(b, lang)
    if rel:
        parts.append(rel)
    if b.get("type") == "child":
        parts.append(age_phrase(b.get("age_months") or fields.get("age_months"), lang))
    elif b.get("type") == "pregnant":
        pm = fields.get("pregnancy_months") or b.get("pregnancy_months")
        parts.append({"hi": f"गर्भवती, {_num(pm)} महीने" if pm else "गर्भवती",
                      "mr": f"गरोदर, {_num(pm)} महिने" if pm else "गरोदर",
                      "en": f"pregnant, {_num(pm)} months" if pm else "pregnant"}[lang])
    elif b.get("type") == "lactating":
        parts.append({"hi": "धात्री माँ", "mr": "स्तनदा माता", "en": "lactating mother"}[lang])
    head = ", ".join(p for p in parts if p)
    sent = [head]
    w, h = fields.get("weight_kg"), fields.get("height_cm")
    if w is not None:
        sent.append({"hi": f"वज़न {_num(w)} किलो", "mr": f"वजन {_num(w)} किलो", "en": f"Weight {_num(w)} kilo"}[lang])
    if h is not None:
        sent.append({"hi": f"लंबाई {_num(h)} सेंटीमीटर", "mr": f"उंची {_num(h)} सेंटीमीटर",
                     "en": f"Height {_num(h)} centimetres"}[lang])
    vac = fields.get("vaccines_given") or []
    if vac:
        v = ", ".join(vac)
        sent.append({"hi": f"आज {v} का टीका", "mr": f"आज {v} लस", "en": f"{v} vaccine today"}[lang])
    if fields.get("ration_given"):
        sent.append({"hi": "आज राशन दिया", "mr": "आज रेशन दिले", "en": "Ration given today"}[lang])
    if fields.get("ration_next_month"):
        sent.append({"hi": "अगले महीने राशन", "mr": "पुढच्या महिन्यात रेशन", "en": "Ration due next month"}[lang])
    sent.append({"hi": "सही है?", "mr": "बरोबर आहे का?", "en": "Is this correct?"}[lang])
    return ". ".join(sent)


def ask_missing(b, field, lang):
    n = _nm(b, lang)
    if field == "weight_kg":
        return {"hi": f"{n} का वज़न कितना है?", "mr": f"{n}चे वजन किती आहे?", "en": f"What is {n}'s weight?"}[lang]
    return {"hi": "कृपया फिर से बताइए।", "mr": "कृपया पुन्हा सांगा.", "en": "Please say that again."}[lang]


def ask_new(name, lang, typ=None):
    if typ in ("pregnant", "lactating"):
        what = {"pregnant": {"hi": "गर्भवती महिला", "mr": "गरोदर महिला", "en": "pregnant woman"},
                "lactating": {"hi": "धात्री माँ", "mr": "स्तनदा माता", "en": "lactating mother"}}[typ][lang]
        return {"hi": f"{name} नाम की कोई लाभार्थी नहीं मिली। नई {what} के रूप में जोड़ना है?",
                "mr": f"{name} नावाची लाभार्थी सापडली नाही. नवीन {what} म्हणून जोडायचे का?",
                "en": f"No one called {name} found. Add as a new {what}?"}[lang]
    return {"hi": f"{name} नाम का कोई लाभार्थी नहीं मिला। नया बच्चा जोड़ना है?",
            "mr": f"{name} नावाचा लाभार्थी सापडला नाही. नवीन बाळ जोडायचे का?",
            "en": f"No one called {name} found. Add as a new child?"}[lang]


def ask_choose(cands, lang):
    ordinals = {"hi": ["पहला", "दूसरा", "तीसरा"], "mr": ["पहिला", "दुसरा", "तिसरा"], "en": ["first", "second", "third"]}[lang]
    opts = []
    for i, c in enumerate(cands[:3]):
        desc = ", ".join(p for p in (relation(c, lang), age_phrase(c.get("age_months"), lang) if c.get("type") == "child" else "") if p)
        opts.append(f"{ordinals[i]}: {desc or c.get('centre')}")
    head = {"hi": f"{len(cands)} {_nm(cands[0], lang)} मिले।", "mr": f"{len(cands)} {_nm(cands[0], lang)} सापडले.",
            "en": f"Found {len(cands)} named {_nm(cands[0], lang)}."}[lang]
    tail = {"hi": "कौन सा?", "mr": "कोणता?", "en": "Which one?"}[lang]
    return f"{head} " + "; ".join(opts) + f". {tail}"


def ask_repeat_value(value, field, lang):
    v = _num(value)
    if field == "weight_kg":
        return {"hi": f"वज़न {v} किलो बोला? कृपया दोबारा बताइए।", "mr": f"वजन {v} किलो म्हणालात? कृपया पुन्हा सांगा.",
                "en": f"Did you say {v} kilo? Please say the weight again."}[lang]
    return {"hi": f"लंबाई {v} सेंटीमीटर बोला? कृपया दोबारा बताइए।", "mr": f"उंची {v} सेंटीमीटर म्हणालात? कृपया पुन्हा सांगा.",
            "en": f"Did you say {v} centimetres? Please say the height again."}[lang]


def saved(b, entry, lang, online=True):
    n = _nm(b, lang)
    msg = {"hi": "एंट्री सेव हो गई।", "mr": "नोंद जतन झाली.", "en": "Entry saved."}[lang]
    flag = entry.get("growth_flag")
    if flag in ("moderate", "severe"):
        sev = {"moderate": {"hi": "कम", "mr": "कमी", "en": "low"}, "severe": {"hi": "बहुत कम", "mr": "खूप कमी", "en": "very low"}}[flag][lang]
        msg += " " + {"hi": f"ध्यान दें: {n} का वज़न उम्र के हिसाब से {sev} है। इस माप को समीक्षा के लिए फ़्लैग किया गया है। "
                            + ("यह सुपरवाइज़र डैशबोर्ड पर दिखेगा।" if online else "इंटरनेट आने पर सुपरवाइज़र डैशबोर्ड पर अलर्ट दिखेगा।"),
                      "mr": f"लक्ष द्या: {n}चे वजन वयाच्या मानाने {sev} आहे. हे मोजमाप तपासणीसाठी चिन्हांकित केले आहे. "
                            + ("हे पर्यवेक्षिका डॅशबोर्डवर दिसेल." if online else "इंटरनेट आल्यावर पर्यवेक्षिका डॅशबोर्डवर दिसेल."),
                      "en": f"Note: {n}'s weight is {sev} for age. This measurement is flagged for review. "
                            + ("It will show on the supervisor dashboard." if online else "The supervisor will see it once you are online.")}[lang]
    return msg


def due_answer(due, lang):
    vac = due["vaccines"]
    names = []
    for v in vac:
        nm = v["name_local"] if lang in ("hi", "mr") and v.get("name_local") else v["name"]
        if nm not in names:
            names.append(nm)
    if not names:
        return {"hi": "इस हफ़्ते किसी का टीका बाकी नहीं है।", "mr": "या आठवड्यात कोणाचीही लस बाकी नाही.",
                "en": "No vaccines are due this week."}[lang]
    joined = _join(names, lang)
    return {"hi": f"इस हफ़्ते {len(names)} बच्चों का टीका बाकी है: {joined}।",
            "mr": f"या आठवड्यात {len(names)} बाळांची लस बाकी आहे: {joined}.",
            "en": f"{len(names)} children have vaccines due this week: {joined}."}[lang]


def flags_answer(flags, lang):
    if not flags:
        return {"hi": "अभी किसी बच्चे का वज़न फ़्लैग नहीं है।", "mr": "सध्या कोणत्याही बाळाचे वजन चिन्हांकित नाही.",
                "en": "No child is flagged right now."}[lang]
    names = _join([f["name_local"] if lang in ("hi", "mr") and f.get("name_local") else f["name"] for f in flags], lang)
    return {"hi": f"{len(flags)} बच्चों का वज़न उम्र के हिसाब से कम है: {names}।",
            "mr": f"{len(flags)} बाळांचे वजन वयाच्या मानाने कमी आहे: {names}.",
            "en": f"{len(flags)} children are underweight for age: {names}."}[lang]


def _join(items, lang):
    if len(items) == 1:
        return items[0]
    conj = {"hi": " और ", "mr": " आणि ", "en": " and "}[lang]
    return ", ".join(items[:-1]) + conj + items[-1]


def undone(entry, lang):
    if entry is None:
        return {"hi": "पिछले 5 मिनट में कोई एंट्री नहीं है।", "mr": "मागील 5 मिनिटांत कोणतीही नोंद नाही.",
                "en": "There is no entry from the last 5 minutes to undo."}[lang]
    return {"hi": "पिछली एंट्री हटा दी गई।", "mr": "मागची नोंद काढली.", "en": "The last entry was removed."}[lang]


def not_understood(lang):
    return {"hi": "समझ नहीं आया, कृपया फिर से बोलिए।", "mr": "समजले नाही, कृपया पुन्हा बोला.",
            "en": "Sorry, I did not understand. Please say it again."}[lang]


def cancelled(lang):
    return {"hi": "ठीक है, क्या बदलना है? सही जानकारी बोलिए।", "mr": "ठीक आहे, काय बदलायचे? बरोबर माहिती सांगा.",
            "en": "Okay, what should change? Say the correct detail."}[lang]


# ---------- matching ----------

def _simple(s):
    s = (s or "").lower().strip()
    s = s.replace("़", "")  # nukta
    return re.sub(r"[^\wऀ-ॿ]", "", s)


def _sim(a, b):
    a, b = _simple(a), _simple(b)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    return difflib.SequenceMatcher(None, a, b).ratio()


def _best(token, *names):
    return max((_sim(token, n) for n in names if n), default=0.0)


def match(beneficiaries, fields, transcript_tokens):
    """Return (status, best, candidates). status: matched | ambiguous | none."""
    name, guardian = fields.get("beneficiary_name"), fields.get("guardian_name")
    scored = []
    woman = fields.get("type") in ("pregnant", "lactating")
    for b in beneficiaries:
        if woman and b["type"] == "child":
            continue  # an entry about a pregnant or lactating woman is never about a child
        if name:
            n_score = _best(name, b["name"], b.get("name_local"))
        else:
            n_score = max((_best(t, b["name"], b.get("name_local")) for t in transcript_tokens), default=0)
        g_score = _best(guardian, b.get("guardian"), b.get("guardian_local")) if guardian else 0
        if n_score < 0.75:
            continue
        exact = n_score == 1.0
        score = n_score * 2 + (g_score if g_score >= 0.75 else 0)
        if fields.get("type") and fields["type"] == b["type"]:
            score += 0.3
        if fields.get("sex") and b.get("sex") and fields["sex"] != b["sex"]:
            score -= 1
        scored.append((score, b, exact))
    if not scored:
        return "none", None, []
    # An exact name match always beats a near-miss (Riya vs Priya).
    if any(e for _, _, e in scored):
        scored = [(s, b, e) for s, b, e in scored if e]
    scored = [(s, b) for s, b, _ in scored]
    scored.sort(key=lambda x: -x[0])
    top = scored[0][0]
    tied = [b for s, b in scored if top - s < 0.25]
    if len(tied) > 1:
        return "ambiguous", None, tied
    return "matched", scored[0][1], [scored[0][1]]
