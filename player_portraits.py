"""Selected NHL portraits, embedded for identical page and PNG rendering.

Change the team/player selections in static/player-portraits/sources.json.
The original images and their NHL source URLs are kept together there.
"""
import base64
import json
import logging
from functools import lru_cache
from pathlib import Path

PORTRAIT_DIR = Path(__file__).resolve().parent / 'static' / 'player-portraits'


@lru_cache(maxsize=1)
def _portraits():
    selections = json.loads((PORTRAIT_DIR / 'sources.json').read_text())
    result = {}
    for team, players in selections.items():
        result[team] = []
        for player in players:
            path = PORTRAIT_DIR / f"{int(player['id'])}.png"
            if not path.is_file():
                logging.warning('Missing poster portrait for %s', player['name'])
                continue
            result[team].append({
                'name': player['name'],
                'image': 'data:image/png;base64,' + base64.b64encode(path.read_bytes()).decode('ascii'),
                'eye_y': player.get('eye_y', 42.5),
                'crop_mode': player.get('crop_mode', 'eyes'),
            })
    return result


def get_player_portraits(team_code):
    return _portraits().get(team_code, [])
