"""End-to-end API tests: start the real server on a free port with a temporary database."""
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer

TMP = tempfile.mkdtemp()
os.environ["BOLVAANI_DB"] = os.path.join(TMP, "test.db")
os.environ["BOLVAANI_QUIET"] = "1"
os.environ.pop("ANTHROPIC_API_KEY", None)
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
import db  # noqa: E402
import server  # noqa: E402


def setUpModule():
    global HTTPD, BASE
    db.DB_PATH = os.environ["BOLVAANI_DB"]
    server.CONN = db.connect()
    db.init(server.CONN, reset=True)
    HTTPD = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    BASE = f"http://127.0.0.1:{HTTPD.server_address[1]}"
    threading.Thread(target=HTTPD.serve_forever, daemon=True).start()


def tearDownModule():
    HTTPD.shutdown()


def call(path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req) as r:
        return json.loads(r.read().decode())


def say(text, state="idle", pending=None, lang="hi"):
    return call("/api/interpret", {"text": text, "lang": lang, "state": state, "pending": pending or {}})


class FlowTests(unittest.TestCase):
    def test_main_screen_and_config(self):
        with urllib.request.urlopen(BASE + "/") as r:
            self.assertIn(b"BolVaani", r.read())
        cfg = call("/api/config")
        self.assertFalse(cfg["llm"])
        self.assertEqual(len(call("/api/beneficiaries")), 20)

    def test_record_confirm_save_flag(self):
        r = say("Sunita ki beti Pari, 2 saal, vazan 8.5 kilo, aaj MR ka teeka laga, agle mahine ration lena hai.")
        self.assertEqual(r["state"], "confirming")
        self.assertEqual(r["beneficiary"]["name"], "Pari")
        self.assertIn("8.5", r["reply"])
        self.assertIn("सही है?", r["reply"])
        self.assertEqual(r["preview"]["flag"], "moderate")
        # correction: only the weight changes
        r2 = say("nahi, vazan 8.8 kilo", "confirming", r["pending"])
        self.assertEqual(r2["state"], "confirming")
        self.assertEqual(r2["pending"]["fields"]["weight_kg"], 8.8)
        self.assertEqual(r2["pending"]["fields"]["vaccines_given"], ["MR"])
        r3 = say("haan", "confirming", r2["pending"])
        self.assertEqual(r3["state"], "save")
        saved = call("/api/entries", {"beneficiary_id": r3["pending"]["beneficiary_id"], "fields": r3["pending"]["fields"],
                                      "transcript": r3["pending"]["transcript"], "lang": "hi", "client_id": "t-1"})
        self.assertEqual(saved["entry"]["growth_flag"], "moderate")
        self.assertIn("MR-2", saved["entry"]["vaccines"])
        self.assertIn("फ़्लैग", saved["reply"])
        # retrying the same client_id (offline sync) does not duplicate
        again = call("/api/entries", {"beneficiary_id": saved["beneficiary"]["id"], "fields": r3["pending"]["fields"],
                                      "client_id": "t-1"})
        self.assertTrue(again["duplicate"])
        # undo within 5 minutes
        u = call("/api/undo", {"lang": "en"})
        self.assertIsNotNone(u["undone"])

    def test_ambiguous_name_choose_second(self):
        r = say("Riya vazan 11 kilo")
        self.assertEqual(r["state"], "choosing")
        self.assertEqual(len(r["pending"]["candidates"]), 2)
        r2 = say("doosra", "choosing", r["pending"])
        self.assertEqual(r2["state"], "confirming")
        self.assertEqual(r2["beneficiary"]["id"], r["pending"]["candidates"][1])

    def test_guardian_disambiguates(self):
        r = say("Kavita ki beti Riya vazan 12 kilo")
        self.assertEqual(r["state"], "confirming")
        self.assertEqual(r["beneficiary"]["guardian"], "Kavita")

    def test_devanagari_hindi(self):
        r = say("सुनीता की बेटी परी वजन साढ़े आठ किलो")
        self.assertEqual(r["state"], "confirming")
        self.assertEqual(r["beneficiary"]["name"], "Pari")

    def test_unrealistic_weight_asks_again(self):
        r = say("Sunita ki beti Pari vazan 25 kilo")
        self.assertEqual(r["state"], "asking")
        self.assertIn("25", r["reply"])
        r2 = say("8.6", "asking", r["pending"])
        self.assertEqual(r2["state"], "confirming")
        self.assertEqual(r2["pending"]["fields"]["weight_kg"], 8.6)

    def test_missing_weight_asked(self):
        r = say("Rekha ka beta Aman")
        self.assertEqual(r["state"], "asking")
        self.assertIn("वज़न", r["reply"])

    def test_new_child(self):
        r = say("Seema ki beti Tara 8 mahine vazan 7.5 kilo", lang="en")
        self.assertEqual(r["state"], "new")
        r2 = say("haan", "new", r["pending"], lang="en")
        self.assertTrue(r2.get("created"))
        self.assertEqual(r2["state"], "confirming")

    def test_new_child_devanagari_name_kept(self):
        r = say("सीमा की बेटी तारा 8 महीने वजन 7.5 किलो")
        self.assertEqual(r["state"], "new")
        r2 = say("हाँ", "new", r["pending"])
        self.assertEqual(r2["beneficiary"]["name_local"], "तारा")
        self.assertEqual(r2["beneficiary"]["guardian_local"], "सीमा")

    def test_follow_up_and_manual_edit_preview(self):
        r = say("Sunita ki beti Pari, vazan 8.5 kilo, aaj MR ka teeka laga, agle mahine ration lena hai")
        fu = r["follow_up"]
        self.assertNotIn("MR-2", fu["pending_doses"])           # given today
        self.assertIn("DPT booster-1", fu["pending_doses"])     # still missed
        self.assertEqual(fu["next_dose"], "DPT booster-2")
        self.assertIsNotNone(fu["ration_next"])
        bid = r["pending"]["beneficiary_id"]
        fields = dict(r["pending"]["fields"], weight_kg=10.5, height_cm=84)
        p = call("/api/preview", {"beneficiary_id": bid, "fields": fields, "lang": "hi"})
        self.assertEqual(p["preview"]["flag"], "normal")
        self.assertEqual(p["problems"], [])
        self.assertEqual(call("/api/preview", {"beneficiary_id": bid, "fields": dict(fields, weight_kg=85)})["problems"],
                         ["weight_kg"])
        self.assertIn("follow_up", call(f"/api/beneficiaries/{bid}"))

    def test_new_pregnant_woman_by_voice(self):
        for text, name, months in (("Kavya 6 mahine ki garbhvati hai, vazan 52 kilo", "Kavya", 6),
                                   ("नई महिला सुमन, गर्भवती, 4 महीने, वजन 49 किलो", "सुमन", 4)):
            r = say(text)
            self.assertEqual(r["state"], "new", text)
            self.assertIn("गर्भवती महिला", r["reply"])
            r2 = say("haan", "new", r["pending"])
            self.assertEqual(r2["state"], "confirming")
            self.assertEqual(r2["beneficiary"]["type"], "pregnant")
            self.assertIn(name, (r2["beneficiary"]["name"], r2["beneficiary"]["name_local"]))
            self.assertEqual(r2["beneficiary"]["pregnancy_months"], months)

    def test_new_person_while_asking_starts_fresh(self):
        g = say("Shobha ki beti Gauri")
        self.assertEqual(g["state"], "asking")
        r = say("Kavya 6 mahine pregnant hai aur uska vajan 52 kilo hai", g["state"], g["pending"], lang="en")
        self.assertEqual(r["state"], "new")
        self.assertIn("pregnant woman", r["reply"])

    def test_woman_entry_never_matches_a_child(self):
        r = say("Meena dhatri maa hai, vazan 48 kilo")  # there is also a child called Meena
        self.assertEqual(r["state"], "confirming")
        self.assertNotEqual(r["beneficiary"]["type"], "child")

    def test_queries(self):
        self.assertEqual(say("Is hafte kiska teeka baaki hai?")["intent"], "query_due")
        self.assertIn("टीका", say("इस हफ्ते किसका टीका बाकी है")["reply"])
        self.assertEqual(say("kitne bachon ka kam vazan hai")["intent"], "query_flags")

    def test_registers_and_dashboard(self):
        for kind in ("growth", "immunisation", "ration", "visits", "women"):
            self.assertIsInstance(call(f"/api/registers/{kind}"), list)
        d = call("/api/dashboard")
        self.assertEqual(d["beneficiaries"] >= 20, True)
        self.assertTrue(any(f["name"] == "Pari" for f in d["flagged"]))

    def test_marathi_reply(self):
        r = say("सुनीताची मुलगी परी वजन 8.5 किलो", lang="mr")
        self.assertIn("बरोबर आहे का?", r["reply"])


if __name__ == "__main__":
    unittest.main()
