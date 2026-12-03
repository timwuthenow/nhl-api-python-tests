"""Build the season comparison from a frozen NHL schedule and archived prices."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
import json
from pathlib import Path
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from matchup_forecasts import slate_report
from matchup_goalies import goalie_evidence, prior_stats
from matchup_market import SCOREBOARD, ESPN_CODES, instant
from matchup_model import CACHE, completed, implied_odds
from matchup_recap import ARCHIVED, goalie_replay

ARCHIVE = Path(__file__).parent / "decisions" / "replay-season-2026-12-02.json"


def fetch(url, **params):
    with requests.Session() as session:
        session.mount("https://", HTTPAdapter(max_retries=Retry(total=3, backoff_factor=.5,
                                                               status_forcelist=(429, 500, 502, 503, 504))))
        response = session.get(url, params=params, timeout=25)
        response.raise_for_status()
        return response.json()


def espn_fixtures(day):
    fixtures = {}
    for event in fetch(SCOREBOARD, dates=day.replace("-", ""), limit=100)["events"]:
        game = event["competitions"][0]
        teams = {c["homeAway"]:c["team"]["abbreviation"] for c in game["competitors"]}
        away, home = (ESPN_CODES.get(code, code) for code in (teams["away"],teams["home"]))
        fixtures[(away,home,instant(game["date"]))] = event["id"]
    return fixtures


def replay_game(row, fixtures, logs):
    game, base = row["game"], row["result"]
    gid, day = game["id"], game["gameDate"]
    away, home = base["away"], base["home"]
    item = dict(id=gid, day=day, away=away, home=home, model_p=base["home_win"], winner=row["winner"],
                prior_gp={s["team"]:s["gp"] for s in base["inputs"]})
    quote = ARCHIVED.get((gid,away,home))
    if not quote:
        eid = fixtures.get((away,home,instant(game["startTimeUTC"])))
        if not eid:
            return dict(item, skip="No matching ESPN fixture")
        url = f"https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/summary?event={eid}"
        for offer in fetch(url).get("pickcenter") or []:
            a = offer.get("awayTeamOdds", {}).get("moneyLine")
            h = offer.get("homeTeamOdds", {}).get("moneyLine")
            if offer.get("provider", {}).get("name") == "DraftKings" and a and h:
                quote = (int(a),int(h),url)
                break
        if not quote:
            return dict(item, skip="Missing paired archived moneyline")
    a,h,url = quote
    market = implied_odds(h)/(implied_odds(h)+implied_odds(a))
    boxurl = f"https://api-web.nhle.com/v1/gamecenter/{gid}/boxscore"
    box = fetch(boxurl)
    evidence = {}
    for side,team in (("away",away),("home",home)):
        assert box["gameDate"] == day and box[side+"Team"]["abbrev"] == team
        starters = [g for g in box["playerByGameStats"][side+"Team"]["goalies"] if g.get("starter") is True]
        if len(starters) != 1:
            return dict(item, skip="Missing confirmed starter")
        goalie = starters[0]
        evidence[side] = goalie_evidence(team, dict(name=goalie["name"]["default"],player_id=goalie["playerId"],
                                                    status="confirmed"), logs)
    replay = goalie_replay(base,evidence,market,row["winner"])
    return dict(item, market_p=market, odds=[a,h], odds_source=url, boxscore=boxurl,
                starters={side:g["name"] for side,g in evidence.items()},
                goalie=replay["goalie"], current=replay["tie"], heavy=replay["heavy"])


def attach_final_scores(rows, games):
    finals = {g["id"]:g for g in games if completed(g)}
    for row in rows:
        g = finals[row["id"]]
        away, home = g["awayTeam"], g["homeTeam"]
        if (away["abbrev"],home["abbrev"],g["gameDate"]) != (row["away"],row["home"],row["day"]):
            raise ValueError("Replay fixture differs from NHL final")
        row.update(away_final=away["score"],home_final=home["score"],
                   ending=g.get("gameOutcome",{}).get("lastPeriodType",""))


def build():
    snapshot = json.loads(CACHE.read_text())
    days = sorted({g["gameDate"] for g in snapshot["games"] if completed(g) and g["gameDate"] <= "2026-12-02"})
    logs = prior_stats(snapshot["season"], (date.fromisoformat(days[-1])+timedelta(days=1)).isoformat())
    week = {r["id"]:r for r in json.loads(ARCHIVE.with_name("replay-week-2026-12-02.json").read_text())}
    archive = []
    total = 0
    for day in days:
        rows = [r for r in slate_report(snapshot,{},day)[0] if completed(r["game"])]
        total += len(rows)
        eligible = [r for r in rows if all(s["gp"] >= 10 for s in r["result"]["inputs"])]
        new = [r for r in eligible if r["game"]["id"] not in week]
        if new:
            fixtures = espn_fixtures(day)
            prior = [g for g in logs if g["gameDate"] < day]
            with ThreadPoolExecutor(5) as pool:
                archive.extend(pool.map(lambda r: replay_game(r,fixtures,prior),new))
        for row in eligible:
            old = week.get(row["game"]["id"])
            if old:
                assert abs(old["model_p"]-row["result"]["home_win"]) < 1e-12
                archive.append(dict(old, prior_gp={s["team"]:s["gp"] for s in row["result"]["inputs"]}))
        if eligible:
            print(day, len(archive), flush=True)
    attach_final_scores(archive,snapshot["games"])
    ARCHIVE.write_text(json.dumps(dict(season=snapshot["season"],through=days[-1],finals=total,rows=archive),
                                  ensure_ascii=False,indent=1)+"\n")


if __name__ == "__main__":
    build()
