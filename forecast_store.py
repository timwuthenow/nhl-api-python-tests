"""Storage for immutable pregame predictions and official score settlements."""
from collections import defaultdict
from matchup_model import implied_odds
from contextlib import closing, contextmanager
from datetime import datetime
import json
import os
from pathlib import Path
import sqlite3
from zoneinfo import ZoneInfo


@contextmanager
def open_store():
    url = os.environ.get("MATCHUP_DATABASE_URL") or os.environ.get("DATABASE_URL")
    if url:
        import psycopg
        conn = psycopg.connect(url, connect_timeout=5)
    else:
        path = Path(os.environ.get("MATCHUP_FORECAST_DB", "output/matchup_forecasts.sqlite3"))
        path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(path, timeout=10)
    with closing(conn), conn:
        def execute(sql, args=()):
            return conn.execute(sql.replace("?", "%s") if url else sql, args)

        execute("""CREATE TABLE IF NOT EXISTS matchup_forecasts (
            game_id INTEGER, start_utc TEXT, home TEXT, away TEXT, neutral INTEGER, model TEXT,
            season TEXT, recorded TEXT, source_time TEXT, prediction TEXT,
            PRIMARY KEY(game_id, start_utc, home, away, neutral, model))""")
        execute("""CREATE TABLE IF NOT EXISTS matchup_results (
            game_id INTEGER PRIMARY KEY, start_utc TEXT, home TEXT, away TEXT, neutral INTEGER,
            home_reg INTEGER, away_reg INTEGER, home_final INTEGER, away_final INTEGER,
            source_time TEXT)""")
        execute("""CREATE TABLE IF NOT EXISTS matchup_moneylines (
            game_id INTEGER, start_utc TEXT, home TEXT, away TEXT, neutral INTEGER,
            home_ml INTEGER NOT NULL, away_ml INTEGER NOT NULL, event_id TEXT, book TEXT, observed TEXT,
            PRIMARY KEY(game_id,start_utc,home,away,neutral))""")
        execute("""CREATE TABLE IF NOT EXISTS rank_trial_days (
            day TEXT PRIMARY KEY, teams TEXT NOT NULL)""")
        execute("""CREATE TABLE IF NOT EXISTS rank_trial_picks (
            game_id INTEGER, recorded TEXT, captured TEXT, evidence TEXT,
            PRIMARY KEY(game_id,recorded))""")
        execute("""CREATE TABLE IF NOT EXISTS rank_quality_picks (
            game_id INTEGER, recorded TEXT, captured TEXT, pick TEXT, evidence TEXT,
            PRIMARY KEY(game_id,recorded))""")
        execute("""CREATE TABLE IF NOT EXISTS rank_return_picks (
            game_id INTEGER, recorded TEXT, captured TEXT, pick TEXT, evidence TEXT,
            PRIMARY KEY(game_id,recorded))""")
        execute("""CREATE TABLE IF NOT EXISTS rank_trial_lines (
            game_id INTEGER, recorded TEXT, observed TEXT, line DOUBLE PRECISION,
            PRIMARY KEY(game_id,recorded))""")
        yield execute


def history_report(team="", season=""):
    clauses, args = [], []
    if team:
        clauses.append("(f.home=? OR f.away=?)")
        args.extend((team, team))
    if season:
        clauses.append("f.season=?")
        args.append(season)
    where = " WHERE " + " AND ".join(clauses) if clauses else ""
    with open_store() as execute:
        seasons = [row[0] for row in execute("SELECT DISTINCT season FROM matchup_forecasts ORDER BY season DESC")]
        rows = execute("""SELECT f.start_utc,f.away,f.home,f.model,f.recorded,f.prediction,
                          r.start_utc,r.away_reg,r.home_reg,r.away_final,r.home_final,
                          r.home,r.away,r.neutral,f.neutral,f.season,q.home_ml,q.away_ml,q.book,q.observed,f.game_id
                          FROM matchup_forecasts f LEFT JOIN matchup_results r ON r.game_id=f.game_id
                          LEFT JOIN matchup_moneylines q ON (q.game_id,q.start_utc,q.home,q.away,q.neutral)
                              =(f.game_id,f.start_utc,f.home,f.away,f.neutral)"""
                       + where + " ORDER BY f.start_utc DESC, f.game_id, f.model", args).fetchall()
    games, errors = [], []
    periods = defaultdict(list)
    for start, away, home, model, recorded, payload, played, ar, hr, af, hf, final_home, final_away, neutral, original_neutral, season_id, home_ml, away_ml, book, observed, gid in rows:
        prediction = json.loads(payload)
        away_mean, home_mean = prediction["away_rate"], prediction["home_rate"]
        graded = (start, home, away, original_neutral) == (played, final_home, final_away, neutral)
        if graded:
            errors.append((abs(away_mean - ar) + abs(home_mean - hr)) / 2)
        day = datetime.fromisoformat(start.replace("Z", "+00:00")).astimezone(ZoneInfo("America/New_York")).date()
        model_p = prediction["home_win"]
        market_p = None
        if home_ml is not None:
            hi, ai = implied_odds(home_ml), implied_odds(away_ml)
            market_p = hi / (hi + ai)
        for period in (("Season", season_id, model), ("Night", day.isoformat(), model)):
            periods[period].append((model_p, market_p, int(hf > af) if graded else None))
        games.append(dict(start_utc=start, season_id=season_id, game_id=gid, day=day, model_p=model_p, market_p=market_p, home_ml=home_ml,
                          away_ml=away_ml, book=book, observed=observed, away=away, home=home, model=model, recorded=recorded,
            away_mean=away_mean, home_mean=home_mean, graded=graded, superseded=bool(played and not graded),
            away_reg=ar, home_reg=hr, away_final=af, home_final=hf))
    summaries = []
    for (kind, label, version), observations in sorted(periods.items(), reverse=True):
        matched = [(p,q,y) for p,q,y in observations if q is not None and y is not None]
        count = len(matched)
        summary = dict(kind=kind, label=label, model=version, n=count, total=len(observations))
        if count:
            for index, name in enumerate(("model", "market")):
                summary[name + "_hits"] = sum((row[index] >= .5) == row[2] for row in matched)
                summary[name + "_brier"] = sum((row[index] - row[2])**2 for row in matched) / count
        summaries.append(summary)
    return dict(summaries=summaries, games=games, seasons=seasons, graded=len(errors),
                mae=sum(errors)/len(errors) if errors else None)


def import_history(path):
    """Copy the local archive into the configured store. Existing predictions win."""
    with closing(sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)) as source, open_store() as execute:
        columns = "game_id,start_utc,home,away,neutral,model,season,recorded,source_time,prediction"
        for row in source.execute("SELECT " + columns + " FROM matchup_forecasts"):
            execute("INSERT INTO matchup_forecasts (" + columns + ") VALUES (?,?,?,?,?,?,?,?,?,?) ON CONFLICT DO NOTHING", row)
        if source.execute("SELECT 1 FROM sqlite_master WHERE name='matchup_results'").fetchone():
            for row in source.execute("SELECT game_id,start_utc,home,away,neutral,home_reg,away_reg,home_final,away_final,source_time FROM matchup_results"):
                execute("INSERT INTO matchup_results VALUES (?,?,?,?,?,?,?,?,?,?) ON CONFLICT DO NOTHING", row)
        if source.execute("SELECT 1 FROM sqlite_master WHERE name='matchup_moneylines'").fetchone():
            for row in source.execute("SELECT game_id,start_utc,home,away,neutral,home_ml,away_ml,event_id,book,observed FROM matchup_moneylines"):
                execute("INSERT INTO matchup_moneylines VALUES (?,?,?,?,?,?,?,?,?,?) ON CONFLICT DO NOTHING", row)

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Import a PowerRankings forecast archive")
    parser.add_argument("sqlite_file")
    if not (os.environ.get("MATCHUP_DATABASE_URL") or os.environ.get("DATABASE_URL")):
        parser.error("Configure the destination PostgreSQL connection first.")
    import_history(parser.parse_args().sqlite_file)
