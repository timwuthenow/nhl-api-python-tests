import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock
import pandas as pd
from ranking_metrics import parse_game, ObservedMetrics, performance_components
from database_manager import DatabaseManager


def event(team, kind='shot-on-goal', situation='1551', period='REG'):
    return dict(typeDescKey=kind, situationCode=situation,
                periodDescriptor={'periodType': period}, details={'eventOwnerTeamId': team})


def game(diff=1, outcome='REG'):
    return dict(id=1, homeTeam={'abbrev': 'CAR', 'score': max(0, diff)},
                awayTeam={'abbrev': 'BOS', 'score': max(0, -diff)},
                gameOutcome={'lastPeriodType': outcome})


class ObservedTests(unittest.TestCase):
    def test_counts_goals_as_shots_excludes_special_teams_empty_net_shootout(self):
        data = dict(gameState='OFF', homeTeam=dict(id=1, abbrev='CAR', sog=4),
                    awayTeam=dict(id=2, abbrev='BOS', sog=1), plays=[
                        event(1), event(1, 'goal'), event(2),
                        event(1, 'goal', '1451'), event(1, 'goal', '0551'),
                        event(1, 'goal', '1551', 'SO')])
        self.assertEqual(parse_game(data), {'CAR': {'shots': 2, 'goals': 1}, 'BOS': {'shots': 1, 'goals': 0}})
        data['homeTeam']['sog'] = 5
        with self.assertRaises(ValueError): parse_game(data)

    def test_pdo_uses_totals_not_average_game_percentages_and_missing_is_unavailable(self):
        metrics = ObservedMetrics()
        metrics.game = Mock(side_effect=[{'CAR': dict(shots=10, goals=2), 'BOS': dict(shots=20, goals=1)},
                                        {'CAR': dict(shots=30, goals=2), 'BOS': dict(shots=20, goals=3)}])
        result = metrics.team('CAR', [dict(id=1), dict(id=2)])
        self.assertEqual(result['pdo'], 100)
        self.assertEqual(result['shot_share_5v5'], 50)
        metrics.game = Mock(return_value=None)
        self.assertIsNone(metrics.team('CAR', [dict(id=3)])['pdo'])
        self.assertIsNone(metrics.team('CAR', [])['pdo'])

    def test_margin_cap_equal_games_and_shootout(self):
        observed = {'shot_share_5v5': 50}
        a = performance_components('CAR', [game(3)], {'BOS': .5}, observed)
        b = performance_components('CAR', [game(8)], {'BOS': .5}, observed)
        self.assertEqual(a, b)
        self.assertEqual(a, performance_components('CAR', [game(3)] * 4, {'BOS': .5}, observed))
        so = performance_components('CAR', [game(1, 'SO')], {'BOS': .5}, observed)
        self.assertEqual(so['capped_goal_diff_per_game'], 0)
        self.assertEqual(so['record_component'], 45)
        self.assertEqual(performance_components('CAR', [game(-1, 'OT')], {}, observed)['record_component'], 22.5)

    def test_live_margin_cap_clips_each_game_and_rescales_component(self):
        for diff, capped, contribution in [(8, 5, 23), (4, 4, 20.7), (-7, -5, 0)]:
            with self.subTest(diff=diff):
                result = performance_components('CAR', [game(diff)], {}, {},
                                                margin_cap=5, margin_weight=.23, shot_weight=.22)
                self.assertEqual(result['capped_goal_diff_per_game'], capped)
                self.assertAlmostEqual(result['margin_component'], contribution)
        mixed = performance_components('CAR', [game(8), game(-3)], {}, {}, margin_cap=5)
        self.assertEqual(mixed['capped_goal_diff_per_game'], 1)

    def test_schedule_bounded_shots_independent_and_pdo_not_scored(self):
        missing = performance_components('CAR', [game()], {'BOS': 1}, {'shot_share_5v5': None})
        self.assertEqual(missing['shot_component'], 10)
        self.assertEqual(missing['schedule_adjustment'], 0)
        self.assertEqual(missing, performance_components('CAR', [game()], {'BOS': 0}, {'shot_share_5v5': None}))
        better = performance_components('CAR', [game()], {'BOS': 1}, {'shot_share_5v5': 60, 'pdo': 120})
        self.assertEqual(better['performance_score'] - missing['performance_score'], 4)
        same = performance_components('CAR', [game()], {'BOS': 1}, {'shot_share_5v5': 60, 'pdo': 80})
        self.assertEqual(better, same)

    def test_database_retains_new_metrics_and_unavailable_values(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = DatabaseManager(str(Path(tmp) / 'rankings.db'))
            self.assertTrue(db.save_rankings(pd.DataFrame([dict(team='CAR', ultimate_rank=1,
                model_version='v2', shot_share_5v5=54.2, pdo=None, metric_games=0)])))
            row = db.get_latest_rankings().iloc[0]
            self.assertEqual(row.shot_share_5v5, 54.2)
            self.assertTrue(pd.isna(row.pdo))

class PartialCoverageTests(unittest.TestCase):
    def test_partial_games_retain_observed_pdo_and_shots(self):
        metrics=ObservedMetrics()
        metrics.game=Mock(side_effect=[{'CAR':dict(shots=30,goals=3),'BOS':dict(shots=20,goals=2)},None])
        result=metrics.team('CAR',[dict(id=1),dict(id=2)])
        self.assertEqual(result['shot_share_5v5'],60)
        self.assertEqual(result['pdo'],100)
        from ranking_metrics import scoring_shot_share
        self.assertEqual(scoring_shot_share(result),55)
        self.assertEqual(result['metric_games'],1)

    def test_missing_coverage_shrinks_both_directions_without_changing_full_data(self):
        from ranking_metrics import scoring_shot_share
        for share in (40,60):
            self.assertEqual(scoring_shot_share(dict(shot_share_5v5=share,metric_games=5,metric_games_total=5)),share)
            self.assertEqual(scoring_shot_share(dict(shot_share_5v5=share,metric_games=4,metric_games_total=5)),50+(share-50)*.8)
            self.assertEqual(scoring_shot_share(dict(shot_share_5v5=share,metric_games=0,metric_games_total=5)),50)

class BlendedRecordTests(unittest.TestCase):
    def test_season_and_recent_weights(self):
        games=[game(1)] * 7 + [game(-1)] * 2 + [game(-1, 'OT')]
        result=performance_components('CAR',games,{}, {'shot_share_5v5':50},season_points_pct=40)
        self.assertEqual(result['recent_points_percentage'],75)
        self.assertAlmostEqual(result['record_component'],.27*40+.18*75)
        self.assertAlmostEqual(result['record_component'],result['season_record_component']+result['recent_record_component'])
        stronger=performance_components('CAR',games,{}, {'shot_share_5v5':50},season_points_pct=80)
        self.assertAlmostEqual(stronger['performance_score']-result['performance_score'],.27*40)
        for key in ['margin_component','shot_component','special_teams_component']:
            self.assertEqual(result[key],stronger[key])

    def test_equal_windows_preserve_score_and_neutral_unplayed(self):
        games=[game(1)]*3+[game(-1)]
        old=performance_components('CAR',games,{}, {'shot_share_5v5':50})
        new=performance_components('CAR',games,{}, {'shot_share_5v5':50},season_points_pct=75)
        self.assertEqual(old,new)
        neutral=performance_components('CAR',[],{}, {'shot_share_5v5':50},season_points_pct=50)
        self.assertEqual(neutral['performance_score'],50)
