"""Offline regression checks for the season rollover and early-season scores."""
import unittest
from unittest.mock import Mock, patch

from elite_rankings_calculator import UltimateRankingsCalculator
from last_10_fetcher import Last10Fetcher
from season_config import CURRENT_SEASON, stabilize_early_score
from preseason_ratings import preseason_score


class SeasonRolloverTests(unittest.TestCase):
    def test_small_samples_are_neutral_and_full_samples_unchanged(self):
        for score in (0, 30, 50, 80, 100):
            self.assertEqual(stabilize_early_score(score, 0), 50)
            self.assertEqual(stabilize_early_score(score, 10), score)
            self.assertEqual(stabilize_early_score(score, 82), score)
        self.assertEqual(stabilize_early_score(100, 1), 55)
        self.assertEqual(stabilize_early_score(0, 1), 45)
        self.assertEqual(stabilize_early_score(80, 5), 65)

    def test_schedule_uses_configured_season_and_only_completed_regular_games(self):
        fetcher = Last10Fetcher()
        def game(date, game_type=2, state='OFF'):
            return dict(gameDate=date, gameType=game_type, gameState=state,
                        homeTeam=dict(score=3), awayTeam=dict(score=1))
        completed = game('2026-10-03')
        response = Mock(status_code=200)
        response.json.return_value = {'games': [
            game('2025-10-03'), game('2026-09-25', 1),
            game('2026-10-04', state='FUT'), completed,
        ]}
        with patch.object(fetcher.session, 'get', return_value=response) as get:
            self.assertEqual(fetcher.get_team_last_10_games('CAR'), [completed])
        self.assertTrue(get.call_args.args[0].endswith('/CAR/' + CURRENT_SEASON))

    def test_standings_reject_previous_season(self):
        calc = UltimateRankingsCalculator()
        response = Mock()
        response.json.return_value = {'standings': [
            dict(seasonId=20252026, teamAbbrev={'default': 'FLA'}),
            dict(seasonId=int(CURRENT_SEASON), teamAbbrev={'default': 'CAR'},
                 gamesPlayed=1, pointPctg=1.0),
        ]}
        with patch('elite_rankings_calculator.requests.Session') as session:
            session.return_value.get.return_value = response
            standings = calc.get_nhl_standings()
        self.assertEqual([t['team'] for t in standings], ['CAR'])
        self.assertAlmostEqual(calc.calculate_opponent_strength(standings)['CAR'],
                               1.0)

    def test_ultimate_score_applies_adjustment_once(self):
        calc = UltimateRankingsCalculator()
        calc.last_10_fetcher.get_team_last_10_games = Mock(return_value=[])
        data = dict(games_played=0, goals_for=0, goals_against=0)
        calc.observed_metrics.team = Mock(return_value={'shot_share_5v5': 50})
        def score(gp):
            calc.last_10_fetcher.get_team_last_10_games.return_value = ([
                dict(id=1, homeTeam=dict(abbrev='CAR', score=3),
                     awayTeam=dict(abbrev='BOS', score=2), gameOutcome={'lastPeriodType': 'REG'})
            ] if gp else [])
            return calc.calculate_ultimate_score('CAR', data, [
                dict(team='CAR', gp=gp, p_pct=100, diff=0, streak='')
            ], {})
        full_score = score(10)
        self.assertEqual(score(0), 50.0)
        self.assertEqual(score(1), full_score)
        self.assertEqual(score(7), full_score)
        self.assertEqual(score(82), full_score)


if __name__ == '__main__':
    unittest.main()
