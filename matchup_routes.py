"""Matchup preview UI, deliberately separate from editorial power rankings."""
import time
from datetime import datetime, date
from zoneinfo import ZoneInfo
from flask import Blueprint, render_template, request
from matchup_model import TEAMS, load_games, predict, backtest, implied_odds, goalie_context

matchups = Blueprint('matchups', __name__)

@matchups.route('/matchups')
def index():
    today = datetime.now(ZoneInfo('America/New_York')).date().isoformat()
    cutoff = request.args.get('date', today)
    home, away = request.args.get('home', 'CAR'), request.args.get('away', 'EDM')
    neutral = request.args.get('neutral') == '1'
    result = evaluation = market = snapshot = None
    slate = []
    goalies = None
    error = market_error = None
    stale = False
    try:
        selected = date.fromisoformat(cutoff)
        # Historical dates use a strict pregame cutoff. Future dates cannot know future rest.
        if selected > date.fromisoformat(today):
            raise ValueError('Choose today or an earlier date; future rest and results are not yet known.')
        snapshot, stale = load_games()
        slate = [g for g in snapshot['games'] if g['gameDate'] == cutoff]
        selected_game = next((g for g in slate if g['homeTeam']['abbrev'] == home and g['awayTeam']['abbrev'] == away), None)
        if selected_game:
            neutral = bool(selected_game.get('neutralSite', False))
        result = predict(snapshot['games'], home, away, cutoff, neutral)
        result['scheduled'] = selected_game is not None
        evaluation = backtest(snapshot['games'], cutoff)
        if cutoff == today:
            rows = goalie_context(int(time.time() // 900))
            if rows is not None:
                goalies = {team: sorted([r for r in rows if team in r.get("teamAbbrevs", "").split(",")], key=lambda r: r.get("gamesStarted", 0), reverse=True) for team in (home, away)}
        if request.args.get('home_odds') or request.args.get('away_odds'):
            try:
                hi, ai = implied_odds(request.args.get('home_odds', '')), implied_odds(request.args.get('away_odds', ''))
                market = dict(home=hi/(hi+ai), away=ai/(hi+ai), overround=(hi+ai-1)*100,
                              difference=(result['home_win']-hi/(hi+ai))*100)
            except (ValueError, TypeError):
                market_error = 'Enter both prices from the same two-way moneyline market, using -100 or lower / +100 or higher.'
    except ValueError as exc:
        error = str(exc)
    return render_template('matchups.html', teams=TEAMS, home=home, away=away, cutoff=cutoff,
                           today=today, result=result, evaluation=evaluation, market=market,
                           goalies=goalies, market_error=market_error, error=error, stale=stale, slate=slate,
                           last_update=snapshot['fetched_at'] if snapshot else None)
