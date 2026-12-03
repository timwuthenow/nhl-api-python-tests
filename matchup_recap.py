"""After-the-fact comparisons. Archived lines remain outside the pregame ledger."""
import json
from pathlib import Path

from matchup_challenger import heavy_probability
from matchup_model import implied_odds, regulation_scores, win_probabilities

GOALIE_ARCHIVE = json.loads((Path(__file__).parent / "decisions" / "replay-goalies-2026-12-02.json").read_text())

# Probetrics' dated matchup pages, two-way listed moneylines (away, home).
ARCHIVED = {
    (2026020445, "TBL", "MTL"): (+120, -140, "https://www.probetrics.com/nhl/games/364757"),
    (2026020446, "PIT", "STL"): (+120, -142, "https://www.probetrics.com/nhl/games/364759"),
    (2026020447, "WPG", "UTA"): (+110, -130, "https://www.probetrics.com/nhl/games/364761"),
}


def goalie_replay(result, evidence, market_home, winner):
    def effect(starter):
        if starter["status"] != "confirmed" or not starter["available"] or starter["shots"] < 150:
            return 0
        return max(-0.5, min(0.5, starter["delta"]))

    home_rate = max(0, result["home_rate"] + effect(evidence["away"]))
    away_rate = max(0, result["away_rate"] + effect(evidence["home"]))
    goalie_home = win_probabilities(home_rate, away_rate)[0]
    def pick(p):
        team = result["home"] if p >= .5 else result["away"]
        return dict(team=team, confidence=max(p, 1-p), correct=team == winner)

    votes = (result["home_win"], goalie_home, market_home)
    split = min(votes) < .5 < max(votes) and .5 not in votes
    tie = pick((votes[0] + votes[1] + 2*votes[2])/4) if split else None
    return dict(goalie=pick(goalie_home), heavy=pick(heavy_probability(*votes)) if split else None, tie=tie, evidence=evidence, away_rate=away_rate,
                home_rate=home_rate, even=.5 in votes)


def replay_recap(slate):
    results = []
    for row in slate:
        r, g = row["result"], row["game"]
        if not row["winner"] or row["recorded"] or not r:
            continue
        outcome = int(row["winner"] == r["home"])
        home_reg, away_reg = regulation_scores(g)
        model_p = r["home_win"]
        item = dict(away=r["away"], home=r["home"], winner=row["winner"],
                    home_reg=home_reg, away_reg=away_reg, home_final=g["homeTeam"]["score"],
                    away_final=g["awayTeam"]["score"], model_pick=r["home"] if model_p >= .5 else r["away"],
                    correct=(model_p >= .5) == outcome, brier=(model_p-outcome)**2)
        quote = ARCHIVED.get((g["id"], r["away"], r["home"]))
        if quote:
            away_ml, home_ml, url = quote
            hi, ai = implied_odds(home_ml), implied_odds(away_ml)
            p = hi/(hi+ai)
            item.update(away_ml=away_ml, home_ml=home_ml, source=url, market_brier=(p-outcome)**2,
                        market_pick=r["home"] if p >= .5 else r["away"], market_correct=(p >= .5) == outcome)
            evidence = GOALIE_ARCHIVE["games"].get(str(g["id"]))
            if (evidence and g.get("gameDate") == GOALIE_ARCHIVE["stats_before"]
                    and all(evidence[side]["team"] == r[side] for side in ("away", "home"))):
                item["replay"] = goalie_replay(r, evidence, p, row["winner"])
        results.append(item)
    paired = [r for r in results if "source" in r]
    return dict(rows=results, has_goalies=any("replay" in game for game in results), hits=sum(r["correct"] for r in results), paired=len(paired),
                model_hits=sum(r["correct"] for r in paired), market_hits=sum(r["market_correct"] for r in paired),
                model_brier=sum(r["brier"] for r in paired)/len(paired) if paired else None,
                market_brier=sum(r["market_brier"] for r in paired)/len(paired) if paired else None)


def weekly_tiebreaks(team="", season=""):
    if season and season != "20262027":
        return None
    rows = json.loads((Path(__file__).parent/"decisions/replay-week-2026-12-02.json").read_text())
    rows = [r for r in rows if not team or team in (r["away"], r["home"])]
    return summarize_tiebreaks(rows)


def summarize_tiebreaks(rows):
    splits = [r for r in rows if r.get("current")]
    scores = []
    for source in ("PowerRankings", "Current tie-break", "PowerRankings-heavy"):
        hits = 0
        loss = 0.
        for row in splits:
            if source == "PowerRankings":
                p = row["model_p"]
            else:
                pick = row["current" if source == "Current tie-break" else "heavy"]
                p = pick["confidence"] if pick["team"] == row["home"] else 1-pick["confidence"]
            outcome = row["winner"] == row["home"]
            hits += (p >= .5) == outcome
            loss += (p-int(outcome))**2
        # For games where the policy abstains, keep the user's baseline pick.
        fallback_hits = sum((r["model_p"] >= .5) == (r["winner"] == r["home"])
                            for r in rows if not r.get("current") and "skip" not in r)
        scores.append(dict(source=source,hits=hits,slate_hits=hits+fallback_hits,
                           brier=loss/len(splits) if splits else None))
    return dict(games=len(rows), covered=sum("skip" not in r for r in rows), splits=splits, scores=scores)

def season_tiebreaks(team="", season=""):
    path = Path(__file__).parent / "decisions/replay-season-2026-12-02.json"
    if not path.exists() or (season and season != "20262027"):
        return None
    archive = json.loads(path.read_text())
    rows = [r for r in archive["rows"] if not team or team in (r["away"], r["home"])]
    report = summarize_tiebreaks(rows)
    flips = [r for r in report["splits"] if r["heavy"]["team"] != r["current"]["team"]]
    earlier = summarize_tiebreaks([r for r in rows if r["day"] < "2026-11-26"])
    receipt_path = path.with_name("replay-season-2026-12-02-receipt.json")
    receipt = json.loads(receipt_path.read_text()) if not team and receipt_path.exists() else None
    missing = sorted({r["skip"] for r in rows if "skip" in r})
    from matchup_conditional import experiment, scoreboard, weekly_rank_comparison
    conditional = experiment(report["splits"])
    conditional["receipts"] = json.loads(path.with_name("conditional-routing-v1-receipts.json").read_text()) if not team else {}
    from matchup_rank_market import compare
    ranks = weekly_rank_comparison(rows)
    rank_rule = compare(rows, ranks["rows"])
    from matchup_rank_cadence import report as cadence_report
    rank_rule["cadence"] = cadence_report(rank_rule["games"])
    demo_path = path.with_name("weekly-rank-market-demo.json")
    rank_rule["demo"] = json.loads(demo_path.read_text()) if demo_path.exists() and not team else None
    report.update(weekly_ranks=ranks, rank_rule=rank_rule, conditional=conditional, scoreboard=scoreboard(rows), missing=missing, flips=flips, gained=sum(r["heavy"]["correct"] for r in flips),
                  lost=sum(r["current"]["correct"] for r in flips), earlier=earlier,
                  through=archive["through"], finals=archive["finals"], verification=receipt)
    return report
