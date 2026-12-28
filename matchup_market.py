"""Capture the first observed pregame DraftKings two-way NHL moneyline via ESPN."""
from datetime import datetime, timezone
import logging
from zoneinfo import ZoneInfo

import requests

from forecast_store import open_store
from matchup_model import implied_odds

SCOREBOARD = "https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/scoreboard"
ESPN_CODES = {"NJ": "NJD", "SJ": "SJS", "LA": "LAK", "TB": "TBL", "UTAH": "UTA"}


def instant(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def paired_quotes(events, observed):
    for event in events:
        for game in event.get("competitions", []):
            if game.get("status", {}).get("type", {}).get("state") != "pre":
                continue
            for offer in game.get("odds") or []:
                if offer.get("provider", {}).get("name") != "DraftKings":
                    continue
                try:
                    start = instant(game["date"])
                    teams = {side["homeAway"]: side["team"]["abbreviation"] for side in game["competitors"]}
                    home, away = (ESPN_CODES.get(code, code) for code in (teams["home"], teams["away"]))
                    moneyline = offer["moneyline"]
                    home_ml, away_ml = (int(moneyline[side]["close"]["odds"]) for side in ("home", "away"))
                    implied_odds(home_ml)
                    implied_odds(away_ml)
                    if observed < start:
                        yield (start, home, away), (home_ml, away_ml, str(event["id"]))
                except (AttributeError, KeyError, TypeError, ValueError):
                    continue


def capture_market(snapshot, records):
    now = datetime.now(timezone.utc)
    day = now.astimezone(ZoneInfo("America/New_York")).date()
    eligible = {game["id"] for game in snapshot["games"] if game["gameDate"] == day.isoformat()
                and game.get("gameState") in ("FUT", "PRE") and game.get("gameScheduleState", "OK") == "OK"}
    with open_store() as execute:
        saved = set(execute("SELECT game_id,start_utc,home,away,neutral FROM matchup_moneylines"))
    pending = {(instant(start), home, away): (gid, start, home, away, neutral)
               for gid, start, home, away, neutral, model in records
               if gid in eligible and instant(start) > now and (gid, start, home, away, neutral) not in saved}
    if not pending:
        return
    try:
        response = requests.get(SCOREBOARD, params={"dates": day.strftime("%Y%m%d")}, timeout=5)
        response.raise_for_status()
        events = response.json()["events"]
    except (requests.RequestException, ValueError, KeyError) as exc:
        logging.getLogger(__name__).warning("Moneyline capture unavailable: %s", exc)
        return
    observed = datetime.now(timezone.utc)
    quotes = dict(paired_quotes(events, observed))
    unmatched = pending.keys() - quotes.keys()
    if unmatched:
        logging.getLogger(__name__).warning(
            "Missing pregame DraftKings matches for %s: %d pending, %d ESPN events, "
            "%d valid pairs, unmatched NHL game IDs %s", day, len(pending), len(events),
            len(quotes), sorted(pending[k][0] for k in unmatched))
    with open_store() as execute:
        for identity, quote in quotes.items():
            if identity in pending:
                execute("""INSERT INTO matchup_moneylines VALUES (?,?,?,?,?,?,?,?,?,?)
                           ON CONFLICT DO NOTHING""",
                        (*pending[identity], *quote, "DraftKings via ESPN", observed.isoformat()))
