import unittest

from matchup_recap import season_tiebreaks


class SeasonReplayTests(unittest.TestCase):
    def test_splits_and_flips_exclude_warmup_and_compare_same_finals(self):
        report = season_tiebreaks()
        self.assertGreater(len(report["splits"]), 12)
        ids = [r["id"] for r in report["splits"]]
        self.assertEqual(len(ids),len(set(ids)))
        for game in report["splits"]:
            self.assertGreaterEqual(min(game["prior_gp"].values()),10)
        for game in report["flips"]:
            self.assertNotEqual(game["current"]["team"],game["heavy"]["team"])
            self.assertNotEqual(game["current"]["correct"],game["heavy"]["correct"])
        _, current, heavy = report["scores"]
        self.assertEqual(heavy["hits"] - current["hits"], report["gained"] - report["lost"])
        self.assertEqual(heavy["slate_hits"] - current["slate_hits"], report["gained"] - report["lost"])
        self.assertEqual(len(report["earlier"]["splits"])+12, len(report["splits"]))

    def test_history_filters(self):
        self.assertIsNone(season_tiebreaks(season="20252026"))
        report = season_tiebreaks(team="TBL")
        self.assertTrue(all("TBL" in (r["away"],r["home"]) for r in report["splits"]))
        self.assertIsNone(report["verification"])
