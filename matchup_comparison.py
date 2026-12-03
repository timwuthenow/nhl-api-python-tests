"""Rank saved full-game forecasts using a shared home-team probability scale."""

SORTS = {
    "schedule": "Game time",
    "baseline": "PowerRankings favorite probability",
    "goalie": "Aityx goalie-aware favorite probability",
    "market": "Moneyline favorite probability",
    "spread": "Three-way disagreement",
    "goalie_change": "Size of goalie adjustment",
}


def comparison_table(rows, args, default_order):
    field = args.get("sort", "schedule")
    sorts = dict(SORTS)
    if any(row.get("custom") for row in rows):
        sorts["custom"] = "Your scenario favorite probability"
    if field not in sorts:
        field = "schedule"
    direction = args.get("order")
    if direction not in ("asc", "desc"):
        direction = default_order if field == "schedule" else "desc"
    entries = []
    for row in rows:
        baseline, market = row["model_p"], row["market_p"]
        candidate = (row["goalie"] or {}).get("candidate")
        goalie = candidate["home_win"] if candidate else None
        values = [baseline, goalie, market]
        spread = max(values)-min(values) if None not in values else None
        change = abs(goalie-baseline) if goalie is not None else None
        scores = {"schedule":row["start_utc"], "spread":spread, "goalie_change":change}
        for source, p in zip(("baseline","goalie","market"), values):
            scores[source] = max(p, 1-p) if p is not None else None
        custom = (row.get("custom") or {}).get("candidate")
        scores["custom"] = max(custom["home_win"], 1-custom["home_win"]) if custom else None
        entries.append(dict(row=row, spread=spread, change=change, sort_value=scores[field]))
    # Stable ordering resolves equal values and keeps unavailable comparisons last in both directions.
    available = [entry for entry in entries if entry["sort_value"] is not None]
    available.sort(key=lambda e:e["sort_value"], reverse=direction == "desc")
    return dict(rows=available+[entry for entry in entries if entry["sort_value"] is None],
                sorts=sorts, field=field, direction=direction)


PICK_SOURCES = ("PowerRankings", "Aityx goalie-aware", "Moneyline")


def split_pick_history(games):
    """Compare full-game winners on the same frozen two-against-one fixtures."""
    splits = []
    groups = {}
    for row in games:
        goalie = (row["goalie"] or {}).get("candidate")
        probabilities = (row["model_p"], goalie["home_win"] if goalie else None, row["market_p"])
        if row["superseded"] or None in probabilities or .5 in probabilities:
            continue
        home_picks = [p > .5 for p in probabilities]
        if all(home_picks) or not any(home_picks):
            continue
        settled = row["graded"]
        home_won = row["home_final"] > row["away_final"] if settled else None
        picks = []
        for source, p, home_pick in zip(PICK_SOURCES, probabilities, home_picks):
            picks.append(dict(source=source, team=row["home"] if home_pick else row["away"],
                              confidence=p if home_pick else 1-p,
                              correct=(home_pick == home_won) if settled else None))
        entry = dict(game=row, picks=picks, winner=(row["home"] if home_won else row["away"]) if settled else None)
        row["split_picks"] = picks
        splits.append(entry)
        key = (row["season_id"], row["model"])
        if key not in groups:
            groups[key] = dict(season=key[0], model=key[1], count=0, graded=0,
                               sources=[dict(name=s, hits=0, squared_error=0.0) for s in PICK_SOURCES],
                               paired=[dict(name=s, hits=0, squared_error=0.0) for s in PICK_SOURCES],
                               tie_n=0, tie_hits=0, tie_error=0.0, both_n=0, heavy_hits=0, heavy_error=0., current_hits=0, current_error=0.)
        group = groups[key]
        group["count"] += 1
        tie = row.get("tiebreak")
        if tie:
            p = tie["p"]
            entry["tie_team"] = row["home"] if p >= .5 else row["away"]
            entry["tie_confidence"] = max(p, 1-p)
            if settled:
                entry["tie_correct"] = (p >= .5) == home_won
                group["tie_n"] += 1
                group["tie_hits"] += int(entry["tie_correct"])
                group["tie_error"] += (p - int(home_won))**2
                for stats, pick, source_p in zip(group["paired"], picks, probabilities):
                    stats["hits"] += int(pick["correct"])
                    stats["squared_error"] += (source_p - int(home_won))**2
        heavy = row.get("heavy_p")
        if heavy is not None:
            entry["heavy_team"] = row["home"] if heavy >= .5 else row["away"]
            entry["heavy_confidence"] = max(heavy, 1-heavy)
            if settled:
                entry["heavy_correct"] = (heavy >= .5) == home_won
                if tie:
                    group["both_n"] += 1
                    group["heavy_hits"] += int(entry["heavy_correct"])
                    group["current_hits"] += int(entry["tie_correct"])
                    group["heavy_error"] += (heavy-int(home_won))**2
                    group["current_error"] += (tie["p"]-int(home_won))**2
        if settled:
            group["graded"] += 1
            for stats, pick, p in zip(group["sources"], picks, probabilities):
                stats["hits"] += int(pick["correct"])
                stats["squared_error"] += (p - int(home_won))**2
    return dict(rows=splits, seasons=[groups[k] for k in sorted(groups, reverse=True)], sources=PICK_SOURCES)
