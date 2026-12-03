"""Evaluate a versioned goalie policy on an already-frozen pregame forecast."""
from collections import defaultdict
from datetime import datetime, timezone
import json
import logging
import math
import os
from pathlib import Path
import unicodedata
from zoneinfo import ZoneInfo

import requests
from forecast_store import open_store
from matchup_model import win_probabilities

ROOT = Path(__file__).resolve().parent
EASTERN = ZoneInfo("America/New_York")
VERSION = "goalie-aware-v1"
REASONS = ("Adjusted", "Likely starter only", "Starter unknown", "Complete matched stats unavailable", "Fewer than 150 prior shots")
STATS_URL = "https://api.nhle.com/stats/rest/en/goalie/summary"


def prior_stats(season, day):
    rows = []
    params = dict(isGame="true", isAggregate="false", limit=100,
                  sort=json.dumps([{"property":p,"direction":"ASC"} for p in ("gameId","playerId")]),
                  cayenneExp=f"seasonId={int(season)} and gameTypeId=2 and gameDate<'{day}'")
    while True:
        response = requests.get(STATS_URL, params={**params, "start":len(rows)}, timeout=15)
        response.raise_for_status()
        page = response.json()
        rows.extend(page["data"])
        if len(rows) == page["total"]:
            break
        if not page["data"] or len(rows) > page["total"]:
            raise ValueError("Incomplete NHL goalie stats")
    if len({(r["gameId"],r["playerId"]) for r in rows}) != len(rows) or any(r["gameDate"] >= day for r in rows):
        raise ValueError("Inconsistent NHL game log")
    return rows


def normal(name):
    return "".join(c for c in unicodedata.normalize("NFKD", name).lower() if c.isalpha())


def goalie_evidence(team, starter, logs):
    rows = [r for r in logs if r["teamAbbrev"] == team]
    candidates = {r["playerId"] for r in rows if normal(r["lastName"]) == normal(starter.get("name",""))
                  or r["playerId"] == starter.get("player_id")}
    evidence = dict(**starter, shots=0, available=0, delta=0.)
    if len(candidates) != 1:
        return evidence
    pid = candidates.pop()
    own = [r for r in rows if r["playerId"] == pid]
    shots = sum(r["shotsAgainst"] for r in own)
    team_shots = sum(r["shotsAgainst"] for r in rows)
    seconds = sum(r["timeOnIce"] for r in rows)
    if not shots or not seconds or not team_shots:
        return evidence
    team_sv = sum(r["saves"] for r in rows)/team_shots
    saves = sum(r["saves"] for r in own)
    starter_sv = (saves + 300*team_sv)/(shots+300)
    workload = team_shots*3600/seconds
    return dict(**{**evidence, "shots":shots,"available":1,"delta":(team_sv-starter_sv)*workload},
                nhl_id=pid, nhl_name=own[0]["goalieFullName"], saves=saves, team_sv=team_sv,
                team_shots=team_shots, team_seconds=seconds, smoothed_sv=starter_sv, shots_per_60=workload)


def starters_for(game, supplied):
    teams = [game[side+"Team"]["abbrev"] for side in ("home","away")]
    if supplied and all(team in supplied["teams"] for team in teams):
        return supplied["source"], [supplied["teams"][team] for team in teams]
    url = f"https://api-web.nhle.com/v1/gamecenter/{game['id']}/boxscore"
    r = requests.get(url, timeout=10)
    r.raise_for_status()
    box = r.json()
    if box.get("gameState") not in ("FUT","PRE") or box.get("startTimeUTC") != game["startTimeUTC"]:
        raise ValueError("NHL fixture changed or started")
    starters = []
    for side in ("homeTeam","awayTeam"):
        players = box.get("playerByGameStats",{}).get(side,{}).get("goalies",[])
        confirmed = [p for p in players if p.get("starter") is True]
        if len(confirmed) == 1:
            p = confirmed[0]
            starters.append(dict(name=p["name"]["default"],player_id=p["playerId"],status="confirmed"))
        else:
            starters.append(dict(name="Unknown",status="unknown"))
    return url, starters


def run_slate(snapshot, records, key, *, immediate=False):
    now = datetime.now(timezone.utc)
    day = now.astimezone(EASTERN).date().isoformat()
    path = Path(os.getenv("GOALIE_STARTERS_DIR", ROOT/"goalie_starters")) / (day+".json")
    supplied = json.loads(path.read_text()) if path.exists() else None
    if supplied and supplied["date"] != day:
        raise ValueError("Starter report date mismatch")
    policy = json.loads((ROOT/"decisions/goalie_aware_v1.json").read_text())
    games = {g["id"]:g for g in snapshot["games"] if g["gameDate"]==day and
             g.get("gameState") in ("FUT","PRE") and g.get("gameScheduleState","OK")=="OK"}
    logs = None
    stats_status = "Complete NHL game logs"
    for (gid,start,home,away,neutral,model),(recorded,base) in records.items():
        kickoff = datetime.fromisoformat(start.replace("Z","+00:00"))
        remaining = (kickoff-datetime.now(timezone.utc)).total_seconds()
        if gid not in games or remaining <= 0 or (not immediate and remaining > 3600):
            continue
        identity = (gid,recorded,VERSION)
        with open_store() as db:
            if db("SELECT 1 FROM goalie_runs WHERE game_id=? AND baseline_recorded=? AND version=?",identity).fetchone():
                continue
        try:
            game = games[gid]
            if (start,home,away,neutral) != (game["startTimeUTC"],game["homeTeam"]["abbrev"],
                                             game["awayTeam"]["abbrev"],int(bool(game.get("neutralSite")))):
                continue
            source, starters = starters_for(game, supplied)
            if not immediate and remaining > 1200 and any(s["status"] != "confirmed" for s in starters):
                continue  # Give late lineup confirmations another poll before freezing skips.
            if logs is None:
                try:
                    logs = prior_stats(snapshot["season"],day)
                except (requests.RequestException, KeyError, ValueError):
                    logs = []
                    stats_status = "NHL game logs unavailable at capture"
            sides = {side:goalie_evidence(team,st,logs) for side,team,st in zip(("home","away"),(home,away),starters)}
            state = {}
            for side,g in sides.items():
                for field in ("status","shots","available","delta"):
                    state[side+"_"+field] = g[field]
                state[side+"_base"] = base[side+"_rate"]
            body = dict(decision=policy,state=state)
            evidence = dict(sides=sides,source=source,stats_source=STATS_URL,stats_before=day,stats_status=stats_status,request=body)
            stamp=datetime.now(timezone.utc)
            if stamp >= kickoff:
                continue
            with open_store() as db:
                from matchup_usage import lock_budget, reserve_locked
                lock_budget(db)
                added=db("INSERT INTO goalie_runs VALUES (?,?,?,?,?,?,?,?) ON CONFLICT DO NOTHING",
                         (*identity,stamp.isoformat(),"Pending",json.dumps(evidence),None,None)).rowcount
                if added:
                    reserve_locked(db, 1)
            if not added:
                continue
            raw = None
            candidate = None
            try:
                r=requests.post("https://api.aityx.ai/v1/systemone",headers={"Authorization":"Bearer "+key},
                                json=body,timeout=(5,25),allow_redirects=False)
                if key in r.text:
                    raise ValueError("Response contains credential material")
                raw=r.text
                r.raise_for_status()
                result=r.json()
                if result.get("decision_error") or not result.get("receipt",{}).get("decisions"):
                    raise ValueError("Decision did not execute")
                values={name:result["answers"][name]["number"] for name in policy["decisions"]}
                if not all(type(v) in (int, float) and math.isfinite(v) for v in values.values()):
                    raise ValueError("Invalid decision answer")
                for side in sides:
                    code=values[side+"_reason"]
                    opponent = "away" if side == "home" else "home"
                    expected_goals = max(0, state[side+"_base"] + values[opponent+"_effect"])
                    if not math.isclose(values[side+"_goals"], expected_goals, abs_tol=1e-6):
                        raise ValueError("Inconsistent goalie scoring output")
                    if code not in range(len(REASONS)) or abs(values[side+"_effect"])>.5 or values[side+"_goals"]<0:
                        raise ValueError("Invalid goalie policy output")
                candidate=dict(values,home_win=win_probabilities(values["home_goals"],values["away_goals"])[0])
                status="Saved" if datetime.now(timezone.utc)<kickoff else "Late"
            except (requests.RequestException,KeyError,ValueError,TypeError) as exc:
                status="Failed: "+type(exc).__name__
            with open_store() as db:
                db("UPDATE goalie_runs SET status=?,response=?,candidate=? WHERE game_id=? AND baseline_recorded=? AND version=?",
                   (status,raw,json.dumps(candidate) if candidate else None,*identity))
            logging.info("Goalie comparison %s @ %s: %s",away,home,status)
        except (requests.RequestException,KeyError,ValueError,TypeError) as exc:
            logging.warning("Goalie inputs unavailable for %s: %s",gid,type(exc).__name__)


def attach_comparisons(games, runs):
    grouped = defaultdict(list)
    for row in games:
        run = runs.get((row["game_id"],row["recorded"]))
        row["goalie"] = None
        if run:
            status,evidence,candidate = run
            evidence=json.loads(evidence)
            candidate=json.loads(candidate) if candidate and status=="Saved" else None
            details=[]
            for side in ("away","home"):
                goalie=evidence["sides"][side]
                reason=REASONS[int(candidate[side+"_reason"])] if candidate else status
                details.append(dict(team=row[side], name=goalie["name"], status=goalie["status"],
                                    reason=reason, shots=goalie["shots"], likelihood=goalie.get("likelihood_pct"), effect=candidate[side+"_effect"] if candidate else None))
            row["goalie"]=dict(candidate=candidate,details=details,source=evidence["source"],status=status)
        grouped[row["season_id"]].append(row)
    summary=[]
    for season, rows in grouped.items():
        pair=[r for r in rows if r["graded"] and r["goalie"] and r["goalie"]["candidate"]]
        saved = [r for r in rows if r["goalie"] and r["goalie"]["candidate"] and not r["superseded"]]
        stats=dict(season=season, total=len(rows), n=len(pair), saved=len(saved),
                   changed=sum(any(g["effect"] for g in r["goalie"]["details"]) for r in saved))
        for name in ("baseline","candidate"):
            error=brier=hits=0
            for r in pair:
                c=r["goalie"]["candidate"]
                h,a,p=(r["home_mean"],r["away_mean"],r["model_p"]) if name=="baseline" else (c["home_goals"],c["away_goals"],c["home_win"])
                y=int(r["home_final"]>r["away_final"])
                error+=(abs(h-r["home_reg"])+abs(a-r["away_reg"]))/2
                hits+=int((p>=.5)==y)
                brier+=(p-y)**2
            if pair:
                stats[name]=dict(mae=error/len(pair),hits=hits,brier=brier/len(pair))
        summary.append(stats)
    return summary
