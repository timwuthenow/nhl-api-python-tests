"""Load historic goalie statistics for local replays."""
import json
import unicodedata

import requests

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
