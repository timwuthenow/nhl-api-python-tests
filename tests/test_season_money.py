import unittest
from matchup_season_money import report


class MoneylineReportTest(unittest.TestCase):
    def test_matched_stakes_and_scope(self):
        base = dict(day="2026-12-06", away="SJS",home="PIT",pick="SJS",
                    odds=[150,-170],locked=None,final=[3,1])
        games = [base,dict(base,locked="stamp",final=[1,2]),dict(base,final=None),
                 dict(base,odds=None)]
        data = report(games,"all")
        self.assertEqual((data["stats"]["games"],data["stats"]["pending"],data["stats"]["unpriced"]),(2,1,1))
        self.assertEqual(data["stats"]["model_net"],5)
        self.assertAlmostEqual(data["stats"]["market_net"],-10+1000/170)
        self.assertEqual(report(games,"locked")["stats"]["model_net"],-10)
        self.assertEqual(report(games,"replay")["stats"]["model_net"],15)
        self.assertEqual(report([],"locked")["stats"]["games"],0)
