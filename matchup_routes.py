"""Matchup preview UI, deliberately separate from editorial power rankings."""
import time
from datetime import datetime, date
from matchup_forecasts import EASTERN, forecast_records, slate_report
from matchup_recap import replay_recap
from matchup_comparison import comparison_table
from matchup_market import capture_market
from flask import Blueprint, render_template, request
from matchup_model import load_games, backtest, implied_odds, goalie_context

matchups = Blueprint('matchups', __name__)

@matchups.route('/matchups')
def index():
    today = datetime.now(EASTERN).date().isoformat()
    cutoff = request.args.get('date', today)
    home = away = result = evaluation = market = snapshot = None
    selected = daily = season = goalies = error = market_error = None
    slate = []
    stale = False
    try:
        cutoff = date.fromisoformat(cutoff).isoformat()
        snapshot, stale = load_games()
        records = forecast_records(snapshot, stale)
        if not stale:
            capture_market(snapshot, records)
        slate, daily, season = slate_report(snapshot, records, cutoff)
        # Existing scheduled team-pair links still open the corresponding game.
        selected = next((row for row in slate if row["result"] and (
            str(row["game"]["id"]) == request.args.get("game") or
            (row["result"]["home"], row["result"]["away"]) ==
            (request.args.get("home"), request.args.get("away")))), None)
        if selected:
            result = selected["result"]
            home, away = result["home"], result["away"]
            evaluation = backtest(snapshot["games"], min(cutoff, today))
        if result and cutoff == today:
            rows = goalie_context(int(time.time() // 900))
            if rows is not None:
                goalies = {team: sorted([r for r in rows if team in r.get("teamAbbrevs", "").split(",")], key=lambda r: r.get("gamesStarted", 0), reverse=True) for team in (home, away)}
        if result and (request.args.get('home_odds') or request.args.get('away_odds')):
            try:
                hi, ai = implied_odds(request.args.get('home_odds', '')), implied_odds(request.args.get('away_odds', ''))
                market = dict(home=hi/(hi+ai), away=ai/(hi+ai), overround=(hi+ai-1)*100,
                              difference=(result['home_win']-hi/(hi+ai))*100)
            except (ValueError, TypeError):
                market_error = 'Enter both prices from the same two-way moneyline market, using -100 or lower / +100 or higher.'
    except ValueError as exc:
        error = str(exc)
    from forecast_store import history_report
    scheduled = {row["game"]["id"]: row for row in slate}
    saved_rows = []
    if slate:
        for row in history_report()["games"]:
            fixture = scheduled.get(row["game_id"])
            if not fixture or fixture["recorded"] != row["recorded"] or str(row["day"]) != cutoff:
                continue
            row["fixture"] = fixture
            saved_rows.append(row)
    covered = {row["game_id"] for row in saved_rows}
    remaining = [row for row in slate if row["game"]["id"] not in covered]
    return render_template('matchups.html', remaining=remaining,
                           comparison=comparison_table(saved_rows,request.args,'asc'),
                           recap=replay_recap(slate), daily=daily, season=season, selected=selected,
                           eastern=EASTERN, home=home, away=away, cutoff=cutoff,
                           today=today, result=result, evaluation=evaluation, market=market,
                           goalies=goalies, market_error=market_error, error=error, stale=stale, slate=slate,
                           last_update=snapshot['fetched_at'] if snapshot else None)


@matchups.get('/matchups/history')
def history():
    from forecast_store import history_report
    from matchup_model import TEAMS
    team = request.args.get("team", "")
    season = request.args.get("season", "")
    report = history_report(team, season)
    from matchup_recap import season_replay
    from matchup_rank_trial import history as rank_trial_history
    return render_template("matchup_history.html", report=report,
                           season_replay=season_replay(team, season),
                           rank_trial=rank_trial_history(report["games"], team, season),
                           comparison=comparison_table(report["games"], request.args, "desc"),
                           teams=TEAMS, team=team, season=season)


@matchups.get("/matchups/ranking-workshop")
def ranking_workshop():
    from matchup_rank_workshop import FIELDS, evaluate
    custom = None
    error = None
    if request.args:
        try:
            custom = tuple(int(request.args[field]) for field in FIELDS)
            if min(custom) < 0 or max(custom) > 100 or sum(custom) != 100:
                raise ValueError
        except (KeyError, ValueError):
            custom = None
            error = "Enter six whole-number weights from 0 to 100 that add up to 100."
    report = evaluate(custom)
    return render_template("ranking_workshop.html", report=report, error=error), 400 if error else 200


@matchups.get("/matchups/moneyline")
def season_moneyline():
    from matchup_season_money import report, season_games
    scope = request.args.get("scope", "all")
    if scope not in ("all", "locked", "promoted", "replay"):
        scope = "all"
    return render_template("season_moneyline.html", scope=scope, data=report(season_games(), scope))


@matchups.get("/matchups/moneyline/weights")
def moneyline_weights():
    from matchup_weight_sweep import experiment
    from matchup_rank_trial import RETURN_WEIGHTS
    try:
        source=int(request.args.get("source",2))
        target=int(request.args.get("target",0))
        shift=int(request.args.get("shift",10))
        metric=request.args.get("metric","net")
        if metric not in ("net","hits"):
            raise ValueError("Choose return or correct picks.")
        report=experiment(source,target,shift,metric)
    except ValueError:
        return ("Invalid weight transfer. Choose distinct components and keep weights nonnegative.",400)
    return render_template("moneyline_weights.html",r=report,source=source,target=target,shift=shift,
                           metric=metric,weights=RETURN_WEIGHTS)
