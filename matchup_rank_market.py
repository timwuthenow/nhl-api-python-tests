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
