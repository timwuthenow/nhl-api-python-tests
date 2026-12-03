"""Verify the market prior, fade-out, and preseason-only ranking generation."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock

import pandas as pd
from elite_rankings_calculator import UltimateRankingsCalculator, get_ultimate_rankings
from preseason_ratings import (PRESEASON_CUP_ODDS, PRESEASON_SCORE_ADJUSTMENTS,
                               preseason_score, blend_preseason_score)


class PreseasonRatingsTests(unittest.TestCase):
    def test_all_teams_and_ties(self):
        self.assertEqual(set(PRESEASON_CUP_ODDS), set(UltimateRankingsCalculator().team_codes))
        self.assertEqual(PRESEASON_CUP_ODDS['UTA'], 3000)
        self.assertEqual(preseason_score('FLA'), 65)
        self.assertEqual(preseason_score('BOS'), preseason_score('PIT'))
        self.assertEqual(preseason_score('CGY'), preseason_score('VAN'))
        self.assertEqual(preseason_score('UNKNOWN'), 50)
        teams = sorted(PRESEASON_CUP_ODDS, key=PRESEASON_CUP_ODDS.get)
        scores = [preseason_score(t) for t in teams]
        self.assertEqual(scores, sorted(scores, reverse=True))
        self.assertTrue(all(35 <= score <= 65 for score in scores))

    def test_preseason_and_manual_adjustment_do_not_change_performance(self):
        self.assertEqual(blend_preseason_score('FLA', 20, 0), 20)
        self.assertEqual(blend_preseason_score('FLA', 20, 1), 20)
        self.assertEqual(blend_preseason_score('FLA', 20, 5), 20)
        for gp in (10, 30, 82):
            self.assertEqual(blend_preseason_score('FLA', 20, gp), 20)
        with patch.dict(PRESEASON_SCORE_ADJUSTMENTS, {'FLA': -3}):
            self.assertEqual(preseason_score('FLA'), 62)
            self.assertEqual(blend_preseason_score('FLA', 20, 5), 20)
            self.assertEqual(blend_preseason_score('FLA', 20, 10), 20)

    def test_no_games_produces_neutral_rankings(self):
        standings = [dict(team=team, gp=0, p_pct=0, diff=0, streak='')
                     for team in PRESEASON_CUP_ODDS]
        with patch('elite_rankings_calculator.os.listdir', return_value=[]), \
             patch.object(UltimateRankingsCalculator, 'get_nhl_standings', return_value=standings), \
             patch('last_10_fetcher.Last10Fetcher.get_team_last_10_games', return_value=[]), \
             patch('elite_rankings_calculator.DatabaseManager'):
            result = get_ultimate_rankings()
        self.assertEqual(len(result), 32)
        self.assertTrue((result['ultimate_score'] == 50).all())
        self.assertTrue((result['games_played'] == 0).all())
        self.assertTrue((result['last_10_record'] == '0-0-0').all())
        for row in result.to_dict('records'):
            self.assertEqual(row['ultimate_score'], 50.0)

    def test_basic_file_selection_excludes_generated_rankings(self):
        with patch('elite_rankings_calculator.os.listdir', return_value=[
                'nhl_power_rankings_20261004.csv',
                'nhl_power_rankings_ultimate_20261004.csv']), \
             patch('elite_rankings_calculator.pd.read_csv', return_value=pd.DataFrame()) as read, \
             patch.object(UltimateRankingsCalculator, 'get_nhl_standings', return_value=[]):
            get_ultimate_rankings()
        read.assert_called_once_with('nhl_power_rankings_20261004.csv')


if __name__ == '__main__':
    unittest.main()
