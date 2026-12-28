"""Frozen December 3 ranking experiment, refreshed by the forecast scheduler."""
import csv
import io
import json
import logging
import math
from collections import defaultdict
from datetime import datetime, timezone
from functools import lru_cache

import requests

from forecast_store import open_store
from matchup_forecasts import EASTERN, fixture_key
from matchup_market import SCOREBOARD, ESPN_CODES, instant
from matchup_rank_cadence import SOURCE
from matchup_rank_workshop import FIELDS, ROOT, counts, daily_features, picks, score
from ranking_metrics import ObservedMetrics

FROZEN = (15, 20, 25, 10, 10, 20)
CHALLENGER = (15, 15, 30, 10, 10, 20)
QUALITY = (15, 20, 15, 10, 10, 30)
RETURN_WEIGHTS = (15, 20, 15, 5, 10, 35)
PROMOTED_WEIGHTS = (25, 20, 5, 5, 10, 35)
PROMOTION_DAY = "2026-12-11"

def active_return_weights(day):
    return PROMOTED_WEIGHTS if day >= PROMOTION_DAY else RETURN_WEIGHTS


FIRST_DAY = "2026-12-03"
MP_SOURCE = "https://moneypuck.com/moneypuck/playerData/careers/gameByGame/all_teams.csv"


def restore_opening_slate():
    """Import December 3 pregame sports records when a new deployment starts."""
    archive = json.loads((ROOT/"pregame-locks-2026-12-03.json").read_text())
    with open_store() as db:
        for name in ("matchup_forecasts", "matchup_moneylines", "rank_trial_picks",
                     "rank_quality_picks", "rank_trial_lines", "rank_return_picks"):
            for row in archive[name]:
                if name == "rank_trial_picks":
                    db("""INSERT INTO rank_trial_picks (game_id,recorded,captured,evidence)
                          VALUES (?,?,?,?) ON CONFLICT DO NOTHING""", row[:4])
                    continue
                placeholders = ",".join("?" for _ in row)
                db(f"INSERT INTO {name} VALUES ({placeholders}) ON CONFLICT DO NOTHING", row)


def restore_public_history():
    """Recover the public ledger at display precision on fresh Railway instances."""
    archive = json.loads((ROOT / "forecast-history-dec10-27.json").read_text())
    with open_store() as db:
        existing = {row[0] for row in db("SELECT DISTINCT game_id FROM matchup_forecasts")}
        for game in archive["games"]:
            gid = game["id"]
            if gid in existing:
                continue
            start, home, away = game["start"], game["home"], game["away"]
            saved = game["saved"]
            fixture = (gid, start, home, away, game["neutral"])
            confidence = game["confidence"] / 100
            prediction = dict(home_rate=game["home_rate"], away_rate=game["away_rate"],
                              home_win=confidence if game["pick"] == home else 1 - confidence)
            db("""INSERT INTO matchup_forecasts VALUES (?,?,?,?,?,?,?,?,?,?)
                  ON CONFLICT DO NOTHING""",
               (*fixture, "goal-rate-v1 (archived)", "20262027", saved,
                archive["as_of"], json.dumps(prediction)))
            if "result" in game:
                db("INSERT INTO matchup_results VALUES (?,?,?,?,?,?,?,?,?,?) ON CONFLICT DO NOTHING",
                   (*fixture, *game["result"], archive["as_of"]))
            trial = game.get("trial")
            if trial:
                identity = (gid, saved, trial["captured"])
                db("""INSERT INTO rank_trial_picks (game_id,recorded,captured,evidence)
                      VALUES (?,?,?,?) ON CONFLICT DO NOTHING""",
                   (*identity, json.dumps(trial["evidence"])))
                day = instant(start).astimezone(EASTERN).date().isoformat()
                for table, pick, weights in (("rank_return_picks", trial["leader"], active_return_weights(day)),
                                             ("rank_quality_picks", trial["quality"], QUALITY)):
                    db(f"INSERT INTO {table} VALUES (?,?,?,?,?) ON CONFLICT DO NOTHING",
                       (*identity, pick, json.dumps(dict(weights=weights, source="Published forecast history"))))


@lru_cache(maxsize=1)
def trials():
    rows = []
    for i in range(6):
        for j in range(6):
            if i == j:
                continue
            w = list(FROZEN)
            w[i] -= 5
            w[j] += 5
            rows.append((f"{FIELDS[i]} → {FIELDS[j]}".replace("_", " "), tuple(w)))
    results = []
    for name,w in [("Frozen weights", FROZEN), *rows]:
        replay = picks(w)
        results.append(dict(name=name, weights=w, early=counts(replay, True), late=counts(replay, False)))
    return results


def stats_report(report, day):
    rows = {}
    start = 0
    while True:
        response = requests.get("https://api.nhle.com/stats/rest/en/team/" + report, params={
            "isGame": "true", "isAggregate": "false", "limit": 100, "start": start,
            "sort": '[{"property":"gameId","direction":"ASC"},{"property":"teamId","direction":"ASC"}]',
            "cayenneExp": "gameTypeId=2 and seasonId<=20262027 and seasonId>=20262027",
        }, timeout=25)
        response.raise_for_status()
        page = response.json()
        for row in page["data"]:
            if FIRST_DAY <= row["gameDate"] < day:
                rows[row["gameId"], row["teamId"]] = row
        start += len(page["data"])
        if start >= page["total"]:
            return rows
        if not page["data"]:
            raise ValueError("Incomplete NHL special-teams report")


def morning_table(games, day):
    with open_store() as db:
        saved = db("SELECT teams FROM rank_trial_days WHERE day=?", (day,)).fetchone()
    if saved:
        return json.loads(saved[0])
    source = json.loads(SOURCE.read_text())
    xg = json.loads((ROOT/"moneypuck-5v5-xg-2026-12-02.json").read_text())
    observed = ObservedMetrics()
    extra = [g for g in games if FIRST_DAY <= g["gameDate"] < day and g.get("gameType")==2
             and g.get("gameState") in ("OFF","FINAL")]
    if extra:
        pp, pk = (stats_report(report, day) for report in ("powerplay","penaltykill"))
        needed = {str(g["id"]):g for g in extra}
        with requests.get(MP_SOURCE, stream=True, timeout=(8,90)) as response:
            response.raise_for_status()
            response.raw.decode_content = True
            for r in csv.DictReader(io.TextIOWrapper(response.raw, encoding="utf8")):
                gid = r["gameId"]
                if gid in needed and r["situation"]=="5on5":
                    g = needed[gid]
                    team = g["homeTeam" if r["home_or_away"]=="HOME" else "awayTeam"]["abbrev"]
                    if ESPN_CODES.get(r["team"],r["team"]) != team or r["gameDate"] != g["gameDate"].replace("-",""):
                        raise ValueError("MoneyPuck fixture mismatch")
                    xg.setdefault(gid,{})[team] = [float(r["xGoalsFor"]),float(r["xGoalsAgainst"])]
        for g in extra:
            stats = {}
            for side in ("awayTeam","homeTeam"):
                t = g[side]
                key = (g["id"], t["id"])
                a,b = pp[key],pk[key]
                stats[t["abbrev"]] = dict(points=a["points"],pp=a["ppOpportunities"],pk=b["timesShorthanded"],
                                           net_pp=a["ppNetGoals"],net_against=b["ppGoalsAgainst"]-b["shGoalsFor"])
            source.append(dict(g,stats=stats))
    history = defaultdict(list)
    for g in sorted(source, key=lambda g:(g["gameDate"],g["id"])):
        for t in g["stats"]:
            history[t].append(g)
        if "shots" in g:
            observed.games[g["id"]]=g["shots"]
    observed.prefetch([g["id"] for prior in history.values() for g in prior[-10:]])
    teams = daily_features(history, observed, xg)
    table = {}
    for label,w in (("frozen",FROZEN),("challenger",CHALLENGER)):
        scores = {t:round(score(parts,w),1) for t,(parts,_) in teams.items()}
        for rank,t in enumerate(sorted(scores,key=lambda t:(-scores[t],t)),1):
            entry = table.setdefault(t,dict(inputs=dict(zip(FIELDS,teams[t][0])),gp=len(history[t])))
            entry[label]=dict(score=scores[t],rank=rank)
    with open_store() as db:
        db("INSERT INTO rank_trial_days VALUES (?,?) ON CONFLICT DO NOTHING",(day,json.dumps(table)))
        return json.loads(db("SELECT teams FROM rank_trial_days WHERE day=?",(day,)).fetchone()[0])


def side(row, label):
    return row["home"] if row["teams"][row["home"]][label]["rank"] < row["teams"][row["away"]][label]["rank"] else row["away"]


def now():
    return datetime.now(timezone.utc)


def capture_lines(day, pending):
    with open_store() as db:
        saved = set(db("SELECT game_id,recorded FROM rank_trial_lines"))
    pending = {k:v for k,v in pending.items() if v not in saved}
    if not pending:
        return
    resp = requests.get(SCOREBOARD,params={"dates":day.replace("-","")},timeout=8)
    resp.raise_for_status()
    with open_store() as db:
        for event in resp.json()["events"]:
            for game in event.get("competitions",[]):
                if game["status"]["type"]["state"]!="pre":
                    continue
                t={c["homeAway"]:c["team"]["abbreviation"] for c in game["competitors"]}
                start=instant(game["date"])
                identity=pending.get((start,*[ESPN_CODES.get(t[s],t[s]) for s in ("home","away")]))
                if not identity:
                    continue
                for offer in game.get("odds") or []:
                    line = offer.get("overUnder")
                    stamp = now()
                    if offer["provider"]["name"]=="DraftKings" and isinstance(line,(int,float)) and 0<line<30 and stamp<start:
                        db("INSERT INTO rank_trial_lines VALUES (?,?,?,?) ON CONFLICT DO NOTHING",
                           (*identity,stamp.isoformat(),line))


def quality_table(table, weights=QUALITY):
    scores = {team: round(score([row["inputs"][f] for f in FIELDS], weights), 1)
              for team, row in table.items()}
    ordered = sorted(scores, key=lambda team: (-scores[team], team))
    return {team: dict(rank=rank, score=scores[team]) for rank, team in enumerate(ordered, 1)}


@lru_cache(maxsize=1)
def quality_replay():
    rows = []
    for baseline, trial, leader in zip(picks(FROZEN), picks(QUALITY), picks(RETURN_WEIGHTS)):
        g = trial["game"]
        market = g["home"] if g["market_p"] >= .5 else g["away"]
        rows.append(dict(game=g, frozen=baseline["rank"], quality=trial["rank"], leader=leader["rank"], market=market))
    return rows


def quality_summary(team, season):
    rows = [r for r in quality_replay() if (not team or team in (r["game"]["home"],r["game"]["away"]))
            and season in ("", "20262027")]
    totals = []
    for key in ("frozen", "quality", "leader", "market"):
        hits = 0
        net = 0.
        for r in rows:
            g = r["game"]
            if r[key] != g["winner"]:
                net -= 10
                continue
            hits += 1
            price = g["odds"][1 if r[key] == g["home"] else 0]
            net += price / 10 if price > 0 else 1000 / -price
        totals.append(dict(label=key, games=len(rows), hits=hits, net=net))
    return totals, [r for r in rows if r["quality"] != r["frozen"]]


def capture(snapshot, records):
    day=now().astimezone(EASTERN).date().isoformat()
    if snapshot["season"]!="20262027" or day<FIRST_DAY:
        return
    games=[g for g in snapshot["games"] if g.get("gameType")==2 and g["gameDate"]==day
           and g.get("gameState") in ("FUT","PRE") and g.get("gameScheduleState","OK")=="OK"
           and fixture_key(g) in records and now()<instant(g["startTimeUTC"])]
    if not games:
        return
    targets={}
    for g in games:
        gid,start,home,away,*_=fixture_key(g)
        targets[instant(start),home,away]=(gid,records[fixture_key(g)][0])
    try:
        capture_lines(day,targets)
    except (requests.RequestException,KeyError,ValueError) as exc:
        logging.warning("Rank trial totals unavailable (%s)",type(exc).__name__)
    table=morning_table(snapshot["games"],day)
    quality = quality_table(table)
    active_weights = active_return_weights(day)
    leader = quality_table(table, active_weights)
    for (start,home,away),identity in targets.items():
        stamp=now()
        if stamp>=start or min(table[home]["gp"],table[away]["gp"])<10:
            continue
        row=dict(home=home,away=away,teams={t:table[t] for t in (home,away)},weights=dict(frozen=FROZEN,challenger=CHALLENGER))
        with open_store() as db:
            quality_pick = home if quality[home]["rank"] < quality[away]["rank"] else away
            evidence = dict(weights=QUALITY, teams={t:quality[t] for t in (home,away)})
            if now() < start:
                leader_pick = home if leader[home]["rank"] < leader[away]["rank"] else away
                proof = dict(weights=active_weights, teams={t:leader[t] for t in (home,away)})
                db("INSERT INTO rank_return_picks VALUES (?,?,?,?,?) ON CONFLICT DO NOTHING",
                   (*identity,stamp.isoformat(),leader_pick,json.dumps(proof)))
                db("INSERT INTO rank_quality_picks VALUES (?,?,?,?,?) ON CONFLICT DO NOTHING",
                   (*identity,stamp.isoformat(),quality_pick,json.dumps(evidence)))
            db("INSERT INTO rank_trial_picks (game_id,recorded,captured,evidence) VALUES (?,?,?,?) ON CONFLICT DO NOTHING",
               (*identity,stamp.isoformat(),json.dumps(row)))


def total_result(projected, line, actual):
    if actual is None:
        return "Pending"
    if actual == line:
        return "Push"
    if math.isclose(projected,line,abs_tol=1e-9):
        return "Pass"
    return "Hit" if (actual>line)==(projected>line) else "Miss"


def total_summary(rows):
    graded=[r for r in rows if r["actual"] is not None]
    hits=sum(r["result"]=="Hit" for r in graded)
    misses=sum(r["result"]=="Miss" for r in graded)
    return dict(n=len(graded),hits=hits,misses=misses,pushes=sum(r["result"]=="Push" for r in graded),
                passes=sum(r["result"]=="Pass" for r in graded),
                mae=sum(abs(r["projected"]-r["actual"]) for r in graded)/len(graded) if graded else None,
                book_mae=sum(abs(r["line"]-r["actual"]) for r in graded)/len(graded) if graded else None)


def history(games, team="", season=""):
    with open_store() as db:
        picks_by_id={(gid,stamp):(json.loads(e),c) for gid,stamp,e,c in
                     db("SELECT game_id,recorded,evidence,captured FROM rank_trial_picks")}
        leaders={(gid,stamp):(pick,captured) for gid,stamp,pick,captured in db("SELECT game_id,recorded,pick,captured FROM rank_return_picks")}
        quality={(gid,stamp):pick for gid,stamp,pick in db("SELECT game_id,recorded,pick FROM rank_quality_picks")}
        lines={(gid,stamp):line for gid,stamp,line in db("SELECT game_id,recorded,line FROM rank_trial_lines")}
    live=[]
    forward_totals=[]
    for g in games:
        identity=(g["game_id"],g["recorded"])
        if g["superseded"]:
            continue
        actual=g["home_final"]+g["away_final"] if g["graded"] else None
        if identity in lines:
            from matchup_model import win_probabilities
            projected=g["home_mean"]+g["away_mean"]+win_probabilities(g["home_mean"],g["away_mean"])[2]
            line=lines[identity]
            forward_totals.append(dict(day=g["day"],home=g["home"],away=g["away"],line=line,projected=projected,
                                       actual=actual,result=total_result(projected,line,actual)))
        if identity in picks_by_id:
            row,stamp=picks_by_id[identity]
            winner=(g["home"] if g["home_final"]>g["away_final"] else g["away"]) if g["graded"] else None
            leader, locked = leaders.get(identity,(None,None))
            price = (g["home_ml"] if leader==g["home"] else g["away_ml"]) if leader else None
            profit = None
            if winner and price:
                profit = (price/10 if price>0 else 1000/-price) if leader==winner else -10
            live.append(dict(game=g,leader=leader,locked=locked,price=price,profit=profit,quality=quality.get(identity),frozen=side(row,"frozen"),challenger=side(row,"challenger"),
                             winner=winner,evidence=row,stamp=stamp))
    totals=json.loads((ROOT/"rank-trial-market-totals.json").read_text())
    totals=[dict(r,result=total_result(r["projected"],r["line"],r["actual"])) for r in totals
            if (not team or team in (r["away"],r["home"])) and season in ("","20262027")]
    splits=[r for r in live if r["frozen"]!=r["challenger"] and r["winner"]]
    grades=[r for r in live if r["winner"]]
    quality_totals, quality_changes = quality_summary(team, season)
    quality_graded = [r for r in grades if r["quality"]]
    settled = [r["profit"] for r in live if r["profit"] is not None]
    return dict(leader_net=sum(settled), leader_settled=len(settled),quality_totals=quality_totals,quality_changes=quality_changes,quality_graded=len(quality_graded),
                quality_hits=sum(r["winner"]==r["quality"] for r in quality_graded),live=live,graded=len(grades),splits=len(splits),
                hits=[sum(r[k]==r["winner"] for r in grades) for k in ("frozen","challenger")],
                split_hits=[sum(r[k]==r["winner"] for r in splits) for k in ("frozen","challenger")],
                trials=trials(),challenger=CHALLENGER,totals=total_summary(totals),observations=totals,forward=forward_totals,
                forward_summary=total_summary(forward_totals),
                misses=sorted(totals,key=lambda r:abs(r["actual"]-r["projected"]),reverse=True)[:10])
