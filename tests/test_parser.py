import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
import parser  # noqa: E402


class ExtractTests(unittest.TestCase):
    def test_hinglish_example(self):
        f = parser.extract("Sunita ki beti Pari, 2 saal, vazan 8.5 kilo, aaj MR ka teeka laga, agle mahine ration lena hai.")
        self.assertEqual(f["beneficiary_name"], "pari")
        self.assertEqual(f["guardian_name"], "sunita")
        self.assertEqual(f["sex"], "F")
        self.assertEqual(f["age_months"], 24)
        self.assertEqual(f["weight_kg"], 8.5)
        self.assertEqual(f["vaccines_given"], ["MR"])
        self.assertTrue(f["ration_next_month"])
        self.assertFalse(f["ration_given"])

    def test_hindi_devanagari_with_fraction_words(self):
        f = parser.extract("सुनीता की बेटी परी 2 साल वजन साढ़े आठ किलो आज एम आर का टीका लगा अगले महीने राशन लेना है")
        self.assertEqual(f["beneficiary_name"], "परी")
        self.assertEqual(f["guardian_name"], "सुनीता")
        self.assertEqual(f["weight_kg"], 8.5)
        self.assertEqual(f["age_months"], 24)
        self.assertIn("MR", f["vaccines_given"])
        self.assertTrue(f["ration_next_month"])

    def test_marathi_glued_possessive(self):
        f = parser.extract("सुनीताची मुलगी परी दोन वर्षे वजन 8.5 किलो आज एमआर लस दिली")
        self.assertEqual(f["guardian_name"], "सुनीता")
        self.assertEqual(f["beneficiary_name"], "परी")
        self.assertEqual(f["sex"], "F")
        self.assertEqual(f["age_months"], 24)
        self.assertEqual(f["weight_kg"], 8.5)
        self.assertIn("MR", f["vaccines_given"])

    def test_point_words_height_and_son(self):
        f = parser.extract("Rekha ka beta Aman 14 mahine weight 9 point 2 kg lambai 76 cm penta")
        self.assertEqual(f["beneficiary_name"], "aman")
        self.assertEqual(f["sex"], "M")
        self.assertEqual(f["age_months"], 14)
        self.assertEqual(f["weight_kg"], 9.2)
        self.assertEqual(f["height_cm"], 76)
        self.assertEqual(f["vaccines_given"], ["Penta"])

    def test_devanagari_digits(self):
        f = parser.extract("वजन ८.५ किलो")
        self.assertEqual(f["weight_kg"], 8.5)

    def test_pregnant(self):
        f = parser.extract("Meena 6 mahine pregnant vazan 52 kilo ration diya")
        self.assertEqual(f["type"], "pregnant")
        self.assertEqual(f["pregnancy_months"], 6)
        self.assertIsNone(f["age_months"])
        self.assertEqual(f["weight_kg"], 52)
        self.assertTrue(f["ration_given"])

    def test_number_before_keyword(self):
        self.assertEqual(parser.extract("Pari 8.5 kilo vazan")["weight_kg"], 8.5)
        self.assertEqual(parser.extract("dhai saal ka beta")["age_months"], 30)


class IntentTests(unittest.TestCase):
    def test_intents(self):
        self.assertEqual(parser.intent("haan"), "confirm")
        self.assertEqual(parser.intent("हाँ सही है"), "confirm")
        self.assertEqual(parser.intent("होय बरोबर"), "confirm")
        self.assertEqual(parser.intent("nahi, vazan 8.8 kilo"), "correction")
        self.assertEqual(parser.intent("नहीं"), "reject")
        self.assertEqual(parser.intent("Is hafte kiska teeka baaki hai?"), "query_due")
        self.assertEqual(parser.intent("इस हफ्ते किसका टीका बाकी है"), "query_due")
        self.assertEqual(parser.intent("kitne bachon ka kam vazan hai"), "query_flags")
        self.assertEqual(parser.intent("pichli entry hatao"), "undo")
        self.assertEqual(parser.intent("पिछली एंट्री हटाओ"), "undo")
        self.assertEqual(parser.intent("doosra", "choosing"), "choose_2")
        self.assertEqual(parser.intent("पहला वाला", "choosing"), "choose_1")
        self.assertEqual(parser.intent("Sunita ki beti Pari vazan 8.5 kilo"), "record")


if __name__ == "__main__":
    unittest.main()
