"""Frozen, user-supplied 2026–27 Stanley Cup odds as a modest ranking prior.

These are ranking seeds, not calibrated game-winning probabilities. Do not update
this snapshot with in-season odds: that would mix current results into the prior.
"""
from season_config import EARLY_SEASON_GAMES, stabilize_early_score

PRESEASON_CUP_ODDS = {
    'FLA': 640, 'CAR': 700, 'COL': 750, 'EDM': 900, 'VGK': 1000,
    'TBL': 1200, 'MIN': 1300, 'WSH': 1500, 'DAL': 1600, 'MTL': 2250,
    'ANA': 2900, 'BUF': 3000, 'UTA': 3000, 'LAK': 3000, 'NJD': 3000,
    'OTT': 3500, 'TOR': 3500, 'SJS': 3500, 'PHI': 5000, 'CBJ': 6000,
    'NYR': 8000, 'BOS': 10000, 'PIT': 10000, 'NYI': 15000,
    'DET': 15000, 'NSH': 20000, 'WPG': 20000, 'STL': 25000,
    'CHI': 25000, 'SEA': 50000, 'CGY': 100000, 'VAN': 100000,
}

# Optional subjective corrections for news NOT already reflected in the odds.
# Score points, not rank positions. They fade with the rest of the prior.
# Example: {'FLA': -3.0}; leave empty when the odds' injury timing is unknown.
PRESEASON_SCORE_ADJUSTMENTS = {}


def preseason_score(team_code):
    """Map average tied ranks linearly to 65 (favorite) through 35 (last)."""
    odds = PRESEASON_CUP_ODDS.get(team_code)
    if odds is None:
        return 50.0
    values = list(PRESEASON_CUP_ODDS.values())
    better = sum(value < odds for value in values)
    tied = values.count(odds)
    rank = 1 + better + (tied - 1) / 2
    score = 65.0 - 30.0 * (rank - 1) / (len(values) - 1)
    return max(0.0, min(100.0, score + PRESEASON_SCORE_ADJUSTMENTS.get(team_code, 0)))


def preseason_weight(games_played):
    return 0.0  # Saved odds are reference-only; all teams use performance.


def blend_preseason_score(team_code, performance_score, games_played):
    return performance_score


def preseason_context(team_code, games_played):
    """Display information without changing the stored ranking schema."""
    return dict(odds=PRESEASON_CUP_ODDS.get(team_code),
                score=preseason_score(team_code),
                weight=preseason_weight(games_played) * 100,
                adjustment=PRESEASON_SCORE_ADJUSTMENTS.get(team_code, 0))
