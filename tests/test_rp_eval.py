"""The measured improvement, enforced. Thresholds are the measured behaviour minus a margin (see tools/rp_eval.py for what is and is not measured):
a failure here means the grounding layer got worse, or the corpus was changed. Raise a threshold when the layer improves; never lower one to pass."""
import unittest

from tools import rp_eval


class Measured(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rep = rp_eval.report()

    def test_interpretation_reads_the_corpus(self):
        for k, d in self.rep["interpretation"].items():
            self.assertGreaterEqual(d["rate"], .95, (k, self.rep["interpretation_failures"]))
        self.assertEqual(self.rep["interpretation"]["no_invention"]["rate"], 1.0)

    def test_old_checks_vs_old_plus_new_on_the_same_replies(self):
        v = self.rep["validation"]
        self.assertGreaterEqual(v["recall_new"] - v["recall_old"], .55)
        self.assertLessEqual(v["false_alarm_new"] - v["false_alarm_old"], .05)

    def test_a_faulty_reply_mostly_no_longer_reaches_the_user(self):
        p = self.rep["pipeline"]
        self.assertGreaterEqual(p["off"]["bad_rate"], .80)           # nothing caught it before
        self.assertLessEqual(p["on"]["bad_rate"], .35)
        self.assertLess(p["on"]["bad_rate"], p["off"]["bad_rate"] / 2)

    def test_the_price_is_small(self):
        p = self.rep["pipeline"]
        self.assertLessEqual(p["on"]["avg_calls"], 2.0)              # faulty replies cost about one extra generation
        self.assertLessEqual(p["good"]["retry_rate"], .08)           # good replies are rarely re-rolled
        self.assertEqual(p["good"]["change_rate"], 0.0)              # and never rewritten

    def test_the_known_gaps_are_the_ones_we_say_they_are(self):
        missed = {d for _, d, *_ in self.rep["misses"]}
        self.assertLessEqual(missed, {"ignored_user", "restates_user", "ooc_leak"})


if __name__ == "__main__":
    unittest.main()
