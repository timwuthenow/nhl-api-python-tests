"""Compare a point-in-time weekly rank pick directly with the archived market."""
import json
from pathlib import Path

ROOT = Path(__file__).parent / "decisions"
TEST_START = "2026-11-13"
MIN_GAP = 5
MARKET_LIMIT = 55

def decide(hr, ar, market_home_pct):
    market_home = market_home_pct >= 50
    rank_home = hr < ar
    flip = (rank_home != market_home and abs(hr-ar) >= MIN_GAP and
            100-MARKET_LIMIT < market_home_pct < MARKET_LIMIT)
    return dict(rank_home=rank_home, market_home=market_home, flip=flip,
                pick_home=rank_home if flip else market_home)


def request_body(hr, ar, market_home_pct):
    exprs = {
        "market_home":"if market_home_pct >= 50 then 1 else 0",
        "rank_home":"if home_rank < away_rank then 1 else 0",
        "gap":"if home_rank >= away_rank then home_rank - away_rank else away_rank - home_rank",
        "flip":f"if rank_home != market_home and gap >= {MIN_GAP} and market_home_pct > {100-MARKET_LIMIT} and market_home_pct < {MARKET_LIMIT} then 1 else 0",
        "pick_home":"if flip = 1 then rank_home else market_home"
    }
    state = dict(home_rank=hr,away_rank=ar,market_home_pct=market_home_pct)
    return dict(state=state,decision=dict(name="Weekly rankings versus market v1",
                inputs={k:dict(type="number",desc=k.replace("_"," ")) for k in state},
                decisions={k:dict(type="number",expr=v) for k,v in exprs.items()}))


def compare(rows, weekly):
    by_fixture = {(r["day"],r["home"],r["away"]):r for r in weekly}
    games = []
    for row in rows:
        rank = by_fixture.get((row["day"],row["home"],row["away"]))
        if not rank or min(row["prior_gp"].values()) < 10:
            continue
        p = row["market_p"]*100
        result = decide(rank["hr"],rank["ar"],p)
        def team(home):
            return row["home"] if home else row["away"]
        games.append(dict(**rank, id=row["id"],market=team(result["market_home"]),market_pct=max(p,100-p),
                          decision=team(result["pick_home"]),flip=result["flip"],market_p=p,
                          away_final=row.get("away_final"),home_final=row.get("home_final"),ending=row.get("ending"),
                          box=row["boxscore"],odds=row["odds_source"]))
    periods = []
    for label, subset in (("Early · through Nov 12",[g for g in games if g["day"]<TEST_START]),
                          ("Later test · Nov 13–Dec 2",[g for g in games if g["day"]>=TEST_START]),
                          ("Full replay",games)):
        flips = [g for g in subset if g["flip"]]
        periods.append(dict(label=label,n=len(subset),flips=len(flips),gains=sum(g["correct"] for g in flips),
                            market=sum(g["market"]==g["winner"] for g in subset),
                            ranks=sum(g["correct"] for g in subset),
                            rule=sum(g["decision"]==g["winner"] for g in subset)))
    return dict(periods=periods, flips=[g for g in games if g["flip"]], games=games)


def forward_results(demo, history_games):
    fixtures = {(r["game_id"],r["start_utc"],r["recorded"]):r for r in history_games}
    rows = []
    for g in demo["games"]:
        match = fixtures.get((g["id"], g["start"], g["recorded"]))
        if match is None:
            continue
        winner = None
        if match["graded"]:
            winner = match["home"] if match["home_final"] > match["away_final"] else match["away"]
        rows.append(dict(**g,winner=winner,away_final=match.get("away_final"),home_final=match.get("home_final"),status="Fixture changed" if match["superseded"] else "Awaiting final"))
    return rows
