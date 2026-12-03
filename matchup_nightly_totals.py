"""Freeze published v4 decisions before each fixture starts and grade regulation totals."""
import json
import logging
import math
from datetime import datetime, timezone

import requests

from forecast_store import open_store
from matchup_forecasts import EASTERN, fixture_key
from matchup_second_look import publication
from matchup_usage import lock_budget, reserve_locked
from matchup_workshop import compile_rule, preview

VERSION = 4


def now():
    return datetime.now(timezone.utc)


def verified(response, total):
    answers = response["answers"]
    decisions = response["receipt"]["decisions"]
    flag = int(total >= 6.5)
    if (response.get("decision_error") or answers["flag"]["number"] != flag or
            decisions["flag"]["value"] != flag or
            not all(math.isclose(v, total, rel_tol=0, abs_tol=1e-8) for v in
                    (answers["metric_value"]["number"], decisions["metric_value"]["value"]))):
        raise ValueError("Inconsistent v4 execution")
    return flag


def capture(snapshot, records, key=None):
    policy = publication()
    artifact = policy["drafts"].get(VERSION)
    if (policy["version"] != VERSION or not artifact or
            artifact["definition"] != compile_rule("total_gte", 6.5)[1]):
        return
    for game in snapshot["games"]:
        if (game["gameDate"] != now().astimezone(EASTERN).date().isoformat() or
                game.get("gameState") not in ("PRE", "FUT") or game.get("gameScheduleState", "OK") != "OK"
                or not game.get("startTimeUTC")):
            continue
        fixture = fixture_key(game)
        start = datetime.fromisoformat(fixture[1].replace("Z", "+00:00"))
        if fixture not in records or now() >= start:
            continue
        recorded, prediction = records[fixture]
        identity = (VERSION, game["id"], recorded)
        body = preview(dict(home_mean=prediction["home_rate"], away_mean=prediction["away_rate"]), artifact)["payload"]
        payload = json.dumps(body, sort_keys=True)
        total = sum(body["state"].values())
        try:
            with open_store() as db:
                lock_budget(db)
                active = db("SELECT version FROM second_look_publications ORDER BY revision DESC LIMIT 1").fetchone()
                if not active or active[0] != VERSION or now() >= start:
                    continue
                prior = db("SELECT status,attempts,captured FROM nightly_totals WHERE version=? AND game_id=? AND recorded=?", identity).fetchone()
                if prior:
                    abandoned = (prior[0] == "Pending" and
                                 (now()-datetime.fromisoformat(prior[2])).total_seconds() > 300)
                    if prior[1] >= 2 or (prior[0] != "Failed" and not abandoned):
                        continue
                receipt = db("SELECT response_body FROM second_look_executions WHERE version=? AND game_id=? AND recorded=? AND request_body=?",
                             (*identity,payload)).fetchone()
                if not receipt and not key:
                    continue
                if not receipt:
                    reserve_locked(db, 1)
                stamp = now()
                if stamp >= start:
                    continue
                flag = verified(json.loads(receipt[0]), total) if receipt else None
                db("""INSERT INTO nightly_totals VALUES (?,?,?,?,?,?,?,?)
                      ON CONFLICT(version,game_id,recorded) DO UPDATE SET captured=excluded.captured,
                      status=excluded.status,flag=excluded.flag,attempts=excluded.attempts""",
                   (*identity, stamp.isoformat(), "Saved" if receipt else "Pending", total, flag,
                    (prior[1] if prior else 0) + int(not receipt)))
            if receipt:
                continue
            try:
                if now() >= start:
                    raise TimeoutError()
                response = requests.post("https://api.aityx.ai/v1/systemone", json=body,
                                         headers={"Authorization":"Bearer "+key}, timeout=(5,25), allow_redirects=False)
                response.raise_for_status()
                if key in response.text:
                    raise ValueError("Invalid response")
                flag = verified(response.json(), total)
                stamp = now()
                status = "Saved" if stamp < start else "Late"
                with open_store() as db:
                    db("INSERT INTO second_look_executions VALUES (?,?,?,?,?) ON CONFLICT DO NOTHING",
                       (*identity,payload,response.text))
                    db("UPDATE nightly_totals SET captured=?,status=?,flag=? WHERE version=? AND game_id=? AND recorded=?",
                       (stamp.isoformat(),status,flag,*identity))
            except (TimeoutError, requests.RequestException, ValueError, KeyError, TypeError):
                with open_store() as db:
                    db("UPDATE nightly_totals SET status='Failed' WHERE version=? AND game_id=? AND recorded=?",identity)
        except (ValueError, KeyError, TypeError) as exc:
            logging.warning("v4 capture for game %s deferred (%s)", game["id"], type(exc).__name__)


def history(games):
    with open_store() as db:
        captures = {(gid,recorded):(status,total,flag) for gid,recorded,status,total,flag in db(
            "SELECT game_id,recorded,status,total,flag FROM nightly_totals WHERE version=?", (VERSION,))}
    rows = []
    for game in games:
        capture = captures.get((game["game_id"],game["recorded"]))
        if not capture:
            continue
        status, total, flag = capture
        actual = game["home_reg"] + game["away_reg"] if game["graded"] else None
        eligible = status == "Saved" and not game["superseded"]
        rows.append(dict(game=game,total=total,flag=flag if eligible else None,actual=actual,
                         status="Fixture changed" if game["superseded"] else status,
                         correct=(bool(flag) == (actual >= 7)) if eligible and actual is not None else None))
    settled = [r for r in rows if r["correct"] is not None]
    return dict(rows=rows, graded=len(settled), correct=sum(r["correct"] for r in settled),
                flagged=sum(r["flag"] for r in settled), hits=sum(r["flag"] and r["correct"] for r in settled))
