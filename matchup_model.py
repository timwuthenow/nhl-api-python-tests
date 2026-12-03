"""Experimental goal-rate model. No fitted or calibrated coefficients are claimed."""
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
from functools import lru_cache
from pathlib import Path
from threading import Lock
import json
import math
import time
import requests
from season_config import CURRENT_SEASON
from special_teams import TEAM_IDS

TEAMS = sorted(TEAM_IDS.values())
CACHE = Path(__file__).parent / 'output' / 'matchup_schedule.json'
LOCK = Lock()
PRIOR_GAMES = 12


def load_games():
    """Cache a complete season snapshot; never silently accept a partial fetch."""
    with LOCK:
        cached = None
        if CACHE.exists():
            try:
                cached = json.loads(CACHE.read_text())
                if cached['season'] != CURRENT_SEASON:
                    cached = None
            except (ValueError, KeyError):
                cached = None
        if cached and time.time() - cached['fetched_epoch'] < 900:
            return cached, False
        def fetch(team):
            response = requests.get(f'https://api-web.nhle.com/v1/club-schedule-season/{team}/{CURRENT_SEASON}', timeout=20)
            response.raise_for_status()
            games = response.json()['games']
            if not games:
                raise ValueError(f'Empty schedule for {team}')
            return games
        try:
            with ThreadPoolExecutor(max_workers=4) as pool:
                batches = list(pool.map(fetch, TEAMS))
            games = {g['id']: g for batch in batches for g in batch
                     if g.get('gameType') == 2 and str(g.get('season')) == CURRENT_SEASON}
            if not games:
                raise ValueError('No regular-season schedule available')
            cached = dict(season=CURRENT_SEASON, fetched_epoch=time.time(),
                          fetched_at=datetime.now(timezone.utc).isoformat(),
                          games=sorted(games.values(), key=lambda g: (g['gameDate'], g['id'])))
            CACHE.parent.mkdir(exist_ok=True)
            temporary = CACHE.with_suffix('.tmp')
            temporary.write_text(json.dumps(cached))
            temporary.replace(CACHE)
            return cached, False
        except (requests.RequestException, ValueError, KeyError):
            if cached:
                return cached, True
            raise ValueError('NHL schedules are unavailable. Please retry shortly.')


def completed(game):
    return game.get('gameState') in ('OFF', 'FINAL', 'FINAL/OT', 'FINAL/SO')


def regulation_scores(game):
    home, away = game['homeTeam']['score'], game['awayTeam']['score']
    ending = game.get('gameOutcome', {}).get('lastPeriodType', game.get('periodDescriptor', {}).get('periodType'))
    if ending in ('OT', 'SO'):
        if home > away:
            home -= 1
        else:
            away -= 1
    return home, away


def training_stats(games, cutoff):
    stats = defaultdict(lambda: dict(gp=0, gf=0, ga=0, last=None))
    total = count = 0
    for game in games:
        if not completed(game) or game['gameDate'] >= cutoff:
            continue
        h, a = regulation_scores(game)
        total += h + a
        count += 2
        for side, gf, ga in [('homeTeam', h, a), ('awayTeam', a, h)]:
            row = stats[game[side]['abbrev']]
            row['gp'] += 1; row['gf'] += gf; row['ga'] += ga
            row['last'] = max(row['last'] or '', game['gameDate'])
    # Fixed neutral anchor keeps the first few games from setting the entire league rate.
    baseline = (total + 3.0 * 100) / (count + 100)
    return stats, baseline


def moneyline(probability):
    if not 0 < probability < 1:
        raise ValueError('Probability must be between zero and one')
    value = -100 * probability / (1-probability) if probability >= .5 else 100 * (1-probability) / probability
    return f'{round(value):+d}'


def implied_odds(value):
    value = float(value)
    if not math.isfinite(value) or abs(value) < 100:
        raise ValueError('American odds must be at least +100 or at most -100.')
    return -value / (-value + 100) if value < 0 else 100 / (value + 100)


def poisson(rate):
    values = [math.exp(-rate)]
    for k in range(1, 60):
        values.append(values[-1] * rate / k)
    mass = sum(values)
    return [x / mass for x in values]


def win_probabilities(home_rate, away_rate):
    hp, ap = poisson(home_rate), poisson(away_rate)
    tie = sum(x*y for x,y in zip(hp, ap))
    home_reg = sum(x * sum(ap[:i]) for i,x in enumerate(hp))
    home_win = home_reg + tie / 2
    return home_win, home_reg, tie


def predict(games, home, away, cutoff, neutral=False):
    if home not in TEAMS or away not in TEAMS or home == away:
        raise ValueError('Choose two different NHL teams.')
    date.fromisoformat(cutoff)
    stats, baseline = training_stats(games, cutoff)
    inputs = []
    for code in (home, away):
        row = dict(stats[code])
        row['team'] = code
        row['attack'] = (row['gf'] + PRIOR_GAMES * baseline) / (row['gp'] + PRIOR_GAMES)
        row['defense'] = (row['ga'] + PRIOR_GAMES * baseline) / (row['gp'] + PRIOR_GAMES)
        row['days_since'] = (date.fromisoformat(cutoff) - date.fromisoformat(row['last'])).days if row['last'] else None
        row['b2b'] = row['days_since'] == 1
        inputs.append(row)
    h, a = inputs
    home_rate = h['attack'] * a['defense'] / baseline * (1 if neutral else 1.05) * (.96 if h['b2b'] else 1)
    away_rate = a['attack'] * h['defense'] / baseline * (1 if neutral else .95) * (.96 if a['b2b'] else 1)
    home_win, home_reg, tie = win_probabilities(home_rate, away_rate)
    return dict(home=home, away=away, home_rate=home_rate, away_rate=away_rate,
                home_win=home_win, away_win=1-home_win, tie=tie, home_reg=home_reg,
                away_reg=1-home_reg-tie, home_line=moneyline(home_win), away_line=moneyline(1-home_win),
                inputs=inputs, baseline=baseline, neutral=neutral)


def backtest(games, cutoff):
    """Expanding-window checks with strictly earlier dates and fixed coefficients."""
    predictions=[]
    for game in games:
        if not completed(game) or game['gameDate'] >= cutoff:
            continue
        result=predict(games, game['homeTeam']['abbrev'], game['awayTeam']['abbrev'], game['gameDate'], game.get('neutralSite', False))
        if min(row['gp'] for row in result['inputs']) < 3:
            continue
        outcome=int(game['homeTeam']['score'] > game['awayTeam']['score'])
        predictions.append((result['home_win'], outcome))
    return summarize_predictions(predictions)


def summarize_predictions(predictions):
    if not predictions:
        return None
    n=len(predictions)
    return dict(n=n, brier=sum((p-y)**2 for p,y in predictions)/n,
                logloss=-sum(y*math.log(p)+(1-y)*math.log(1-p) for p,y in predictions)/n,
                accuracy=sum((p>=.5)==bool(y) for p,y in predictions)/n,
                # Fixed home-ice-only benchmark; never fit on evaluation outcomes.
                baseline_brier=sum((.55-y)**2 for _,y in predictions)/n)

@lru_cache(maxsize=2)
def goalie_context(cache_bucket):
    """Descriptive current-season totals, never a starter confirmation or model input."""
    try:
        response = requests.get('https://api.nhle.com/stats/rest/en/goalie/summary', params={
            'isAggregate': 'false', 'isGame': 'false', 'start': 0, 'limit': 200,
            'cayenneExp': f'seasonId={CURRENT_SEASON} and gameTypeId=2'}, timeout=15)
        response.raise_for_status()
        rows = response.json()['data']
        return [r for r in rows if str(r.get('seasonId')) == CURRENT_SEASON]
    except (requests.RequestException, ValueError, KeyError):
        return None
