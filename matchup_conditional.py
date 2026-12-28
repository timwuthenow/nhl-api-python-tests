"""Conditional routing experiment on saved split picks, frozen after Nov 12."""
from pathlib import Path
import json

ROOT = Path(__file__).parent / "decisions"
CUTOFF = "2026-11-13"
def evaluate(state):
    model, goalie, market = (state[k] for k in ("model","goalie","market"))
    current = (model+goalie+2*market)/4
    if state["contrary_note"]:
        reason = "Contrary scouting note"
    elif (model >= .5) != (goalie >= .5):
        reason = "Goalie pick opposes PowerRankings"
    elif not .45 < market < .55:
        reason = "Market favorite at least 55%"
    else:
        reason = "Goalie agrees and market favorite below 55%"
    use_model = reason == "Goalie agrees and market favorite below 55%"
    return dict(p=model if use_model else current,current=current,use_model=use_model,reason=reason)


def inputs(row):
    goalie = row["goalie"]
    return dict(model=row["model_p"],goalie=goalie["confidence"] if goalie["team"] == row["home"] else 1-goalie["confidence"],
                market=row["market_p"],contrary_note=0)


def experiment(splits):
    periods = []
    groups = {}
    for label, rows in (("Development · through Nov 12", [r for r in splits if r["day"] < CUTOFF]),
                        ("Later test · Nov 13–Dec 2", [r for r in splits if r["day"] >= CUTOFF])):
        scores = {}
        routed = 0
        changed = []
        for r in rows:
            state = inputs(r)
            out = evaluate(state)
            y = int(r["winner"] == r["home"])
            heavy = r["heavy"]["confidence"] if r["heavy"]["team"] == r["home"] else 1-r["heavy"]["confidence"]
            for name,p in (("Moneyline",state["market"]),("Goalie-aware",state["goalie"]),("Current blend",out["current"]),("PowerRankings",state["model"]),("Heavy blend",heavy),("Conditional v1",out["p"])):
                stats = scores.setdefault(name,dict(hits=0,error=0.))
                stats["hits"] += int((p >= .5) == y)
                stats["error"] += (p-y)**2
            routed += int(out["use_model"])
            if (out["p"] >= .5) != (out["current"] >= .5):
                changed.append(dict(game=r,team=r["home"] if out["p"] >= .5 else r["away"]))
            if r["heavy"]["team"] != r["current"]["team"]:
                group = groups.setdefault(out["reason"],dict(gained=0,lost=0))
                group["gained"] += int(r["heavy"]["correct"])
                group["lost"] += int(r["current"]["correct"])
        periods.append(dict(label=label,count=len(rows),routed=routed,scores=scores,changed=changed))
    return dict(periods=periods,groups=groups)


def scoreboard(rows):
    sources = {}
    for row in rows:
        if row.get("skip"):
            continue
        state = inputs(row)
        current = row["current"]
        heavy = row["heavy"]
        probs = {"Moneyline":state["market"], "PowerRankings":state["model"], "Goalie-aware":state["goalie"]}
        for name, pick in (("Current blend", current), ("Heavy blend", heavy)):
            probs[name] = (pick["confidence"] if pick["team"] == row["home"] else 1-pick["confidence"]) if pick else state["model"]
        for name,p in probs.items():
            stats = sources.setdefault(name,dict(name=name,n=0,hits=0,error=0.))
            y = int(row["winner"] == row["home"])
            stats["n"] += 1
            stats["hits"] += (p >= .5) == y
            stats["error"] += (p-y)**2
    return sorted(sources.values(),key=lambda s:-s["hits"])


def weekly_rank_comparison(rows):
    """A date-only export first becomes eligible the following game date."""
    snapshots = json.loads((ROOT/"weekly-ranking-snapshots-2026-12-02.json").read_text())
    games = []
    for row in rows:
        if row.get("skip"):
            continue
        date = max((d for d in snapshots if d < row["day"]), default=None)
        if date is None:
            continue
        snapshot = snapshots[date]
        home, away = row["home"],row["away"]
        hr, ar = snapshot["rank"][home],snapshot["rank"][away]
        pick = home if hr < ar else away
        games.append(dict(day=row["day"],date=date,method=snapshot["method"],home=home,away=away,
                          hr=hr,ar=ar,pick=pick,correct=pick==row["winner"],winner=row["winner"],
                          split=bool(row["current"])))
    return dict(rows=games,hits=sum(g["correct"] for g in games), splits=sum(g["split"] for g in games),
                split_hits=sum(g["correct"] and g["split"] for g in games))
