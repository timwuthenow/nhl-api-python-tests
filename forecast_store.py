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
        execute("""CREATE TABLE IF NOT EXISTS matchup_reviews (
            run_id TEXT PRIMARY KEY, game_id INTEGER, recorded TEXT, observed TEXT, classification TEXT,
            evidence TEXT, receipt TEXT, executed TEXT, policy TEXT)""")
        execute("""CREATE TABLE IF NOT EXISTS matchup_question_calls (
            review_id TEXT PRIMARY KEY, endpoint TEXT, executed TEXT,
            request_body TEXT, http_status INTEGER, response_body TEXT)""")
        execute("""CREATE TABLE IF NOT EXISTS matchup_scenario_runs (
            review_id TEXT, executed TEXT, mode TEXT, request_body TEXT,
            http_status INTEGER, response_body TEXT, PRIMARY KEY(review_id,executed))""")
        execute("""CREATE TABLE IF NOT EXISTS goalie_runs (
            game_id INTEGER, baseline_recorded TEXT, version TEXT, captured TEXT, status TEXT,
            evidence TEXT, response TEXT, candidate TEXT, PRIMARY KEY(game_id,baseline_recorded,version))""")
        execute("""CREATE TABLE IF NOT EXISTS matchup_prompt_runs (
            batch TEXT, game_id INTEGER, baseline_recorded TEXT, submitted TEXT, body TEXT,
            status TEXT, response TEXT, candidate TEXT, PRIMARY KEY(batch,game_id))""")
        execute("CREATE TABLE IF NOT EXISTS aityx_budget_lock (id INTEGER PRIMARY KEY)")
        execute("CREATE TABLE IF NOT EXISTS aityx_usage (reserved DOUBLE PRECISION NOT NULL, calls INTEGER NOT NULL)")
        execute("CREATE TABLE IF NOT EXISTS second_look_publications (revision INTEGER PRIMARY KEY, version INTEGER NOT NULL, changed TEXT NOT NULL)")
        execute("CREATE TABLE IF NOT EXISTS second_look_drafts (version INTEGER PRIMARY KEY, artifact TEXT NOT NULL)")
        execute("""CREATE TABLE IF NOT EXISTS second_look_executions (
            version INTEGER, game_id INTEGER, recorded TEXT, request_body TEXT, response_body TEXT,
            PRIMARY KEY(version,game_id,recorded,request_body))""")
        execute("""CREATE TABLE IF NOT EXISTS nightly_totals (
            version INTEGER, game_id INTEGER, recorded TEXT, captured TEXT, status TEXT,
            total DOUBLE PRECISION, flag INTEGER, attempts INTEGER,
            PRIMARY KEY(version,game_id,recorded))""")
        execute("""CREATE TABLE IF NOT EXISTS split_tiebreak_v1 (
            game_id INTEGER, recorded TEXT, observed TEXT, body TEXT, response TEXT,
            captured TEXT, home_p DOUBLE PRECISION, PRIMARY KEY(game_id,recorded,observed))""")
        execute("""CREATE TABLE IF NOT EXISTS split_heavy_v1 (
            game_id INTEGER, recorded TEXT, observed TEXT, captured TEXT, home_p DOUBLE PRECISION,
            PRIMARY KEY(game_id,recorded,observed))""")
        execute("""CREATE TABLE IF NOT EXISTS rank_trial_days (
            day TEXT PRIMARY KEY, teams TEXT NOT NULL)""")
        execute("""CREATE TABLE IF NOT EXISTS rank_trial_picks (
            game_id INTEGER, recorded TEXT, captured TEXT, evidence TEXT, receipt TEXT,
            attempts INTEGER DEFAULT 0, attempted TEXT, PRIMARY KEY(game_id,recorded))""")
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
        from matchup_goalies import VERSION, attach_comparisons
        goalie_runs = {(gid,stamp):(status,evidence,candidate) for gid,stamp,status,evidence,candidate in execute(
            "SELECT game_id,baseline_recorded,status,evidence,candidate FROM goalie_runs WHERE version=?",(VERSION,))}
        heavy = {(gid,stamp,observed):p for gid,stamp,observed,p in execute(
            "SELECT game_id,recorded,observed,home_p FROM split_heavy_v1")}
        tiebreaks = {(gid, stamp, observed): dict(p=p, body=json.loads(body), receipt=json.loads(raw)["receipt"])
                     for gid, stamp, observed, p, body, raw in execute(
                         "SELECT game_id,recorded,observed,home_p,body,response FROM split_tiebreak_v1 WHERE home_p IS NOT NULL")}
        reviews = {(gid, rec, obs): (classification, policy, executed)
                   for gid, rec, obs, classification, policy, executed in execute(
                       "SELECT game_id,recorded,observed,classification,policy,executed FROM matchup_reviews ORDER BY executed")}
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
        games.append(dict(start_utc=start, season_id=season_id, game_id=gid, heavy_p=heavy.get((gid, recorded, observed)), tiebreak=tiebreaks.get((gid, recorded, observed)), review=reviews.get((gid, recorded, observed)), day=day, model_p=model_p, market_p=market_p, home_ml=home_ml,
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
    from matchup_comparison import split_pick_history
    goalie_summary = attach_comparisons(games, goalie_runs)
    return dict(split_picks=split_pick_history(games), goalie_summary=goalie_summary, summaries=summaries, games=games, seasons=seasons, graded=len(errors),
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
        if source.execute("SELECT 1 FROM sqlite_master WHERE name='matchup_reviews'").fetchone():
            for row in source.execute("SELECT run_id,game_id,recorded,observed,classification,evidence,receipt,executed,policy FROM matchup_reviews"):
                execute("INSERT INTO matchup_reviews VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT DO NOTHING", row)
        if source.execute("SELECT 1 FROM sqlite_master WHERE name='matchup_question_calls'").fetchone():
            for row in source.execute("SELECT review_id,endpoint,executed,request_body,http_status,response_body FROM matchup_question_calls"):
                execute("INSERT INTO matchup_question_calls VALUES (?,?,?,?,?,?) ON CONFLICT DO NOTHING", row)
        if source.execute("SELECT 1 FROM sqlite_master WHERE name='matchup_scenario_runs'").fetchone():
            for row in source.execute("SELECT review_id,executed,mode,request_body,http_status,response_body FROM matchup_scenario_runs"):
                execute("INSERT INTO matchup_scenario_runs VALUES (?,?,?,?,?,?) ON CONFLICT DO NOTHING", row)
        if source.execute("SELECT 1 FROM sqlite_master WHERE name='goalie_runs'").fetchone():
            for row in source.execute("SELECT game_id,baseline_recorded,version,captured,status,evidence,response,candidate FROM goalie_runs"):
                execute("INSERT INTO goalie_runs VALUES (?,?,?,?,?,?,?,?) ON CONFLICT DO NOTHING",row)
        if source.execute("SELECT 1 FROM sqlite_master WHERE name='matchup_prompt_runs'").fetchone():
            for row in source.execute("SELECT batch,game_id,baseline_recorded,submitted,body,status,response,candidate FROM matchup_prompt_runs"):
                execute("INSERT INTO matchup_prompt_runs VALUES (?,?,?,?,?,?,?,?) ON CONFLICT DO NOTHING",row)

        # Version numbers are used in receipt URLs. Reject conflicting archives rather
        # than attaching an execution or publication to a different definition.
        for table, columns, primary in (
            ("second_look_drafts", "version,artifact", "version"),
            ("second_look_publications", "revision,version,changed", "revision"),
            ("second_look_executions", "version,game_id,recorded,request_body,response_body", None),
            ("split_heavy_v1", "game_id,recorded,observed,captured,home_p", None),
            ("split_tiebreak_v1", "game_id,recorded,observed,body,response,captured,home_p", None),
            ("nightly_totals", "version,game_id,recorded,captured,status,total,flag,attempts", None),
        ):
            if not source.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
                continue
            for row in source.execute(f"SELECT {columns} FROM {table}"):
                if primary:
                    existing = execute(f"SELECT {columns} FROM {table} WHERE {primary}=?", (row[0],)).fetchone()
                    if existing and tuple(existing) != row:
                        raise ValueError(f"Conflicting {table} archive at {primary} {row[0]}")
                placeholders = ",".join("?" for _ in row)
                execute(f"INSERT INTO {table} ({columns}) VALUES ({placeholders}) ON CONFLICT DO NOTHING", row)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Import a PowerRankings forecast archive")
    parser.add_argument("sqlite_file")
    if not (os.environ.get("MATCHUP_DATABASE_URL") or os.environ.get("DATABASE_URL")):
        parser.error("Configure the destination PostgreSQL connection first.")
    import_history(parser.parse_args().sqlite_file)
