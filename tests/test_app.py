import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app import (Animal, Baseline, Reading, evaluate, herd_summary, monitor,
                 outbreak_check, simulate, sms_text)


def herd(n=12):
    return [Animal(f"NG-C{i+1:03d}", "cattle", f"Animal{i+1}") for i in range(n)]


class TestVitalTag(unittest.TestCase):
    def test_simulation_is_deterministic_and_complete(self):
        a = simulate(herd(3), hours=48, seed=7)
        b = simulate(herd(3), hours=48, seed=7)
        self.assertEqual(len(a), 3 * 48)
        self.assertEqual(a, b)

    def test_healthy_herd_raises_no_critical_alerts(self):
        animals = herd()
        alerts = monitor(animals, simulate(animals, hours=48, seed=7))
        self.assertFalse([a for a in alerts if a.level == "critical"])

    def test_fever_plan_is_detected_as_warning_or_critical(self):
        animals = herd()
        readings = simulate(animals, hours=48, seed=7,
                            fever_plan={"NG-C001": 20, "NG-C010": 30})
        alerts = monitor(animals, readings)
        sick = {a.tag_id for a in alerts if a.level in ("warning", "critical")}
        self.assertIn("NG-C001", sick)
        self.assertIn("NG-C010", sick)
        summary = herd_summary(animals, readings, alerts)
        self.assertEqual(summary["animals_ever_febrile"], ["NG-C001", "NG-C010"])

    def test_evaluate_species_thresholds_differ(self):
        # 40.0C is a fever for cattle (>=39.8) but inside a goat's wider band
        # for warning purposes only via other signals; cattle must score higher.
        reading = Reading("X1", 10, 40.0, 400, 26.0, 70)
        cattle = evaluate(reading, Animal("X1", "cattle"))
        goat = evaluate(Reading("X1", 10, 40.0, 600, 20.0, 90),
                        Animal("X1", "goat"))
        self.assertIsNotNone(cattle)
        self.assertTrue(goat is None or goat.score < cattle.score)

    def test_critical_reading_scores_critical(self):
        alert = evaluate(Reading("NG-C001", 12, 40.9, 60, 5.0, 115),
                         Animal("NG-C001", "cattle", "Bala"))
        self.assertEqual(alert.level, "critical")
        self.assertGreaterEqual(alert.score, 7)

    def test_outbreak_when_many_febrile_in_window(self):
        animals = herd(10)
        plan = {a.tag_id: 5 for a in animals[:3]}  # 30% febrile
        readings = simulate(animals, hours=48, seed=3, fever_plan=plan)
        result = outbreak_check(animals, readings, window_hours=12,
                                threshold_pct=15.0)
        self.assertIsNotNone(result)
        self.assertGreater(result["pct"], 15.0)
        healthy = outbreak_check(animals, simulate(animals, hours=48, seed=3))
        self.assertIsNone(healthy)

    def test_sms_texts_fit_160_chars_both_languages(self):
        animal = Animal("NG-C001", "cattle", "Bala")
        reading = Reading("NG-C001", 30, 40.6, 90, 8.0, 108)
        alert = evaluate(reading, animal)
        for lang in ("en", "pidgin"):
            text = sms_text(alert, animal, reading, lang=lang)
            self.assertLessEqual(len(text), 160)
            self.assertIn("NG-C001", text)
            self.assertIn("40.6", text)

    def test_baseline_zscore_needs_history(self):
        baseline = Baseline()
        self.assertIsNone(baseline.zscore("temp_c", 40.0))
        for h in range(10):
            baseline.add(Reading("X1", h, 38.6, 400, 28.0, 65))
        self.assertIsNotNone(baseline.zscore("temp_c", 40.0))


if __name__ == "__main__":
    unittest.main()
