"""PowerRankings-heavy challenger, evaluated locally on the frozen v1 inputs."""


def heavy_probability(baseline, goalie, market):
    return .75*baseline + .15*goalie + .10*market
