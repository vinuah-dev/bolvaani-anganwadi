"""Rule-based extraction of Anganwadi entries from speech transcripts.

Works without any API key. Handles romanised Hinglish ("vazan 8.5 kilo"),
Hindi and Marathi in Devanagari ("वजन साढ़े आठ किलो"), and code-mixed speech.
An optional LLM extractor (llm.py) can replace this when a key is configured.
"""
import re

DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")

NUMBER_WORDS = {
    # romanised Hindi
    "ek": 1, "do": 2, "teen": 3, "tin": 3, "char": 4, "chaar": 4, "paanch": 5, "panch": 5,
    "chhe": 6, "che": 6, "chheh": 6, "saat": 7, "sat": 7, "aath": 8, "ath": 8, "nau": 9,
    "das": 10, "gyarah": 11, "barah": 12, "terah": 13, "chaudah": 14, "pandrah": 15,
    "solah": 16, "satrah": 17, "atharah": 18, "unnis": 19, "bees": 20,
    # Hindi Devanagari
    "एक": 1, "दो": 2, "तीन": 3, "चार": 4, "पांच": 5, "पाँच": 5, "छह": 6, "छः": 6, "छे": 6,
    "सात": 7, "आठ": 8, "नौ": 9, "दस": 10, "ग्यारह": 11, "बारह": 12, "तेरह": 13,
    "चौदह": 14, "पंद्रह": 15, "सोलह": 16, "सत्रह": 17, "अठारह": 18, "उन्नीस": 19, "बीस": 20,
    "तीस": 30, "चालीस": 40, "पचास": 50, "साठ": 60, "सत्तर": 70,
    # Marathi Devanagari
    "दोन": 2, "पाच": 5, "सहा": 6, "नऊ": 9, "अकरा": 11, "बारा": 12, "तेरा": 13,
    "चौदा": 14, "पंधरा": 15, "सोळा": 16, "सतरा": 17, "अठरा": 18, "एकोणीस": 19, "वीस": 20,
    "तीस": 30, "चाळीस": 40, "पन्नास": 50,
    # English
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
}
# Words that are a whole fractional number on their own.
FRACTION_ALONE = {"dedh": 1.5, "derh": 1.5, "डेढ़": 1.5, "डेढ": 1.5, "दीड": 1.5,
                  "dhai": 2.5, "adhai": 2.5, "ढाई": 2.5, "अढ़ाई": 2.5, "अडीच": 2.5}
# Words that modify the following number.
FRACTION_PREFIX = {"sadhe": 0.5, "saadhe": 0.5, "saade": 0.5, "साढ़े": 0.5, "साढे": 0.5, "साडे": 0.5,
                   "sava": 0.25, "savva": 0.25, "सवा": 0.25,
                   "paune": -0.25, "पौने": -0.25, "पावणे": -0.25}
POINT_WORDS = {"point", "पॉइंट", "प्वाइंट", "दशमलव", "dashamlav"}

WEIGHT_KEYS = {"vazan", "vajan", "wazan", "wajan", "weight", "वजन", "वज़न", "वज़्न"}
WEIGHT_UNITS = {"kilo", "kg", "kgs", "kilogram", "kilograms", "किलो", "किलोग्राम", "केजी", "किग्रा"}
HEIGHT_KEYS = {"lambai", "height", "lenght", "length", "unchai", "लंबाई", "लम्बाई", "ऊंचाई", "ऊँचाई", "उंची", "उंचाई"}
HEIGHT_UNITS = {"cm", "centimeter", "centimetre", "सेमी", "सेंटीमीटर", "सेंमी"}
YEAR_UNITS = {"saal", "sal", "varsh", "years", "year", "yr", "साल", "वर्ष", "वर्षे", "वर्षांची", "वर्षांचा", "बरस"}
MONTH_UNITS = {"mahine", "mahina", "mahinay", "months", "month", "महीने", "महीना", "महिने", "महिना", "महिन्यांची", "महिन्यांचा"}

DAUGHTER = {"beti", "bitiya", "ladki", "mulgi", "बेटी", "बिटिया", "लड़की", "लडकी", "मुलगी"}
SON = {"beta", "ladka", "mulga", "बेटा", "लड़का", "लडका", "मुलगा"}
OF_WORDS = {"ki", "ka", "ke", "की", "का", "के", "ची", "चा", "chi", "cha", "che", "चे"}

PREGNANT = {"pregnant", "garbhvati", "garbhwati", "गर्भवती", "गरोदर", "garodar"}
LACTATING = {"lactating", "dhatri", "धात्री", "स्तनपान", "दूध पिलाने"}

VACCINES = [
    ("BCG", r"\bbcg\b|बीसीजी"),
    ("OPV", r"\bopv\b|\bpolio\b|पोलियो|ओपीवी"),
    ("Penta", r"\bpenta\w*|पेंटा\S*|पेन्टा\S*"),
    ("Rota", r"\brota\w*|रोटा\S*"),
    ("IPV", r"\bf?ipv\b|आईपीवी"),
    ("MR", r"\bm\.?\s?r\b|\bmeasles\b|\bkhasra\b|खसरा|गोवर|एमआर|एम आर|एम.आर"),
    ("DPT", r"\bdpt\b|डीपीटी|डी पी टी"),
    ("Hep B", r"\bhep\w*\s?b\b|हेपेटाइटिस"),
    ("Vitamin A", r"vitamin\s?a\b|विटामिन ए|व्हिटॅमिन ए"),
    ("JE", r"\bje\b|जापानी"),
]
VACCINE_WORDS = {"teeka", "tika", "tikka", "vaccine", "injection", "टीका", "टिका", "टीके", "लस", "lasi", "लसीकरण"}

RATION_WORDS = {"ration", "rashan", "राशन", "रेशन", "thr", "पोषण", "poshahar", "पोषाहार", "आहार"}
GIVEN_WORDS = {"diya", "di", "mila", "liya", "le", "gaya", "दिया", "दी", "मिला", "लिया", "दिले", "दिला", "मिळाले", "घेतले"}
NEXT_MONTH = re.compile(r"agle\s+mahin|अगले\s+मही|पुढच्या\s+महिन|next\s+month")
TODAY = re.compile(r"\baaj\b|आज|today")

CONFIRM = {"haan", "han", "haa", "ha", "hā", "ji", "sahi", "theek", "thik", "yes", "ok", "okay", "ho", "barobar",
           "हाँ", "हां", "हा", "जी", "सही", "ठीक", "हो", "बरोबर", "होय"}
REJECT = {"nahi", "nahin", "nahiṃ", "na", "no", "galat", "नहीं", "नही", "ना", "गलत", "नाही", "चूक"}
UNDO = re.compile(r"(pichli|pichhli|last|पिछली|मागची|शेवटची)\s*(entry|एंट्री|नोंद)?\s*(hatao|hata|delete|cancel|हटाओ|हटा|काढा|रद्द)")
QUESTION = re.compile(r"kiska|kiski|kiske|kaun|kitne|किसका|किसकी|किसके|कौन|कितने|कोणाचे|कोणाची|कोणाला|कोण|किती|\?")
DUE = re.compile(r"baaki|baki|bacha|due|pending|बाकी|बचा|शिल्लक|राहिले|राहिली|बाकी")
UNDERWEIGHT_Q = re.compile(r"kam\s+vazan|कम\s+वजन|कमी\s+वजन|underweight|flag")
FIRST = re.compile(r"\b(pehla|pahla|pehle|first|ek)\b|पहला|पहले|पहिला|पहिली|एक")
SECOND = re.compile(r"\b(doosra|dusra|dusre|second|do)\b|दूसरा|दूसरे|दुसरा|दुसरी|दो|दोन")


def normalise(text):
    text = (text or "").translate(DEVANAGARI_DIGITS).lower()
    text = re.sub(r"(\d)\s*[.,]\s*(\d)", r"\1.\2", text)          # 8 . 5 -> 8.5
    text = re.sub(r"(\d)\s*(kg|cm|kgs)\b", r"\1 \2", text)          # 8.5kg -> 8.5 kg
    text = re.sub(r"[,!?।॥;:\"“”()]", " ", text)
    text = re.sub(r"(?<!\d)\.(?!\d)", " ", text)
    return text


def tokens(text):
    return [t for t in normalise(text).split() if t]


def _read_number(toks, i):
    """Read a number starting at toks[i]. Returns (value, tokens_consumed) or (None, 0)."""
    if i >= len(toks):
        return None, 0
    t = toks[i]
    if t in FRACTION_ALONE:
        return FRACTION_ALONE[t], 1
    if t in FRACTION_PREFIX:
        v, n = _read_number(toks, i + 1)
        if v is not None:
            return v + FRACTION_PREFIX[t], n + 1
        return None, 0
    base = None
    if re.fullmatch(r"\d+(\.\d+)?", t):
        base = float(t)
    elif t in NUMBER_WORDS:
        base = float(NUMBER_WORDS[t])
    if base is None:
        return None, 0
    # "8 point 5" / "आठ दशमलव पांच"
    if i + 2 < len(toks) and toks[i + 1] in POINT_WORDS:
        frac = toks[i + 2]
        if re.fullmatch(r"\d+", frac):
            return float(f"{int(base)}.{frac}"), 3
        if frac in NUMBER_WORDS and NUMBER_WORDS[frac] < 10:
            return float(f"{int(base)}.{NUMBER_WORDS[frac]}"), 3
    return base, 1


def _number_near(toks, idx, units, window=4):
    """Find a number after keyword idx (preferred) or just before it."""
    for j in range(idx + 1, min(len(toks), idx + 1 + window)):
        v, n = _read_number(toks, j)
        if v is not None:
            return v
    for j in range(max(0, idx - 3), idx):
        v, n = _read_number(toks, j)
        if v is not None and (j + n < len(toks) and toks[j + n] in units or j + n == idx):
            return v
    return None


def _number_before_unit(toks, units):
    for k, t in enumerate(toks):
        if t in units:
            for j in range(max(0, k - 3), k):
                v, n = _read_number(toks, j)
                if v is not None and j + n == k:
                    return v
    return None


def _extract_weight(toks):
    for k, t in enumerate(toks):
        if t in WEIGHT_KEYS:
            v = _number_near(toks, k, WEIGHT_UNITS)
            if v is not None:
                return v
    return _number_before_unit(toks, WEIGHT_UNITS)


def _extract_height(toks):
    for k, t in enumerate(toks):
        if t in HEIGHT_KEYS:
            v = _number_near(toks, k, HEIGHT_UNITS)
            if v is not None:
                return v
    return _number_before_unit(toks, HEIGHT_UNITS)


def _extract_age_months(toks, pregnant=False):
    years = months = None
    for k, t in enumerate(toks):
        if t in YEAR_UNITS and years is None:
            for j in range(max(0, k - 3), k):
                v, n = _read_number(toks, j)
                if v is not None and j + n == k:
                    years = v
        if t in MONTH_UNITS and months is None:
            for j in range(max(0, k - 3), k):
                v, n = _read_number(toks, j)
                if v is not None and j + n == k:
                    months = v
    if pregnant:
        return None
    if years is None and months is None:
        return None
    return round((years or 0) * 12 + (months or 0), 1)


def _pregnancy_months(toks):
    for k, t in enumerate(toks):
        if t in MONTH_UNITS:
            for j in range(max(0, k - 3), k):
                v, n = _read_number(toks, j)
                if v is not None and j + n == k and v <= 10:
                    return v
    return None


def _extract_relation(toks):
    """'Sunita ki beti Pari' -> (guardian, child, sex)."""
    for k in range(1, len(toks) - 1):
        if toks[k] in OF_WORDS and k + 1 < len(toks) and toks[k + 1] in DAUGHTER | SON:
            sex = "F" if toks[k + 1] in DAUGHTER else "M"
            guardian = toks[k - 1]
            child = toks[k + 2] if k + 2 < len(toks) and not _is_stopword(toks[k + 2]) else None
            return guardian, child, sex
    # Marathi glued form: "सुनीताची मुलगी परी"
    for k in range(len(toks) - 1):
        m = re.fullmatch(r"(.+?)(ची|चा|ki|ka)", toks[k])
        if m and toks[k + 1] in DAUGHTER | SON and len(m.group(1)) > 1:
            sex = "F" if toks[k + 1] in DAUGHTER else "M"
            child = toks[k + 2] if k + 2 < len(toks) and not _is_stopword(toks[k + 2]) else None
            return m.group(1), child, sex
    # "Pari, beti of Sunita" style is rare; sex from words alone
    if any(t in DAUGHTER for t in toks):
        return None, None, "F"
    if any(t in SON for t in toks):
        return None, None, "M"
    return None, None, None


# Words that can sit before or around a woman's name but are never the name itself.
_WOMAN_FILLER = {
    "nayi", "nai", "naya", "new", "mahila", "aurat", "maa", "ma", "mother", "woman", "lady", "hai", "he", "hain",
    "ki", "ka", "ke", "ko", "aur", "and", "is", "she", "her", "name", "naam", "didi", "bai", "tai", "smt", "shrimati",
    "नई", "नया", "नवीन", "महिला", "औरत", "माँ", "मां", "माता", "है", "हैं", "की", "का", "के", "को", "और", "नाम",
    "आहे", "ताई", "बाई", "श्रीमती", "दीदी",
}


def _woman_name(toks):
    """First word that looks like a name in 'Kavya 6 mahine ki garbhvati hai' / 'नई महिला सुमन गर्भवती'."""
    for t in toks:
        if (t in PREGNANT or t in LACTATING or t in _WOMAN_FILLER or t in RATION_WORDS or t in GIVEN_WORDS
                or _is_stopword(t) or len(t) < 2 or not re.fullmatch(r"[a-zऀ-ॿ]+", t)):
            continue
        return t
    return None


def _is_stopword(t):
    return (t in YEAR_UNITS or t in MONTH_UNITS or t in WEIGHT_KEYS or t in OF_WORDS
            or _read_number([t], 0)[0] is not None)


def _extract_vaccines(text):
    found = []
    for name, pattern in VACCINES:
        if re.search(pattern, text) and name not in found:
            found.append(name)
    return found


def _extract_ration(toks, text):
    has_ration = any(t in RATION_WORDS for t in toks)
    if not has_ration:
        return None, False
    next_month = bool(NEXT_MONTH.search(text))
    given = any(t in GIVEN_WORDS for t in toks) and not next_month
    return given, next_month


def extract(text):
    """Extract structured fields from one utterance."""
    norm = normalise(text)
    toks = norm.split()
    pregnant = any(t in PREGNANT for t in toks)
    lactating = any(t in LACTATING for t in toks) or "दूध पिलाने" in norm
    guardian, child, sex = _extract_relation(toks)
    if (pregnant or lactating) and not child:
        child, sex = _woman_name(toks), None  # the beneficiary is the woman herself
    ration_given, ration_next = _extract_ration(toks, norm)
    fields = {
        "beneficiary_name": child,
        "guardian_name": guardian,
        "type": "pregnant" if pregnant else ("lactating" if lactating else ("child" if (child or sex) else None)),
        "sex": sex,
        "age_months": _extract_age_months(toks, pregnant),
        "pregnancy_months": _pregnancy_months(toks) if pregnant else None,
        "weight_kg": _extract_weight(toks),
        "height_cm": _extract_height(toks),
        "vaccines_given": _extract_vaccines(norm),
        "ration_given": ration_given,
        "ration_next_month": ration_next,
    }
    return fields


def intent(text, state=None):
    """Classify what the worker wants. state is the client's current step."""
    norm = normalise(text)
    toks = norm.split()
    if UNDO.search(norm):
        return "undo"
    if state == "choosing":
        if SECOND.search(norm):
            return "choose_2"
        if FIRST.search(norm):
            return "choose_1"
    if QUESTION.search(norm) or (DUE.search(norm) and len(toks) <= 8):
        if UNDERWEIGHT_Q.search(norm):
            return "query_flags"
        if DUE.search(norm) or any(t in VACCINE_WORDS | RATION_WORDS for t in toks):
            return "query_due"
    if toks and len(toks) <= 3 and all(t in CONFIRM for t in toks):
        return "confirm"
    if toks and toks[0] in REJECT:
        rest = extract(" ".join(toks[1:]))
        if any(rest[k] not in (None, [], False) for k in ("weight_kg", "height_cm", "age_months", "beneficiary_name", "guardian_name")) or rest["vaccines_given"]:
            return "correction"
        return "reject"
    if toks and len(toks) <= 4 and any(t in CONFIRM for t in toks) and not any(t in REJECT for t in toks):
        return "confirm"
    return "record"


def missing_fields(fields):
    missing = []
    if fields.get("type") in (None, "child"):
        if not fields.get("weight_kg") and not fields.get("vaccines_given") and fields.get("ration_given") is None:
            missing.append("weight_kg")
    return missing
