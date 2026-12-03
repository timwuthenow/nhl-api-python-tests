"""Run the Aityx tie-breaker once a saved fixture has three split pregame picks."""
from datetime import datetime, timezone
import json
import math
import logging

import requests
from forecast_store import open_store
from matchup_usage import lock_budget, reserve_locked


def execute(row, key):
    if not row.get("split_picks") or row["superseded"] or row["graded"]:
        raise ValueError("Select a current pregame 2–1 split.")
    identity = (row["game_id"], row["recorded"], row["observed"])
    start = datetime.fromisoformat(row["start_utc"].replace("Z", "+00:00"))
    state = dict(baseline=row["model_p"], goalie=row["goalie"]["candidate"]["home_win"], market=row["market_p"])
    decision = dict(name="Split winner tie-break v1", inputs={
        k:dict(type="number", desc=f"{k} pregame home win probability") for k in state
    }, decisions={
        "home_win":dict(type="number", expr="(baseline + goalie + 2 * market) / 4"),
        "pick_home":dict(type="number", expr="if home_win >= 0.5 then 1 else 0")
    })
    body = dict(state=state, decision=decision)
    with open_store() as db:
        lock_budget(db)
        claimed = datetime.now(timezone.utc)
        if claimed >= start:
            raise ValueError("Pregame window has closed.")
        from matchup_challenger import save_challenger
        save_challenger(db, identity, state, start)
        added = db("INSERT INTO split_tiebreak_v1 VALUES (?,?,?,?,?,?,?) ON CONFLICT DO NOTHING",
                   (*identity,json.dumps(body),None,claimed.isoformat(),None)).rowcount
        if not added:
            # One bounded retry after a failed request or interrupted worker.
            # A saved or late receipt, or a claimed retry, cannot be submitted again.
            from datetime import timedelta
            cutoff = (claimed - timedelta(minutes=5)).isoformat()
            retry = db("""UPDATE split_tiebreak_v1 SET response=?, captured=?
                         WHERE game_id=? AND recorded=? AND observed=? AND response IS NULL
                         AND (captured IS NULL OR captured < ?)""",
                       ('{"status":"retry reserved"}',claimed.isoformat(),*identity,cutoff)).rowcount
            if not retry:
                return
        reserve_locked(db, 1)
    if datetime.now(timezone.utc) >= start:
        return
    response = requests.post("https://api.aityx.ai/v1/systemone", json=body,
                             headers={"Authorization":"Bearer "+key}, timeout=(5,30), allow_redirects=False)
    captured = datetime.now(timezone.utc)
    response.raise_for_status()
    if key in response.text:
        raise ValueError("Invalid provider response.")
    data = response.json()
    expected = (state["baseline"] + state["goalie"] + 2*state["market"])/4
    p = data["answers"]["home_win"]["number"]
    choice = data["answers"]["pick_home"]["number"]
    trace = data["receipt"]["decisions"]
    if (data.get("decision_error") or not math.isclose(p,expected, abs_tol=1e-10)
            or choice != int(expected >= .5) or trace["home_win"]["value"] != p
            or trace["pick_home"]["value"] != choice):
        raise ValueError("Inconsistent decision receipt.")
    with open_store() as db:
        db("""UPDATE split_tiebreak_v1 SET response=?,captured=?,home_p=?
              WHERE game_id=? AND recorded=? AND observed=?""",
           (response.text,captured.isoformat(),p if captured < start else None,*identity))


def capture_splits(snapshot, records, key):
    from forecast_store import history_report
    from matchup_forecasts import fixture_key, EASTERN
    now = datetime.now(timezone.utc)
    today = now.astimezone(EASTERN).date().isoformat()
    eligible = set()
    for game in snapshot["games"]:
        if (game["gameDate"] != today or game.get("gameState") not in ("FUT", "PRE") or
                game.get("gameScheduleState", "OK") != "OK" or not game.get("startTimeUTC")):
            continue
        fixture = fixture_key(game)
        if fixture in records and now < datetime.fromisoformat(fixture[1].replace("Z", "+00:00")):
            eligible.add((game["id"],records[fixture][0]))
    if not eligible:
        return
    for split in history_report(season=snapshot["season"])["split_picks"]["rows"]:
        row = split["game"]
        if (row["tiebreak"] and row.get("heavy_p") is not None) or (row["game_id"], row["recorded"]) not in eligible:
            continue
        try:
            execute(row, key)
        except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
            logging.warning("Tie-break unavailable for game %s (%s)", row["game_id"], type(exc).__name__)
