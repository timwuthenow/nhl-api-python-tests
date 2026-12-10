"""Compare one-at-a-time weight transfers on identical, priced season finals."""
import json
from functools import lru_cache

from forecast_store import open_store
from matchup_rank_trial import RETURN_WEIGHTS, ROOT
from matchup_rank_workshop import archive, FIELDS, score, TEST_START
from matchup_season_money import season_games, STAKE

LABELS = ("Season record", "Recent record", "Goal margin", "Shot share", "Special teams", "Expected-goal share")


@lru_cache(maxsize=1)
def archived_inputs():
    by_day = {day:{team:v[0] for team,v in teams.items()} for day,teams in archive()[0].items()}
    by_day.update(json.loads((ROOT/"rank-trial-features-dec03-10.json").read_text()))
    return by_day


def sample():
    inputs = dict(archived_inputs())
    with open_store() as db:
        for day,raw in db("SELECT day,teams FROM rank_trial_days"):
            inputs[day] = {team:tuple(row["inputs"][f] for f in FIELDS)
                           for team,row in json.loads(raw).items()}
    rows = []
    missing = 0
    for g in season_games():
        if g["final"] is None or not g["odds"] or min(map(abs,g["odds"]))<100:
            continue
        teams = inputs.get(g["day"],{})
        if g["away"] not in teams or g["home"] not in teams:
            missing += 1
            continue
        rows.append((g,teams[g["away"]],teams[g["home"]]))
    return rows,missing


def transfer(source, target, shift):
    weights = list(RETURN_WEIGHTS)
    if source==target or not 0<=source<6 or not 0<=target<6 or abs(shift)>10:
        raise ValueError("Choose two different components and a shift between −10 and +10.")
    weights[source] -= shift
    weights[target] += shift
    if min(weights)<0:
        raise ValueError("The transfer exceeds the available weight.")
    return tuple(weights)


def evaluate(rows, weights, detail=False):
    hits = early_hits = late_hits = flips = 0
    net = early_net = late_net = 0.
    changed = []
    margins = []
    split_picks = {}
    split_inputs = {g["id"]:g for g in archive()[1] if g.get("current")} if detail else {}
    for g,a,h in rows:
        away,home = g["away"],g["home"]
        # Match the production table's one-decimal score and alphabetical tiebreak.
        pick = min(((-round(score(a,weights),1),away),(-round(score(h,weights),1),home)))[1]
        won = (pick==away)==(g["final"][0]>g["final"][1])
        odds = g["odds"][int(pick==home)]
        profit = (STAKE*odds/100 if odds>0 else STAKE*100/-odds) if won else -STAKE
        net += profit
        hits += won
        if g["day"]<TEST_START:
            early_hits += won
            early_net += profit
        else:
            late_hits += won
            late_net += profit
        baseline = min(((-round(score(a,RETURN_WEIGHTS),1),away),(-round(score(h,RETURN_WEIGHTS),1),home)))[1]
        if detail:
            af,hf=g["final"]
            margins.append(dict(game=g,pick=pick,won=won,profit=profit,price=odds,margin=abs(af-hf)))
            if g["id"] in split_inputs:
                split_picks[g["id"]] = pick
        if pick!=baseline:
            flips += 1
            if detail:
                changed.append(dict(game=g,pick=pick,won=won,baseline=baseline))
    return dict(weights=weights,hits=hits,net=net,early_net=early_net,late_net=late_net,
                early_hits=early_hits,late_hits=late_hits,flips=flips,changes=changed[::-1],
                big_hits=sorted((m for m in margins if m["won"]),key=lambda m:(-m["profit"],-m["margin"]))[:5],
                big_misses=sorted((m for m in margins if not m["won"]),key=lambda m:(-m["margin"],m["price"]))[:5],
                audit=audit_splits(split_inputs,split_picks))


def audit_splits(fixtures,picks):
    results=[]
    for label in ("Original goal model","Slider rankings"):
        gains=losses=hits=rule_hits=0
        for gid,pick in picks.items():
            g=fixtures[gid]
            if label=="Original goal model":
                pick=g["home"] if g["model_p"]>=.5 else g["away"]
            output=g["current"]["team"]
            hits+=pick==g["winner"]
            rule_hits+=output==g["winner"]
            if output!=pick:
                gains+=output==g["winner"]
                losses+=pick==g["winner"]
        results.append(dict(label=label,n=len(picks),hits=hits,rule_hits=rule_hits,gains=gains,losses=losses))
    return results


def experiment(source,target,shift,metric):
    weights=transfer(source,target,shift)
    rows,missing=sample()
    baseline=evaluate(rows,RETURN_WEIGHTS)
    runs=[dict(baseline,source=source,target=target,shift=0,name="Original 35% formula")]
    for i,w in enumerate(RETURN_WEIGHTS):
        if w<10:
            continue
        for j in range(len(FIELDS)):
            if i!=j:
                runs.append(dict(evaluate(rows,transfer(i,j,10)),source=i,target=j,shift=10,
                                 name=f"{LABELS[i]} → {LABELS[j]}"))
    runs.sort(key=lambda r:(-round(r[metric],6),r["flips"],r["source"],r["target"]))
    early=sum(g["day"]<TEST_START for g,_,_ in rows)
    return dict(selected=evaluate(rows,weights,True),baseline=baseline,runs=runs,labels=LABELS,
                n=len(rows),missing=missing,early=early,late=len(rows)-early,
                through=max((g["day"] for g,_,_ in rows),default=None))
