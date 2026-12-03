"""Point-in-time weight experiments on the frozen December 2 replay."""
import json
from collections import defaultdict
from functools import lru_cache

from matchup_rank_cadence import SOURCE, team_components
from matchup_rank_market import ROOT, TEST_START, decide
from ranking_metrics import ObservedMetrics

FIELDS = ("season_record", "recent_record", "goal_margin", "shot_share", "special_teams", "expected_goal_share")
V7 = (27, 18, 25, 20, 10, 0)
PROFILES = {
    "Daily v7": V7,
    "More recent record": (17, 28, 25, 20, 10, 0),
    "More season record": (37, 8, 25, 20, 10, 0),
    "Split shots and xG": (27, 18, 25, 10, 10, 10),
    "Use xG for shot quality": (27, 18, 25, 0, 10, 20),
}


def score(inputs, weights):
    return sum(value * weight for value, weight in zip(inputs, weights)) / 100


def request_body(inputs, weights):
    terms = {field: f"{field} * {weight} / 100" for field, weight in zip(FIELDS, weights)}
    return dict(state=dict(zip(FIELDS, inputs)), decision=dict(
        name="Daily team performance score " + "-".join(map(str, weights)),
        inputs={f: dict(type="number", desc=f.replace("_", " ")) for f in FIELDS},
        decisions={**{f"{f}_points": dict(type="number", expr=expr) for f, expr in terms.items()},
                   "team_score": dict(type="number", expr=" + ".join(f"{f}_points" for f in terms))}))


def daily_features(history, observed, xg):
    teams = {}
    for team, p in team_components(history, observed).items():
        prior = [xg[str(g["id"])][team] for g in history[team][-10:]]
        total = sum(a+b for a,b in prior)
        share = sum(a for a,b in prior)/total if total else .5
        # Apply the same centered, clipped scaling to shot volume and shot quality.
        inputs = (p["season_points_percentage"], p["recent_points_percentage"],
                  p["margin_component"]/.25, p["shot_component"]/.20,
                  p["special_teams_score"], min(100, max(0, 200*share-50)))
        teams[team] = (inputs, p["performance_score"])
    return teams


@lru_cache(maxsize=1)
def archive():
    source = sorted(json.loads(SOURCE.read_text()), key=lambda g: (g["gameDate"], g["id"]))
    xg = json.loads((ROOT/"moneypuck-5v5-xg-2026-12-02.json").read_text())
    fixtures = json.loads((ROOT/"replay-season-2026-12-02.json").read_text())["rows"]
    fixtures = [g for g in fixtures if g.get("market_p") is not None and min(g["prior_gp"].values()) >= 10]
    history = defaultdict(list)
    observed = ObservedMetrics(cache_dir=None)
    snapshots = {}
    i = 0
    for day in sorted({g["day"] for g in fixtures}):
        while i < len(source) and source[i]["gameDate"] < day:
            g = source[i]
            observed.games[g["id"]] = g["shots"]
            for team in g["stats"]:
                history[team].append(g)
            i += 1
        snapshots[day] = daily_features(history, observed, xg)
    return snapshots, fixtures


def picks(weights):
    snapshots, fixtures = archive()
    tables = {}
    for day, teams in snapshots.items():
        scores = {t: round(v7 if weights == V7 else score(values, weights), 1)
                  for t, (values, v7) in teams.items()}
        order = sorted(scores, key=lambda t: (-scores[t], t))
        tables[day] = {t: i for i,t in enumerate(order, 1)}
    rows = []
    for g in fixtures:
        home, away = g["home"], g["away"]
        ranks = tables[g["day"]]
        d = decide(ranks[home], ranks[away], g["market_p"]*100)
        rows.append(dict(game=g, rank=home if d["rank_home"] else away,
                         rule=home if d["pick_home"] else away, hr=ranks[home], ar=ranks[away]))
    return rows


def counts(rows, early):
    group = [r for r in rows if (r["game"]["day"] < TEST_START) == early]
    return {k: sum(r[k] == r["game"]["winner"] for r in group) for k in ("rank", "rule")}


def evaluate(custom=None):
    profiles = dict(PROFILES)
    results = {name: picks(w) for name,w in profiles.items()}
    # Stable insertion order favors the baseline on ties.
    selected = max(results, key=lambda name: counts(results[name], True)["rank"])
    active = selected
    if custom is not None:
        active = "Your weights"
        profiles[active] = custom
        results[active] = picks(custom)
    changes = []
    for base, row in zip(results["Daily v7"], results[active]):
        if any(row[k] != base[k] for k in ("rank", "rule")):
            changes.append(dict(base=base, trial=row))
    summaries = [dict(label=n, weights=profiles[n], early=counts(rows, True), late=counts(rows, False))
                 for n,rows in results.items()]
    return dict(selected=selected, active=active, weights=profiles[active], changes=changes,
                profiles=summaries, fields=FIELDS,
                decision=request_body([0]*len(FIELDS), profiles[active])["decision"])
