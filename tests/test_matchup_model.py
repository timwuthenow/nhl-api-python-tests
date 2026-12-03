import unittest
from matchup_model import predict, regulation_scores, moneyline, implied_odds, backtest


def game(day='2026-10-01', h=4, a=2, ending='REG'):
    return dict(gameDate=day, gameState='OFF', homeTeam=dict(abbrev='CAR',score=h),
                awayTeam=dict(abbrev='EDM',score=a), gameOutcome=dict(lastPeriodType=ending))

class MatchupTests(unittest.TestCase):
    def test_neutral_equal_is_even(self):
        p=predict([], 'CAR','EDM','2026-10-10',True)
        self.assertAlmostEqual(p['home_win'],.5)
        self.assertAlmostEqual(p['home_reg']+p['away_reg']+p['tie'],1)

    def test_home_advantage_and_swap_symmetry(self):
        self.assertGreater(predict([], 'CAR','EDM','2026-10-10')['home_win'], .5)
        games=[game()]
        p=predict(games,'CAR','EDM','2026-10-10',True)
        q=predict(games,'EDM','CAR','2026-10-10',True)
        self.assertAlmostEqual(p['home_win'],q['away_win'])

    def test_no_same_day_or_future_leakage(self):
        history=[game()]
        p=predict(history,'CAR','EDM','2026-10-10')
        q=predict(history+[game('2026-10-10',9,0),game('2026-10-11',9,0)],'CAR','EDM','2026-10-10')
        self.assertEqual(p,q)

    def test_extra_time_goal_removed(self):
        self.assertEqual(regulation_scores(game(h=3,a=2,ending='OT')),(2,2))
        self.assertEqual(regulation_scores(game(h=2,a=3,ending='SO')),(2,2))
        self.assertEqual(regulation_scores(game()),(4,2))

    def test_market_conversion(self):
        self.assertEqual(moneyline(.6),'-150')
        self.assertEqual(moneyline(.4),'+150')
        self.assertAlmostEqual(implied_odds(-150),.6)
        self.assertAlmostEqual(implied_odds(150),.4)
        for value in ['nan','inf','0','99','-20']:
            with self.assertRaises(ValueError): implied_odds(value)

    def test_rest_and_invalid_matchup(self):
        p=predict([game()],'CAR','EDM','2026-10-02')
        self.assertTrue(all(r['b2b'] for r in p['inputs']))
        with self.assertRaises(ValueError): predict([],'CAR','CAR','2026-10-02')

    def test_backtest_requires_history_and_excludes_cutoff(self):
        games=[game(f'2026-10-0{i}') for i in range(1,6)]
        result=backtest(games,'2026-10-05')
        self.assertEqual(result['n'],1)
        self.assertGreaterEqual(result['brier'],0)
