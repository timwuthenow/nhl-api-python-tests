"""PowerRankings-heavy challenger, evaluated locally on the frozen v1 inputs."""
from datetime import datetime, timezone


def heavy_probability(baseline, goalie, market):
    return .75*baseline + .15*goalie + .10*market


def save_challenger(db, identity, state, start):
    captured = datetime.now(timezone.utc)
    if captured < start:
        db("INSERT INTO split_heavy_v1 VALUES (?,?,?,?,?) ON CONFLICT DO NOTHING",
           (*identity,captured.isoformat(),heavy_probability(**state)))
