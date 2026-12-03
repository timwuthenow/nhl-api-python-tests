from datetime import date
import json
import unittest

from matchup_goalies import attach_comparisons, goalie_evidence


class GoalieTests(unittest.TestCase):
    def test_shrink_toward_team_and_use_team_shots_per_60(self):
        rows = [dict(teamAbbrev="TOR", playerId=n, lastName=name, goalieFullName=name,
                     shotsAgainst=300, saves=saves, timeOnIce=36000)
                for n, name, saves in [(1,"First",280),(2,"Second",260)]]
        result = goalie_evidence("TOR", dict(name="First",status="confirmed"), rows)
        self.assertAlmostEqual(result["team_sv"], .9)
        self.assertAlmostEqual(result["delta"], -.5)
        self.assertEqual(result["shots"],300)
        self.assertEqual(goalie_evidence("TOR",dict(name="Missing",status="likely"),rows)["available"],0)

    def test_ambiguous_surname_abstains(self):
        rows = [dict(teamAbbrev="TOR",lastName="Smith",playerId=i) for i in (1,2)]
        self.assertEqual(goalie_evidence("TOR",dict(name="Smith",status="confirmed"),rows)["available"],0)

    def test_season_grades_only_same_settled_pairs_including_skips(self):
        row = dict(game_id=1,recorded="t1",season_id="20262027",day=date(2026,12,3),
                   home_mean=3,away_mean=2,home_p=.6,model_p=.6,home="TOR",away="FLA",
                   home_reg=2,away_reg=2,home_final=3,away_final=2,graded=True,superseded=False)
        goalie = dict(name="unknown",status="unknown",shots=0)
        evidence = json.dumps(dict(sides=dict(home=goalie,away=goalie),source="fixture"))
        candidate = json.dumps(dict(home_reason=2,away_reason=2,home_effect=0,away_effect=0,
                                    home_goals=3,away_goals=2,home_win=.6))
        runs={(1,"t1"):("Saved",evidence,candidate),(2,"t1"):("Late",evidence,candidate)}
        summary, = attach_comparisons([row,dict(row,game_id=2),dict(row,game_id=3)],runs)
        self.assertEqual((summary["n"],summary["changed"],summary["total"]),(1,0,3))
        self.assertEqual(summary["candidate"],summary["baseline"])
        self.assertAlmostEqual(summary["candidate"]["mae"],.5)
        self.assertAlmostEqual(summary["candidate"]["brier"],.16)
