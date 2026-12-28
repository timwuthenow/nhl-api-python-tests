import unittest

from matchup_goalies import goalie_evidence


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
