"""Locally embedded gag artwork for the separate Funny Version poster."""
import base64
import json
from functools import lru_cache
from pathlib import Path

ART_DIR = Path(__file__).resolve().parent / 'static' / 'funny-version'

@lru_cache(maxsize=1)
def _artwork():
    result = {}
    for team, entry in json.loads((ART_DIR / 'sources.json').read_text()).items():
        path = ART_DIR / entry['file']
        mime = {'.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.png': 'image/png',
                '.webp': 'image/webp', '.gif': 'image/gif'}[path.suffix.lower()]
        result[team] = [{**entry, 'image': f'data:{mime};base64,' + base64.b64encode(path.read_bytes()).decode('ascii')}]
    return result

def get_funny_portraits(team_code):
    return _artwork().get(team_code, [])
