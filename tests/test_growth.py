import os
import sys
import unittest
from datetime import date

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
import growth  # noqa: E402
import schedule  # noqa: E402


class GrowthTests(unittest.TestCase):
    def test_median_is_zero(self):
        # WHO girls 24 months median weight M = 11.4775 (approx 11.5 kg)
        self.assertAlmostEqual(growth.weight_for_age_z("F", 24, 11.4775), 0, places=1)

    def test_published_cutoffs_girls_24m(self):
        # WHO table: girls 24 months, -3 SD = 8.1 kg, -2 SD = 9.0 kg
        sd3, sd2 = growth.cutoffs("F", 24)
        self.assertAlmostEqual(sd3, 8.1, places=1)
        self.assertAlmostEqual(sd2, 9.0, places=1)

    def test_published_cutoffs_boys_24m(self):
        # WHO table: boys 24 months, -3 SD = 8.6 kg, -2 SD = 9.7 kg
        sd3, sd2 = growth.cutoffs("M", 24)
        self.assertAlmostEqual(sd3, 8.6, places=1)
        self.assertAlmostEqual(sd2, 9.7, places=1)

    def test_classification(self):
        self.assertEqual(growth.classify(growth.weight_for_age_z("F", 24, 8.5)), "moderate")
        self.assertEqual(growth.classify(growth.weight_for_age_z("F", 24, 7.8)), "severe")
        self.assertEqual(growth.classify(growth.weight_for_age_z("F", 24, 11.0)), "normal")
        # 9.2 kg is above the -2 SD line for a 2-year-old girl: not flagged
        self.assertEqual(growth.classify(growth.weight_for_age_z("F", 24, 9.2)), "normal")

    def test_out_of_scope(self):
        self.assertIsNone(growth.weight_for_age_z("F", 72, 15))
        self.assertIsNone(growth.weight_for_age_z(None, 24, 9))

    def test_age_in_months(self):
        self.assertAlmostEqual(growth.age_in_months("2024-11-29", date(2026, 11, 29)), 24.0, places=0)


class ScheduleTests(unittest.TestCase):
    def test_resolve_next_dose(self):
        self.assertEqual(schedule.resolve_doses(["MR"], {"MR-1"}), ["MR-2"])
        self.assertEqual(schedule.resolve_doses(["Penta"], set()), ["Penta-1"])

    def test_due_list(self):
        due = schedule.due_doses("2025-11-01", {"BCG", "OPV-0", "Hep B birth"}, on=date(2025, 12, 14))
        names = [d[0] for d in due]
        self.assertIn("Penta-1", names)
        self.assertNotIn("MR-1", names)


if __name__ == "__main__":
    unittest.main()
