"""Flat $10 moneyline comparison for the 35% expected-goals ranking."""
import json
from collections import Counter, defaultdict

from forecast_store import open_store
from matchup_rank_trial import PROMOTION_DAY, ROOT, quality_replay
from matchup_market import instant

STAKE = 10


def season_games():
    games = {}
    for r in quality_replay():
        g = r["game"]
        games[g["id"]] = dict(id=g["id"], day=g["day"], away=g["away"], home=g["home"],
                              pick=r["leader"], locked=None, odds=g["odds"], price_type="Archived",
                              final=[g["away_final"],g["home_final"]])
    for filename in ("season-moneylines-dec04-10.json", "season-moneylines-dec11-16.json"):
        for g in json.loads((ROOT / filename).read_text()):
            games[g["id"]] = g
    with open_store() as db:
        rows = db("""SELECT f.game_id,f.start_utc,f.away,f.home,p.pick,p.captured,
                            q.away_ml,q.home_ml,q.observed,r.away_final,r.home_final,
                            r.game_id,actual.game_id
                     FROM rank_return_picks p JOIN matchup_forecasts f
                     ON f.game_id=p.game_id AND f.recorded=p.recorded
                     LEFT JOIN matchup_results actual ON actual.game_id=f.game_id
                     LEFT JOIN matchup_results r ON (r.game_id,r.start_utc,r.home,r.away,r.neutral)
                        =(f.game_id,f.start_utc,f.home,f.away,f.neutral)
                     LEFT JOIN matchup_moneylines q ON (q.game_id,q.start_utc,q.home,q.away,q.neutral)
                        =(f.game_id,f.start_utc,f.home,f.away,f.neutral)
                     WHERE f.season='20262027' ORDER BY f.start_utc,p.captured""").fetchall()
    from matchup_forecasts import EASTERN
    for gid,start,a,h,pick,locked,am,hm,observed,af,hf,matched,actual in rows:
        if actual and not matched:
            if games.get(gid, {}).get("start") == start:
                games.pop(gid)
            continue
        if instant(locked)>=instant(start):
            continue
        old = games.get(gid,{})
        if old.get("start") != start or (old.get("away"),old.get("home"))!=(a,h):
            old = {}
        quoted = observed and instant(observed)<instant(start) and am and hm
        games[gid] = dict(id=gid,day=instant(start).astimezone(EASTERN).date().isoformat(),
                          away=a,home=h,pick=old["pick"] if old.get("locked") and instant(old["locked"])<instant(locked) else pick,
                          locked=min((ts for ts in (locked,old.get("locked")) if ts),key=instant),start=start,
                          odds=[am,hm] if quoted else old.get("odds"),
                          price_type="Pregame" if quoted else old.get("price_type"),
                          final=[af,hf] if matched else old.get("final"))
    return sorted(games.values(),key=lambda g:(g["day"],g["id"]))


def report(games, scope):
    if scope == "promoted":
        rows = [dict(g) for g in games if g["locked"] and g["day"] >= PROMOTION_DAY]
    else:
        rows = [dict(g) for g in games if scope=="all" or bool(g["locked"])==(scope=="locked")]
    daily = defaultdict(Counter)
    overall = Counter()
    for g in rows:
        odds = g["odds"]
        g.update(favorite=None,model_price=None,market_price=None,model_net=None,market_net=None)
        if not odds or any(abs(v)<100 for v in odds):
            overall["unpriced"] += 1
            continue
        am,hm = odds
        # Same convention as the ranking replay for a pick'em.
        g["favorite"] = g["home"] if hm<=am else g["away"]
        g["market_price"] = min(am,hm)
        g["model_price"] = hm if g["pick"]==g["home"] else am
        if g["final"] is None:
            overall["pending"] += 1
            continue
        af,hf = g["final"]
        winner = g["away"] if af>hf else g["home"]
        result = Counter(games=1)
        for label,pick in (("model",g["pick"]),("market",g["favorite"])):
            price = g[label+"_price"]
            won = pick==winner
            profit = STAKE*(price/100 if price>0 else 100/-price) if won else -STAKE
            g[label+"_net"]=profit
            result[label+"_hits"]=int(won)
            result[label+"_net"]=profit
        daily[g["day"]].update(result)
        overall.update(result)
    running = Counter()
    points = [(0.,0.)]
    for _,d in sorted(daily.items()):
        running.update(d)
        points.append((running["model_net"],running["market_net"]))
    lower=min(min(p) for p in points)
    upper=max(max(p) for p in points)
    scale=upper-lower or 1
    def y(v):
        return 132-116*(v-lower)/scale
    lines=[" ".join(f"{12+576*i/max(1,len(points)-1):.2f},{y(p[k]):.2f}" for i,p in enumerate(points)) for k in (0,1)]
    return dict(rows=rows[::-1],stats=overall,stake=STAKE,lines=lines,zero=y(0),
                low=lower,high=upper,days=sorted(daily),daily=sorted(daily.items(),reverse=True))
