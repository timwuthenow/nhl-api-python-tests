"""Operator-initiated market review of one saved pregame matchup."""
import argparse
from datetime import datetime, timezone
from getpass import getpass
import hashlib
import json
import os
from pathlib import Path
import sys

import requests
from forecast_store import history_report, open_store

POLICY = Path(__file__).parent / "decisions" / "market_review_v1.json"
LABELS = ("Similar probabilities", "Same favorite, gap of at least five points", "Different favorites")


def evaluate(row, key):
    definition = json.loads(POLICY.read_text())
    state = dict(model_home_pct=100*row["model_p"], market_home_pct=100*row["market_p"])
    evidence = dict(decision=definition, state=state)
    payload = json.dumps(evidence, sort_keys=True)
    run_id = hashlib.sha256(json.dumps([row["game_id"], row["recorded"], row["observed"], payload]).encode()).hexdigest()
    with open_store() as db:
        existing = db("SELECT classification FROM matchup_reviews WHERE run_id=?", (run_id,)).fetchone()
    if existing:
        return existing[0]
    from matchup_usage import reserve_one
    reserve_one()
    response = requests.post("https://api.aityx.ai/v1/systemone", json=evidence, timeout=(5, 25),
                             headers={"Authorization": "Bearer " + key}, allow_redirects=False)
    if response.status_code != 200:
        raise ValueError(f"Aityx returned HTTP {response.status_code}.")
    result = response.json()
    code = result.get("answers", {}).get("review_code", {}).get("number")
    gap = result.get("answers", {}).get("gap", {}).get("number")
    expected_gap = abs(state["model_home_pct"] - state["market_home_pct"])
    split = (row["model_p"] >= .5) != (row["market_p"] >= .5)
    expected = 2 if split else int(expected_gap >= 5)
    if (result.get("decision_error") or not result.get("receipt") or type(code) not in (int,float)
            or code != expected or type(gap) not in (int,float) or not abs(gap-expected_gap) < 0.0001):
        raise ValueError("Aityx returned an incomplete or inconsistent decision. No review was saved.")
    label = LABELS[int(code)]
    with open_store() as db:
        db("""INSERT INTO matchup_reviews VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT DO NOTHING""",
           (run_id,row["game_id"],row["recorded"],row["observed"],label,payload,
            json.dumps(result["receipt"]),datetime.now(timezone.utc).isoformat(),definition["name"]))
    return label


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("date", help="Slate date (YYYY-MM-DD)")
    parser.add_argument("home", help="Home team abbreviation")
    args = parser.parse_args()
    rows = [row for row in history_report(team=args.home.upper())["games"]
            if str(row["day"]) == args.date and row["home"] == args.home.upper()
            and row["market_p"] is not None and not row["superseded"]]
    if len(rows) != 1:
        parser.exit(1, "Select a date and home team with exactly one saved forecast and market quote.\n")
    key = os.environ.get("AITYX_API_KEY")
    if not key and sys.stdin.isatty():
        key = getpass("Aityx API key (hidden, this run only): ")
    if not key:
        parser.exit(1, "AITYX_API_KEY is required for a live run.\n")
    try:
        print(evaluate(rows[0], key))
    except (ValueError, requests.RequestException) as exc:
        parser.exit(1, f"Review failed: {exc}\n")


if __name__ == "__main__":
    main()
