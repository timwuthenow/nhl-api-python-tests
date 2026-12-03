import unittest

from matchup_conditional import evaluate, note_request
from matchup_recap import season_tiebreaks


class ConditionalTests(unittest.TestCase):
    def test_both_market_boundaries_and_veto(self):
        state = dict(model=.54,goalie=.52,market=.46,contrary_note=0)
        self.assertEqual(evaluate(state)["p"],.54)
        for updates in [dict(market=.55),dict(market=.45),dict(goalie=.49),dict(contrary_note=1)]:
            self.assertFalse(evaluate(dict(state,**updates))["use_model"])
        a,b = (note_request(state,note) for note in ("example one","example two"))
        self.assertEqual(a["decision"],b["decision"])
        self.assertEqual(a["questions"],b["questions"])

    def test_separate_cohorts_no_hypothetical_grades(self):
        report = season_tiebreaks()
        build,test = report["conditional"]["periods"]
        self.assertEqual((build["count"],test["count"]),(44,30))
        self.assertEqual(test["scores"]["Conditional v1"]["hits"],15)
        self.assertEqual(test["scores"]["Moneyline"]["hits"],19)
        self.assertEqual(report["scoreboard"][0]["hits"],168)

    def test_ranks_as_of_game_date(self):
        ranks = season_tiebreaks()["weekly_ranks"]
        self.assertTrue(all(g["date"] < g["day"] for g in ranks["rows"]))
        tampa = next(g for g in ranks["rows"] if g["day"]=="2026-12-02" and g["away"]=="TBL")
        self.assertEqual((tampa["date"],tampa["ar"],tampa["hr"]),("2026-11-29",17,24))
