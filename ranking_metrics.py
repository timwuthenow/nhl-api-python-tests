from special_teams import combined_special_teams
"""Observed five-on-five metrics; no inferred xG or possession statistics."""
import logging
import time
import json
from pathlib import Path
from threading import Lock, local
from concurrent.futures import ThreadPoolExecutor
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
import requests

log = logging.getLogger(__name__)


def parse_game(data):
    """Validate a completed game's shot log against its official shot totals."""
    if data.get('gameState') not in ('OFF', 'FINAL'):
        raise ValueError('Game not completed')
    teams = [data['homeTeam'], data['awayTeam']]
    counts = {t['id']: dict(shots=0, goals=0) for t in teams}
    total = {t['id']: 0 for t in teams}
    for play in data.get('plays', []):
        if play.get('periodDescriptor', {}).get('periodType') == 'SO':
            continue
        if play.get('typeDescKey') not in ('shot-on-goal', 'goal'):
            continue
        owner = play.get('details', {}).get('eventOwnerTeamId')
        situation = str(play.get('situationCode', ''))
        if owner not in counts or len(situation) != 4:
            raise ValueError('Incomplete shot event')
        total[owner] += 1
        # Both goalies present, five skaters on each side; excludes empty nets.
        if situation == '1551':
            counts[owner]['shots'] += 1
            counts[owner]['goals'] += play['typeDescKey'] == 'goal'
    if any(total[t['id']] != t.get('sog') for t in teams):
        raise ValueError('Shot log does not match official totals')
    return {t['abbrev']: counts[t['id']] for t in teams}


class ObservedMetrics:
    def __init__(self, cache_dir="output/observed-games", interval=0.5):
        self.games = {}
        self.cache_dir = Path(cache_dir) if cache_dir is not None else None
        self.interval = interval
        self._local = local()
        self._pace_lock = Lock()
        self.last_request = 0.0

    def _session(self):
        # requests sessions are owned by one worker, never shared across threads.
        if not hasattr(self._local, 'session'):
            session = requests.Session()
            session.mount('https://', HTTPAdapter(max_retries=Retry(
                total=3, backoff_factor=2, status_forcelist=[429, 500, 502, 503, 504],
                respect_retry_after_header=True)))
            self._local.session = session
        return self._local.session

    def _fetch(self, game_id):
        path = self.cache_dir / f'{int(game_id)}.json' if self.cache_dir else None
        if path and path.exists():
            try:
                cached = json.loads(path.read_text())
                # Revalidate raw data and expire after six hours for stat corrections.
                if 0 <= time.time() - cached['saved_at'] < 6 * 3600:
                    return parse_game(cached['data'])
            except (OSError, ValueError, KeyError, TypeError):
                pass
        try:
            # Limit starts across ALL workers to two per second; retries back off.
            with self._pace_lock:
                time.sleep(max(0, self.interval - (time.monotonic() - self.last_request)))
                self.last_request = time.monotonic()
            response = self._session().get(
                f'https://api-web.nhle.com/v1/gamecenter/{game_id}/play-by-play', timeout=15)
            response.raise_for_status()
            raw = response.json()
            parsed = parse_game(raw)
            if path:
                try:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    # Unique temp files also allow separate refresh processes safely.
                    import tempfile
                    with tempfile.NamedTemporaryFile(mode='w', dir=path.parent, delete=False) as out:
                        json.dump(dict(saved_at=time.time(), data=raw), out)
                        temporary = Path(out.name)
                    temporary.replace(path)
                except OSError as exc:
                    log.warning('Could not cache game %s: %s', game_id, exc)
            return parsed
        except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
            log.warning('Observed metrics unavailable for %s: %s', game_id, exc)
            return None

    def prefetch(self, game_ids):
        ids = list(dict.fromkeys(g for g in game_ids if g not in self.games))
        log.info('Prefetching %s unique game logs with 4 workers (maximum 2 request starts/sec)', len(ids))
        with ThreadPoolExecutor(max_workers=4) as pool:
            for count, (game_id, result) in enumerate(zip(ids, pool.map(self._fetch, ids)), 1):
                self.games[game_id] = result
                if count % 20 == 0 or count == len(ids):
                    log.info('Game logs ready: %s/%s', count, len(ids))

    def game(self, game_id):
        if game_id not in self.games:
            self.games[game_id] = self._fetch(game_id)
        return self.games[game_id]

    def team(self, team, games):
        sf = sa = gf = ga = covered = 0
        for game in games:
            data = self.game(game['id'])
            if not data or team not in data or len(data) != 2:
                continue
            ours = data[team]
            theirs = next(v for k, v in data.items() if k != team)
            sf += ours['shots']; sa += theirs['shots']
            gf += ours['goals']; ga += theirs['goals']; covered += 1
        usable = covered > 0 and sf > 0 and sa > 0
        return dict(shot_share_5v5=100 * sf / (sf + sa) if usable else None,
                    shooting_pct_5v5=100 * gf / sf if usable else None,
                    save_pct_5v5=100 * (1 - ga / sa) if usable else None,
                    pdo=100 * (gf / sf + 1 - ga / sa) if usable else None,
                    shots_for_5v5=sf, shots_against_5v5=sa,
                    metric_games=covered, metric_games_total=len(games))


def scoring_shot_share(observed):
    """Shrink verified shot share toward neutral in proportion to missing games."""
    share = observed.get('shot_share_5v5')
    if share is None:
        return 50.0
    total = observed.get('metric_games_total', 1)
    covered = observed.get('metric_games', total)
    coverage = max(0, min(1, covered / total)) if total else 0
    return 50 + (share - 50) * coverage


def performance_components(team, games, strengths, observed, special_teams=None, season_points_pct=None, *,
                           margin_weight=.25, shot_weight=.20, margin_cap=3):
    margins = []
    points = 0
    for game in games:
        home = game['homeTeam']['abbrev'] == team
        ours, theirs = (game['homeTeam'], game['awayTeam']) if home else (game['awayTeam'], game['homeTeam'])
        diff = ours['score'] - theirs['score']
        outcome = game.get('gameOutcome', {}).get('lastPeriodType')
        points += 2 if diff > 0 else (1 if outcome in ('OT', 'SO') else 0)
        # The shootout winner's synthetic goal is not a scoring-margin advantage.
        if outcome == 'SO':
            diff = 0
        margins.append(max(-margin_cap, min(margin_cap, diff)))
    record = 100 * points / (2 * len(games)) if games else 50
    recent_record = record
    # Standalone callers may omit season data; production supplies official standings.
    season_record = recent_record if season_points_pct is None else season_points_pct
    if not 0 <= season_record <= 100:
        raise ValueError('Season points percentage must be between 0 and 100')
    record = .60 * season_record + .40 * recent_record
    margin = sum(margins) / len(margins) if margins else 0
    margin_score = 50 + margin * (50 / margin_cap)
    share = scoring_shot_share(observed)
    # Neutral when missing; do not fabricate shots or treat unavailable data as zero.
    shot_score = max(0, min(100, 50 + (share - 50) * 2)) if share is not None else 50
    schedule = 0.0  # Schedule remains descriptive and never changes rank.
    special = combined_special_teams(special_teams or {})
    performance = max(0, min(100, .45 * record + margin_weight * margin_score + shot_weight * shot_score + .10 * special["special_teams_score"]))
    return dict(**special, season_points_percentage=season_record, recent_points_percentage=recent_record,
                season_record_component=.27 * season_record, recent_record_component=.18 * recent_record,
                special_teams_component=.10 * special["special_teams_score"],
                performance_score=performance, scoring_shot_share_5v5=share, capped_goal_diff_per_game=margin,
                schedule_adjustment=schedule, record_component=.45 * record,
                margin_component=margin_weight * margin_score, shot_component=shot_weight * shot_score)
