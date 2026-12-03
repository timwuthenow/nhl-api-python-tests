import unittest
from matchup_rank_market import decide
from matchup_recap import season_tiebreaks

class RankMarketTests(unittest.TestCase):
    def test_thresholds(self):
        self.assertTrue(decide(12,7,54.99)["flip"])
        self.assertFalse(decide(12,7,55)["flip"])
        self.assertFalse(decide(12,8,54)["flip"])
        self.assertFalse(decide(7,12,54)["flip"])

    def test_matched_chronological_counts(self):
        report = season_tiebreaks()["rank_rule"]
        early, later, total = report["periods"]
        self.assertEqual((early["n"],later["n"],total["n"]), (140,138,278))
        self.assertEqual(total["rule"],early["rule"]+later["rule"])
        self.assertEqual(later["rule"]-later["market"],2*later["gains"]-later["flips"])
        self.assertTrue(all(g["date"]<g["day"] for g in report["games"]))
