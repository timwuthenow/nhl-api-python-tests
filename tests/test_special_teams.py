import unittest
from special_teams import parse_reports
from season_config import CURRENT_SEASON

class SpecialTeamsTests(unittest.TestCase):
    def test_net_rates_use_opportunities_and_shorthanded_goals(self):
        pp=[dict(teamId=12,seasonId=CURRENT_SEASON,gamesPlayed=7,ppOpportunities=30,powerPlayGoalsFor=7,shGoalsAgainst=1)]
        pk=[dict(teamId=12,seasonId=CURRENT_SEASON,gamesPlayed=7,timesShorthanded=28,ppGoalsAgainst=2,shGoalsFor=2)]
        r=parse_reports(pp,pk)['CAR']
        self.assertAlmostEqual(r['official_pp_pct'],100*7/30)
        self.assertEqual(r['official_net_pp_pct'],20)
        self.assertAlmostEqual(r['official_pk_pct'],100*26/28)
        self.assertEqual(r['official_net_pk_pct'],100)
        pp[0]['ppOpportunities']=0
        self.assertIsNone(parse_reports(pp,pk)['CAR']['official_net_pp_pct'])
        pk[0]['gamesPlayed']=6
        self.assertEqual(parse_reports(pp,pk),{})

class CombinedSpecialTeamsTests(unittest.TestCase):
    def test_neutral_missing_and_bounded(self):
        from special_teams import combined_special_teams
        self.assertEqual(combined_special_teams({})['special_teams_score'],50)
        self.assertEqual(combined_special_teams({'official_net_pp_pct':float('nan'), 'pp_opportunities':20})['special_teams_score'],50)
        score=combined_special_teams(dict(official_net_pp_pct=50,pp_opportunities=100,official_net_pk_pct=150,pk_opportunities=100))
        self.assertEqual(score['special_teams_score'],100)

    def test_opportunity_smoothing_and_equal_units(self):
        from special_teams import combined_special_teams
        small=combined_special_teams(dict(official_net_pp_pct=40,pp_opportunities=1))
        large=combined_special_teams(dict(official_net_pp_pct=40,pp_opportunities=40))
        self.assertLess(small['special_teams_score'],large['special_teams_score'])
        pk=combined_special_teams(dict(official_net_pk_pct=100,pk_opportunities=40))
        self.assertAlmostEqual(large['special_teams_score'],pk['special_teams_score'])

    def test_special_teams_changes_score_by_ten_percent(self):
        from ranking_metrics import performance_components
        games=[dict(homeTeam=dict(abbrev='CAR',score=2),awayTeam=dict(abbrev='BOS',score=1),gameOutcome={'lastPeriodType':'REG'})]
        neutral=performance_components('CAR',games,{}, {'shot_share_5v5':50})
        better=performance_components('CAR',games,{}, {'shot_share_5v5':50},dict(official_net_pp_pct=40,pp_opportunities=40))
        self.assertAlmostEqual(better['performance_score']-neutral['performance_score'],.10*(better['special_teams_score']-50))
        self.assertEqual(better['record_component'],neutral['record_component'])
