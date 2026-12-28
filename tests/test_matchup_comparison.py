import unittest

from matchup_comparison import comparison_table


class ComparisonTests(unittest.TestCase):
    def setUp(self):
        def row(team, baseline, market):
            return dict(home=team, model_p=baseline, market_p=market, start_utc="2026-12-04")
        self.rows = [row("A", .75, .80), row("B", .15, .85), row("C", .6, None)]

    def ordered(self, field, direction):
        return comparison_table(self.rows, {"sort": field, "order": direction}, "asc")["rows"]

    def test_disagreement_when_favorites_are_opposite(self):
        rows = self.ordered("spread", "desc")
        self.assertEqual([r["row"]["home"] for r in rows], ["B","A","C"])
        self.assertAlmostEqual(rows[0]["spread"], .70)
        self.assertIsNone(rows[-1]["spread"])

    def test_confidence_uses_favorite_on_either_side_and_missing_last(self):
        self.assertEqual(self.ordered("baseline","desc")[0]["row"]["home"],"B")
        for field in ("market","spread"):
            for direction in ("asc","desc"):
                self.assertEqual(self.ordered(field,direction)[-1]["row"]["home"],"C")

    def test_weighted_challenger_and_weekly_matched_results(self):
        from matchup_challenger import heavy_probability
        from matchup_recap import weekly_tiebreaks
        self.assertAlmostEqual(heavy_probability(.6, .5, .4), .565)
        week = weekly_tiebreaks()
        self.assertEqual((week["games"],week["covered"],len(week["splits"])),(48,48,12))
        self.assertEqual([s["hits"] for s in week["scores"]], [4,6,5])
        tampa = next(r for r in week["splits"] if r["id"] == 2026020445)
        self.assertEqual((tampa["current"]["team"],tampa["heavy"]["team"]), ("MTL","TBL"))
