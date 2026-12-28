"""Rank saved full-game forecasts using a shared home-team probability scale."""

SORTS = {
    "schedule": "Game time",
    "baseline": "PowerRankings favorite probability",
    "market": "Moneyline favorite probability",
    "spread": "Model–market gap",
}


def comparison_table(rows, args, default_order):
    field = args.get("sort", "schedule")
    sorts = dict(SORTS)
    if field not in sorts:
        field = "schedule"
    direction = args.get("order")
    if direction not in ("asc", "desc"):
        direction = default_order if field == "schedule" else "desc"
    entries = []
    for row in rows:
        baseline, market = row["model_p"], row["market_p"]
        spread = abs(baseline - market) if market is not None else None
        scores = {"schedule": row["start_utc"], "spread": spread}
        for source, p in (("baseline", baseline), ("market", market)):
            scores[source] = max(p, 1-p) if p is not None else None
        entries.append(dict(row=row, spread=spread, sort_value=scores[field]))
    # Stable ordering resolves equal values and keeps unavailable comparisons last in both directions.
    available = [entry for entry in entries if entry["sort_value"] is not None]
    available.sort(key=lambda e:e["sort_value"], reverse=direction == "desc")
    return dict(rows=available+[entry for entry in entries if entry["sort_value"] is None],
                sorts=sorts, field=field, direction=direction)
