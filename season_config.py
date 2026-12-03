"""
NHL Season Configuration for 2026-27
"""
from datetime import datetime, timedelta

# Broad season boundary; game type filtering excludes preseason games.
SEASON_YEAR = 2026
CURRENT_SEASON = f"{SEASON_YEAR}{SEASON_YEAR + 1}"
SEASON_LABEL = f"{SEASON_YEAR}-{str(SEASON_YEAR + 1)[-2:]}"
SEASON_START_DATE = datetime(SEASON_YEAR, 9, 1)
# Season context supplied by the rankings author; does not affect team scores.
DEFENDING_CHAMPION = "Carolina Hurricanes"
EARLY_SEASON_GAMES = 10


def stabilize_early_score(score, games_played, neutral_score=50.0):
    """Fade in the existing formula over a team's first ten games."""
    confidence = min(1.0, max(0, games_played) / EARLY_SEASON_GAMES)
    return neutral_score + confidence * (score - neutral_score)

# Game Type codes in NHL API
GAME_TYPE_PRESEASON = 1
GAME_TYPE_REGULAR = 2
GAME_TYPE_PLAYOFFS = 3
GAME_TYPE_ALLSTAR = 4

# Only use regular season games
ALLOWED_GAME_TYPES = [GAME_TYPE_REGULAR]

# Date range for rankings calculation
# Only look at games since season start
def get_ranking_date_range():
    """Get the date range for rankings calculation"""
    end_date = datetime.now()
    # Only go back to season start, not before
    start_date = max(SEASON_START_DATE, end_date - timedelta(days=14))
    return start_date, end_date

def is_regular_season_game(game_type):
    """Check if a game is a regular season game"""
    return game_type == GAME_TYPE_REGULAR

def get_season_string():
    """Get season string for API calls"""
    return CURRENT_SEASON
