"""Freeze first pregame forecasts for each official fixture and model revision."""
from forecast_store import open_store
from matchup_market import capture_market
from datetime import datetime, timezone
import json
from zoneinfo import ZoneInfo

from matchup_model import completed, load_games, predict, regulation_scores, summarize_predictions

EASTERN = ZoneInfo("America/New_York")
MODEL_VERSION = "goal-rate-v1"


def forecast(games, game):
    return predict(games, game["homeTeam"]["abbrev"], game["awayTeam"]["abbrev"],
                   game["gameDate"], game.get("neutralSite", False))


def fixture_key(game):
    # A reschedule or venue change invalidates the original matchup assumptions.
    return (game["id"], game["startTimeUTC"], game["homeTeam"]["abbrev"],
            game["awayTeam"]["abbrev"], int(bool(game.get("neutralSite"))), MODEL_VERSION)


def forecast_records(snapshot, stale):
    games = snapshot["games"]
    with open_store() as execute:
        records = {tuple(row[:6]): (row[6], json.loads(row[7])) for row in execute(
            "SELECT game_id,start_utc,home,away,neutral,model,recorded,prediction "
            "FROM matchup_forecasts WHERE season=? AND model=?", (snapshot["season"], MODEL_VERSION))}
        today = datetime.now(EASTERN).date().isoformat()
        for game in games:
            if stale or game["gameDate"] != today or game.get("gameState") not in ("FUT", "PRE"):
                continue
            if game.get("gameScheduleState", "OK") != "OK" or not game.get("startTimeUTC"):
                continue
            key = fixture_key(game)
            if key in records:
                continue
            result = forecast(games, game)
            now = datetime.now(timezone.utc)
            if now >= datetime.fromisoformat(game["startTimeUTC"].replace("Z", "+00:00")):
                continue
            execute("INSERT INTO matchup_forecasts VALUES (?,?,?,?,?,?,?,?,?,?) ON CONFLICT DO NOTHING",
                       (*key, snapshot["season"], now.isoformat(), snapshot["fetched_at"], json.dumps(result)))
            saved = execute("SELECT recorded,prediction FROM matchup_forecasts WHERE "
                               "(game_id,start_utc,home,away,neutral,model)=(?,?,?,?,?,?)", key).fetchone()
            records[key] = (saved[0], json.loads(saved[1]))
        recorded_ids = {key[0] for key in execute("SELECT DISTINCT game_id FROM matchup_forecasts WHERE season=?", (snapshot["season"],))}
        settled = dict((row[0], row[1:]) for row in execute(
            "SELECT game_id,start_utc,home,away,neutral,home_reg,away_reg,home_final,away_final FROM matchup_results"))
        for game in games:
            if stale or game["id"] not in recorded_ids or not completed(game):
                continue
            home_reg, away_reg = regulation_scores(game)
            scores = (*fixture_key(game)[1:5], home_reg, away_reg, game["homeTeam"]["score"], game["awayTeam"]["score"])
            if settled.get(game["id"]) == scores:
                continue
            execute("""INSERT INTO matchup_results VALUES (?,?,?,?,?,?,?,?,?,?)
                       ON CONFLICT(game_id) DO UPDATE SET start_utc=excluded.start_utc,
                       home=excluded.home, away=excluded.away, neutral=excluded.neutral,
                       home_reg=excluded.home_reg, away_reg=excluded.away_reg,
                       home_final=excluded.home_final, away_final=excluded.away_final,
                       source_time=excluded.source_time
                       WHERE matchup_results.source_time < excluded.source_time""",
                    (game["id"], *scores, snapshot["fetched_at"]))
    return records


def refresh_forecasts():
    snapshot, stale = load_games()
    records = forecast_records(snapshot, stale)
    if not stale:
        import os
        from matchup_goalies import run_slate
        key = os.getenv("AITYX_API_KEY")
        from matchup_nightly_totals import capture
        capture(snapshot, records, key)
        capture_market(snapshot, records)
        from matchup_rank_trial import capture as capture_rank_trial
        import requests
        import logging
        try:
            capture_rank_trial(snapshot, records, key)
        except (requests.RequestException, KeyError, ValueError, OSError) as exc:
            logging.warning("Daily ranking trial deferred (%s)", type(exc).__name__)
        if key:
            run_slate(snapshot, records, key)
            from matchup_tiebreak import capture_splits
            capture_splits(snapshot, records, key)


def slate_report(snapshot, records, day):
    rows, outcomes, season_outcomes = [], [], []
    games = snapshot["games"]
    for game in games:
        scheduled = game.get("gameScheduleState", "OK") == "OK" and game.get("startTimeUTC")
        saved = records.get(fixture_key(game)) if scheduled else None
        final = completed(game)
        home, away = game["homeTeam"], game["awayTeam"]
        winner = (home if home["score"] > away["score"] else away)["abbrev"] if final else None
        if saved and final and game["gameDate"] <= day:
            observation = (saved[1]["home_win"], int(winner == home["abbrev"]))
            season_outcomes.append(observation)
            if game["gameDate"] == day:
                outcomes.append(observation)
        if game["gameDate"] == day:
            result = saved[1] if saved else forecast(games, game) if scheduled else None
            start = datetime.fromisoformat(game["startTimeUTC"].replace("Z", "+00:00")) if scheduled else None
            rows.append(dict(game=game, result=result, recorded=saved[0] if saved else None,
                             winner=winner, start=start, status=game.get("gameScheduleState") if not scheduled else game["gameState"]))
    rows.sort(key=lambda row: (row["start"] is None, row["start"]))
    return rows, summarize_predictions(outcomes), summarize_predictions(season_outcomes)


def start_scheduler():
    from datetime import datetime, timezone
    from apscheduler.schedulers.background import BackgroundScheduler

    scheduler = BackgroundScheduler(timezone="UTC")
    scheduler.add_job(refresh_forecasts, "interval", minutes=15,
                                      next_run_time=datetime.now(timezone.utc), max_instances=1)
    from rankings_jobs import refresh_daily_rankings
    scheduler.add_job(refresh_daily_rankings, "cron", minute="*/15", timezone=EASTERN,
                      next_run_time=datetime.now(timezone.utc), coalesce=True, max_instances=1)
    scheduler.start()
    return scheduler
