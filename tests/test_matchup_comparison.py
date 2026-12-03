import unittest

from matchup_comparison import comparison_table


class ComparisonTests(unittest.TestCase):
    def setUp(self):
        def row(team, baseline, goalie, market):
            run = {"candidate": {"home_win": goalie}} if goalie is not None else None
            return dict(home=team, model_p=baseline, goalie=run, market_p=market, start_utc="2026-12-04")
        self.rows = [row("A", .75, .78, .80), row("B", .15, .18, .85), row("C", .6, None, None)]

    def ordered(self, field, direction):
        return comparison_table(self.rows, {"sort": field, "order": direction}, "asc")["rows"]

    def test_disagreement_when_favorites_are_opposite(self):
        rows = self.ordered("spread", "desc")
        self.assertEqual([r["row"]["home"] for r in rows], ["B","A","C"])
        self.assertAlmostEqual(rows[0]["spread"], .70)
        self.assertIsNone(rows[-1]["spread"])

    def test_confidence_uses_favorite_on_either_side_and_missing_last(self):
        self.assertEqual(self.ordered("baseline","desc")[0]["row"]["home"],"B")
        for field in ("market","goalie","goalie_change"):
            for direction in ("asc","desc"):
                self.assertEqual(self.ordered(field,direction)[-1]["row"]["home"],"C")

    def test_split_cohort_uses_final_and_common_denominator(self):
        from matchup_comparison import split_pick_history
        row = dict(self.rows[1], away="Away", graded=True, home_final=4, away_final=3,
                   home_reg=3, away_reg=3, superseded=False, season_id="20262027", model="v1")
        report = split_pick_history([row, dict(row, graded=False), dict(row, superseded=True),
                                    dict(row, market_p=None), dict(row, market_p=.5),
                                    dict(row, market_p=.4)])
        season, = report["seasons"]
        self.assertEqual((season["count"],season["graded"]), (2,1))
        self.assertEqual([s["hits"] for s in season["sources"]], [0,0,1])
        self.assertAlmostEqual(season["sources"][2]["squared_error"], .15**2)
        self.assertEqual(report["rows"][0]["winner"], row["home"])
        self.assertIsNone(report["rows"][1]["picks"][0]["correct"])

    def test_fourth_pick_grades_only_saved_executions(self):
        from matchup_comparison import split_pick_history
        row = dict(self.rows[1], away="Away", graded=True, home_final=2, away_final=3,
                   superseded=False, season_id="20262027", model="v1", tiebreak={"p":.48})
        report = split_pick_history([row, dict(row, graded=False), dict(row, tiebreak=None)])
        season, = report["seasons"]
        self.assertEqual((season["graded"], season["tie_n"], season["tie_hits"]), (2,1,1))
        self.assertAlmostEqual(season["tie_error"], .48**2)
        self.assertTrue(report["rows"][0]["tie_correct"])
        self.assertNotIn("tie_correct", report["rows"][1])
        self.assertEqual([s["hits"] for s in season["paired"]], [1,1,0])
        self.assertAlmostEqual(season["paired"][0]["squared_error"], .15**2)

    def test_weighted_challenger_and_weekly_matched_results(self):
        from matchup_challenger import heavy_probability
        from matchup_recap import weekly_tiebreaks
        self.assertAlmostEqual(heavy_probability(.6, .5, .4), .565)
        week = weekly_tiebreaks()
        self.assertEqual((week["games"],week["covered"],len(week["splits"])),(48,48,12))
        self.assertEqual([s["hits"] for s in week["scores"]], [4,6,5])
        tampa = next(r for r in week["splits"] if r["id"] == 2026020445)
        self.assertEqual((tampa["current"]["team"],tampa["heavy"]["team"]), ("MTL","TBL"))
