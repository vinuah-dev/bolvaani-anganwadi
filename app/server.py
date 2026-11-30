"""BolVaani Anganwadi server: standard-library HTTP server, JSON API and static PWA."""
import json
import mimetypes
from datetime import date, timedelta
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

sys.path.insert(0, os.path.dirname(__file__))

import db  # noqa: E402
import growth  # noqa: E402
import llm  # noqa: E402
import parser  # noqa: E402
import replies  # noqa: E402
import schedule  # noqa: E402

STATIC = os.path.join(os.path.dirname(__file__), "static")
CONN = None
REQUEST_LOCK = threading.RLock()

EMPTY_FIELDS = {"beneficiary_name": None, "guardian_name": None, "type": None, "sex": None, "age_months": None,
                "pregnancy_months": None, "weight_kg": None, "height_cm": None, "vaccines_given": [],
                "ration_given": None, "ration_next_month": False}


def _lang(v):
    return v if v in replies.LANGS else "hi"


def _extract(text):
    """LLM extraction when a key is set, otherwise (or on failure) rule-based."""
    try:
        fields = llm.extract(text)
    except Exception:  # never let the optional AI path break the core voice flow
        fields = None
    source = "llm"
    if fields is None:
        fields, source = parser.extract(text), "rules"
    merged = dict(EMPTY_FIELDS)
    merged.update({k: v for k, v in fields.items() if k in EMPTY_FIELDS})
    merged["vaccines_given"] = merged.get("vaccines_given") or []
    return merged, source


def _devanagari(s):
    return any("ऀ" <= ch <= "ॿ" for ch in s or "")


def _merge(base, new):
    out = dict(base or EMPTY_FIELDS)
    for k, v in new.items():
        if k in ("beneficiary_name", "guardian_name", "type", "sex"):
            continue  # identity is fixed once matched
        if v not in (None, [], False):
            out[k] = v
    return out


def _preview(b, fields):
    if b.get("type") != "child" or fields.get("weight_kg") is None:
        return None
    age = b.get("age_months") or fields.get("age_months")
    z = growth.weight_for_age_z(b.get("sex") or fields.get("sex"), age, fields["weight_kg"])
    if z is None:
        return None
    sd3, sd2 = growth.cutoffs(b.get("sex") or fields.get("sex"), age)
    return {"z_score": z, "flag": growth.classify(z), "minus2sd_kg": sd2, "minus3sd_kg": sd3,
            "age_approx": bool(b.get("dob_approx")) or not b.get("dob")}


def _follow_up(b, fields=None):
    """What is due next for this beneficiary, counting the doses in the entry being confirmed."""
    fields = fields or {}
    today = date.today()
    out = {"next_visit": (today + timedelta(days=30)).isoformat(), "pending_doses": [], "next_dose": None,
           "next_dose_date": None, "ration_next": None}
    if fields.get("ration_given") or fields.get("ration_next_month"):
        out["ration_next"] = (today.replace(day=1) + timedelta(days=32)).replace(day=1).isoformat()
    if b.get("type") == "child" and b.get("dob"):
        given = set(b.get("vaccines_given") or [])
        given |= set(schedule.resolve_doses(fields.get("vaccines_given") or [], given))
        pending, upcoming = schedule.follow_up(b["dob"], given, today)
        out["pending_doses"] = pending
        if upcoming:
            out["next_dose"], out["next_dose_date"] = upcoming
    return out


def _continue(b, fields, lang, transcript, source):
    """Validate a matched entry, ask for what is missing, else read it back."""
    pending = {"beneficiary_id": b["id"], "fields": fields, "transcript": transcript, "source": source}
    if b["type"] == "child":
        w = fields.get("weight_kg")
        if w is not None:
            z = growth.weight_for_age_z(b.get("sex"), b.get("age_months") or fields.get("age_months"), w)
            if w < 0.5 or w > 40 or (z is not None and abs(z) > 5):
                pending["fields"] = dict(fields, weight_kg=None)
                return {"state": "asking", "reply": replies.ask_repeat_value(w, "weight_kg", lang), "pending": pending,
                        "beneficiary": b}
        h = fields.get("height_cm")
        if h is not None and not 40 <= h <= 130:
            pending["fields"] = dict(fields, height_cm=None)
            return {"state": "asking", "reply": replies.ask_repeat_value(h, "height_cm", lang), "pending": pending,
                    "beneficiary": b}
        missing = parser.missing_fields(fields)
        if missing:
            return {"state": "asking", "reply": replies.ask_missing(b, missing[0], lang), "pending": pending,
                    "beneficiary": b}
    elif fields.get("weight_kg") is not None and not 30 <= fields["weight_kg"] <= 120:
        w = fields["weight_kg"]
        pending["fields"] = dict(fields, weight_kg=None)
        return {"state": "asking", "reply": replies.ask_repeat_value(w, "weight_kg", lang), "pending": pending,
                "beneficiary": b}
    return {"state": "confirming", "reply": replies.readback(b, fields, lang), "pending": pending,
            "beneficiary": b, "preview": _preview(b, fields), "follow_up": _follow_up(b, fields)}


def preview(body):
    """Re-check fields the worker edited by hand on the confirmation card (nothing is saved)."""
    b = db.get_beneficiary(CONN, int(body.get("beneficiary_id") or 0))
    if not b:
        raise ValueError("unknown beneficiary")
    fields = dict(EMPTY_FIELDS)
    fields.update({k: v for k, v in (body.get("fields") or {}).items() if k in EMPTY_FIELDS})
    problems = []
    w, h = fields.get("weight_kg"), fields.get("height_cm")
    if w is not None:
        lo, hi = (0.5, 40) if b["type"] == "child" else (30, 120)
        if not lo <= w <= hi:
            problems.append("weight_kg")
    if h is not None and b["type"] == "child" and not 40 <= h <= 130:
        problems.append("height_cm")
    return {"fields": fields, "preview": _preview(b, fields), "follow_up": _follow_up(b, fields),
            "problems": problems, "readback": replies.readback(b, fields, _lang(body.get("lang")))}


def interpret(body):
    text = (body.get("text") or "").strip()
    lang = _lang(body.get("lang"))
    state = body.get("state") or "idle"
    pending = body.get("pending") or {}
    if not text:
        return {"intent": "empty", "state": state, "reply": replies.not_understood(lang), "pending": pending}
    it = parser.intent(text, state)
    out = {"intent": it}

    if it == "undo":
        out.update(state="idle", reply=replies.undone(db.undo_last(CONN), lang), pending={})
        return out
    if it == "query_due":
        due = db.due_this_week(CONN)
        out.update(state="idle", reply=replies.due_answer(due, lang), pending={}, data=due)
        return out
    if it == "query_flags":
        fl = db.flagged(CONN)
        out.update(state="idle", reply=replies.flags_answer(fl, lang), pending={}, data=fl)
        return out

    transcript = ((pending.get("transcript") or "") + " | " + text).strip(" |")

    if state == "confirming" and pending.get("beneficiary_id"):
        b = db.get_beneficiary(CONN, pending["beneficiary_id"])
        if it == "confirm":
            out.update(state="save", reply="", pending=pending, beneficiary=b)
            return out
        if it == "reject":
            out.update(state="confirming", reply=replies.cancelled(lang), pending=pending, beneficiary=b,
                       preview=_preview(b, pending["fields"]), follow_up=_follow_up(b, pending["fields"]))
            return out
        words = text.split(None, 1)
        new_fields, source = _extract(words[1] if it == "correction" and len(words) > 1 else text)
        if it == "record" and new_fields.get("beneficiary_name"):
            state = "idle"  # a fresh entry about someone else
        else:
            out.update(_continue(b, _merge(pending["fields"], new_fields), lang, transcript, pending.get("source")))
            return out

    if state == "choosing" and pending.get("candidates"):
        idx = {"choose_1": 0, "choose_2": 1}.get(it)
        if idx is not None and idx < len(pending["candidates"]):
            b = db.get_beneficiary(CONN, pending["candidates"][idx])
            out.update(_continue(b, pending["fields"], lang, transcript, pending.get("source")))
            return out
        out.update(state="choosing", reply=replies.ask_choose(
            [db.get_beneficiary(CONN, i) for i in pending["candidates"]], lang), pending=pending)
        return out

    if state == "new" and pending.get("proposed"):
        if it == "confirm":
            f = pending["proposed"]
            name = f.get("beneficiary_name") or "?"
            local = name if _devanagari(name) else None
            g = f.get("guardian_name")
            g_local = g if g and _devanagari(g) else None
            b = db.add_beneficiary(CONN, name.title() if not local else name, g.title() if g and not g_local else g,
                                   f.get("sex"), f.get("age_months"), f.get("type") or "child",
                                   name_local=local, guardian_local=g_local,
                                   pregnancy_months=f.get("pregnancy_months"))
            out.update(_continue(b, f, lang, pending.get("transcript") or text, pending.get("source")))
            out["created"] = True
            return out
        out.update(state="idle", reply=replies.cancelled(lang).split("?")[0] + ".", pending={})
        return out

    if state == "asking" and pending.get("beneficiary_id"):
        b = db.get_beneficiary(CONN, pending["beneficiary_id"])
        new_fields, _ = _extract(text)
        named = (new_fields.get("beneficiary_name") or "").lower()
        about_someone_else = (named and named not in ((b.get("name") or "").lower(), b.get("name_local") or "")) or \
            (new_fields.get("type") in ("pregnant", "lactating") and b["type"] == "child")
        if about_someone_else:
            state = "idle"  # a fresh entry about someone else: don't stay stuck on the earlier question
    if state == "asking" and pending.get("beneficiary_id"):
        if not new_fields.get("weight_kg"):
            # a bare number answers "what is the weight?"
            v, _n = parser._read_number(parser.tokens(text), 0)
            if v is not None:
                new_fields["weight_kg"] = v
        out.update(_continue(b, _merge(pending["fields"], new_fields), lang, transcript, pending.get("source")))
        return out

    # Fresh utterance
    fields, source = _extract(text)
    status, best, cands = replies.match(db.all_beneficiaries(CONN), fields, parser.tokens(text))
    if status == "matched":
        out.update(_continue(best, fields, lang, text, source))
        return out
    if status == "ambiguous":
        out.update(state="choosing", reply=replies.ask_choose(cands, lang),
                   pending={"candidates": [c["id"] for c in cands[:3]], "fields": fields, "transcript": text,
                            "source": source}, candidates=cands[:3])
        return out
    if fields.get("beneficiary_name"):
        out.update(state="new", reply=replies.ask_new(fields["beneficiary_name"], lang, fields.get("type")),
                   pending={"proposed": fields, "transcript": text, "source": source})
        return out
    out.update(state="idle", reply=replies.not_understood(lang), pending={})
    return out


def save_entry(body):
    lang = _lang(body.get("lang"))
    bid = body.get("beneficiary_id")
    fields = dict(EMPTY_FIELDS)
    fields.update(body.get("fields") or {})
    entry, duplicate = db.save_entry(CONN, bid, fields, body.get("transcript") or "", lang,
                                     body.get("source") or "rules", body.get("client_id"), body.get("recorded_at"))
    b = db.get_beneficiary(CONN, bid)
    return {"entry": entry, "duplicate": duplicate, "beneficiary": b,
            "reply": replies.saved(b, entry, lang, online=True)}


class Handler(BaseHTTPRequestHandler):
    server_version = "BolVaani/1.0"

    def log_message(self, fmt, *args):
        if os.environ.get("BOLVAANI_QUIET") != "1":
            sys.stderr.write("%s %s\n" % (self.address_string(), fmt % args))

    def _json(self, obj, status=200):
        data = json.dumps(obj, ensure_ascii=False, default=str).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > 1_000_000:
            raise ValueError("body too large")
        raw = self.rfile.read(n) if n else b"{}"
        return json.loads(raw.decode("utf-8") or "{}")

    def do_GET(self):
        path = urlparse(self.path).path
        if path.startswith("/api/"):
            with REQUEST_LOCK:
                return self._api_get(path)
        return self._static(path)

    def do_POST(self):
        path = urlparse(self.path).path
        try:
            body = self._body()
        except (ValueError, json.JSONDecodeError):
            return self._json({"error": "invalid JSON"}, 400)
        with REQUEST_LOCK:
            try:
                if path == "/api/interpret":
                    return self._json(interpret(body))
                if path == "/api/entries":
                    if not body.get("beneficiary_id"):
                        return self._json({"error": "beneficiary_id required"}, 400)
                    return self._json(save_entry(body))
                if path == "/api/preview":
                    return self._json(preview(body))
                if path == "/api/undo":
                    e = db.undo_last(CONN)
                    return self._json({"undone": e, "reply": replies.undone(e, _lang(body.get("lang")))})
                if path == "/api/reset":
                    db.init(CONN, reset=True)
                    return self._json({"ok": True})
            except ValueError as exc:
                return self._json({"error": str(exc)}, 400)
        return self._json({"error": "not found"}, 404)

    def _api_get(self, path):
        parts = path.strip("/").split("/")
        if path == "/api/health":
            return self._json({"ok": True})
        if path == "/api/config":
            return self._json({"llm": llm.enabled(), "model": llm.MODEL if llm.enabled() else None,
                               "languages": ["hi", "mr", "en"], "centres": db.CENTRES})
        if path == "/api/beneficiaries":
            return self._json(db.all_beneficiaries(CONN))
        if len(parts) == 3 and parts[1] == "beneficiaries" and parts[2].isdigit():
            b = db.get_beneficiary(CONN, int(parts[2]))
            if not b:
                return self._json({"error": "not found"}, 404)
            b["history"] = db.history(CONN, b["id"])
            b["follow_up"] = _follow_up(b)
            return self._json(b)
        if path == "/api/due":
            return self._json(db.due_this_week(CONN))
        if path == "/api/flagged":
            return self._json(db.flagged(CONN))
        if len(parts) == 3 and parts[1] == "registers":
            try:
                return self._json(db.registers(CONN, parts[2]))
            except ValueError:
                return self._json({"error": "unknown register"}, 404)
        if path == "/api/dashboard":
            return self._json(db.dashboard(CONN))
        return self._json({"error": "not found"}, 404)

    def _static(self, path):
        if path in ("/", ""):
            path = "/index.html"
        full = os.path.normpath(os.path.join(STATIC, path.lstrip("/")))
        if not full.startswith(os.path.normpath(STATIC)) or not os.path.isfile(full):
            full = os.path.join(STATIC, "index.html")  # single-page app
        ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
        if full.endswith(".webmanifest"):
            ctype = "application/manifest+json"
        with open(full, "rb") as fh:
            data = fh.read()
        self.send_response(200)
        self.send_header("Content-Type", ctype + ("; charset=utf-8" if ctype.startswith(("text/", "application/javascript")) else ""))
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(data)


def main():
    global CONN
    mimetypes.add_type("application/javascript", ".js")
    CONN = db.connect()
    db.init(CONN)
    port = int(os.environ.get("PORT", "8000"))
    host = os.environ.get("HOST", "0.0.0.0")
    print(f"BolVaani Anganwadi on http://localhost:{port}  (AI extraction: {'on' if llm.enabled() else 'off, rule-based parser'})",
          flush=True)
    ThreadingHTTPServer((host, port), Handler).serve_forever()


if os.environ.get("VERCEL") or os.environ.get("AWS_LAMBDA_FUNCTION_NAME"):
    # Serverless (Vercel): only /tmp is writable; the synthetic demo data is seeded on each cold start.
    from wsgi import make_app  # noqa: E402
    mimetypes.add_type("application/javascript", ".js")
    db.DB_PATH = os.environ.get("BOLVAANI_DB", "/tmp/bolvaani.db")
    os.environ.setdefault("BOLVAANI_QUIET", "1")
    CONN = db.connect()
    db.init(CONN)
    app = make_app(Handler)

if __name__ == "__main__":
    main()
