"""Replay the published rank/market decision using morning-of-game NHL standings."""
import json
from collections import defaultdict
from datetime import date, timedelta

from matchup_rank_market import ROOT, TEST_START, decide
from ranking_metrics import ObservedMetrics, performance_components
from special_teams import TEAM_IDS

SOURCE = ROOT / "rank-game-inputs-2026-12-02.json"


def team_components(history, observed):
    components = {}
    for team in TEAM_IDS.values():
        games = history[team]
        recent = games[-10:]
        units = [g["stats"][team] for g in games]
        pp = sum(u["pp"] for u in units)
        pk = sum(u["pk"] for u in units)
        special = dict(pp_opportunities=pp, pk_opportunities=pk,
                       official_net_pp_pct=100*sum(u["net_pp"] for u in units)/pp if pp else None,
                       official_net_pk_pct=100*(1-sum(u["net_against"] for u in units)/pk) if pk else None)
        season_pct = None
        if games:
            season_pct = 100*round(sum(u["points"] for u in units)/(2*len(games)), 6)
        parts = performance_components(team, recent, {}, observed.team(team, recent), special, season_pct)
        components[team] = parts
    return components


def ranking_table(history, observed):
    scores = {team: round(parts["performance_score"], 1)
              for team, parts in team_components(history, observed).items()}
    ordered = sorted(scores, key=lambda team: (-scores[team], team))
    return {team: (rank, scores[team]) for rank, team in enumerate(ordered, 1)}


def replay(fixtures, source):
    games = sorted(source, key=lambda g: (g["gameDate"], g["id"]))
    history = defaultdict(list)
    observed = ObservedMetrics(cache_dir=None)
    index = 0
    def monday(day):
        stamp = date.fromisoformat(day)
        return (stamp - timedelta(days=stamp.weekday())).isoformat()

    days = {g["day"] for g in fixtures}
    tables = {}
    counts = {}
    for day in sorted(days | {monday(day) for day in days}):
        while index < len(games) and games[index]["gameDate"] < day:
            game = games[index]
            for team in game["stats"]:
                history[team].append(game)
            observed.games[game["id"]] = game["shots"]
            index += 1
        tables[day] = ranking_table(history, observed)
        counts[day] = {team: len(prior) for team, prior in history.items()}

    rows = []
    for g in fixtures:
        day, home, away = g["day"], g["home"], g["away"]
        if min(counts[day][home], counts[day][away]) < 10:
            raise ValueError("Replay fixture lacks ten prior games per team")
        row = dict(g, week=monday(day))
        for cadence, cutoff in (("weekly", row["week"]), ("daily", day)):
            hr, hs = tables[cutoff][home]
            ar, ats = tables[cutoff][away]
            decision = decide(hr, ar, g["market_p"])
            row[cadence] = home if decision["pick_home"] else away
            row[cadence + "_ranks"] = (ar, hr)
            row[cadence + "_scores"] = (ats, hs)
        rows.append(row)
    return rows


def report(fixtures):
    rows = replay(fixtures, json.loads(SOURCE.read_text()))
    periods = []
    for name, group in (("Full replay", rows),
                        ("Through Nov 12", [g for g in rows if g["day"] < TEST_START]),
                        ("Nov 13–Dec 2", [g for g in rows if g["day"] >= TEST_START])):
        hits = {k: sum(g[k] == g["winner"] for g in group) for k in ("daily", "weekly", "market")}
        changes = [g for g in group if g["daily"] != g["weekly"]]
        gains = sum(g["daily"] == g["winner"] for g in changes)
        periods.append(dict(name=name, games=len(group), **hits, gains=gains, losses=len(changes)-gains))
    receipt = json.loads((ROOT / "rank-cadence-receipts-2026-12-02.json").read_text())
    if not any(g["id"] == receipt["game_id"] for g in rows):
        receipt = None
    return dict(periods=periods, receipt=receipt, changes=[g for g in reversed(rows) if g["daily"] != g["weekly"]])
