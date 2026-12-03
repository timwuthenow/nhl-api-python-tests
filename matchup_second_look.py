"""Publish a saved decision version and inspect it against frozen forecast inputs."""
from datetime import datetime, timezone
import json
import math

from forecast_store import open_store
from matchup_decision import POLICY


def definitions():
    five = json.loads(POLICY.read_text())
    split = json.loads(POLICY.read_text())
    split["name"] = "PowerRankings favorite disagreement v1"
    split["decisions"]["review_code"]["expr"] = "if (model_home_pct >= 50) != (market_home_pct >= 50) then 2 else 0"
    return {1: split, 2: five}


def publication():
    with open_store() as db:
        rows = db("SELECT revision,version,changed FROM second_look_publications ORDER BY revision DESC LIMIT 8").fetchall()
        drafts = {version:json.loads(artifact) for version,artifact in db("SELECT version,artifact FROM second_look_drafts ORDER BY version DESC")}
    previous = rows[1][1] if len(rows) > 1 else 1
    return dict(drafts=drafts, previous=previous, revision=rows[0][0] if rows else 0, version=rows[0][1] if rows else 1, history=rows)


def publish(revision, version):
    if version < 1 or revision < 0:
        raise ValueError("Unknown policy version or revision.")
    with open_store() as db:
        if version > 2 and not db("SELECT version FROM second_look_drafts WHERE version=?", (version,)).fetchone():
            raise ValueError("Unknown policy version.")
        latest = db("SELECT revision,version FROM second_look_publications ORDER BY revision DESC LIMIT 1").fetchone()
        current, active = latest or (0, 1)
        if current != revision or active == version:
            raise ValueError("Policy changed. Refresh to see the active version.")
        inserted = db("INSERT INTO second_look_publications VALUES (?,?,?) ON CONFLICT DO NOTHING",
                      (current + 1, version, datetime.now(timezone.utc).isoformat())).rowcount
        if not inserted:
            raise ValueError("Policy changed. Refresh to see the active version.")


def assess(rows, version):
    if version > 2:
        from matchup_workshop import preview
        with open_store() as db:
            artifact = json.loads(db("SELECT artifact FROM second_look_drafts WHERE version=?", (version,)).fetchone()[0])
            results = {}
            for row in rows:
                result = preview(row, artifact)
                if result.get("payload") and row.get("recorded"):
                    stored = db("""SELECT response_body FROM second_look_executions WHERE
                                   version=? AND game_id=? AND recorded=? AND request_body=?""",
                                (version, row["game_id"], row["recorded"],
                                 json.dumps(result["payload"], sort_keys=True))).fetchone()
                    if stored:
                        result["receipt"] = json.loads(stored[0])["receipt"]
                results[row["game_id"]] = result
            return results
    definition = definitions()[version]
    results = {}
    with open_store() as db:
        for row in rows:
            if row["market_p"] is None:
                results[row["game_id"]] = dict(label="Insufficient data", reason="No saved pregame moneyline.", flagged=False)
                continue
            model, market = 100*row["model_p"], 100*row["market_p"]
            gap = abs(model-market)
            split = (model >= 50) != (market >= 50)
            code = 2 if split else int(version == 2 and gap >= 5)
            reason = ("The model and market pick different teams." if split else
                      "Same favorite. The gap meets the five-point threshold." if code else
                      "Same favorite. This version flags only different favorites." if version == 1 else
                      "Same favorite. The gap is below five points.")
            payload = dict(decision=definition, state=dict(model_home_pct=model, market_home_pct=market))
            receipt = None
            for body, trace in db("SELECT evidence,receipt FROM matchup_reviews WHERE game_id=? AND recorded=? AND observed=? AND policy=?",
                                  (row["game_id"], row["recorded"], row["observed"], definition["name"])):
                if json.loads(body) == payload:
                    data = json.loads(trace)
                    values = data.get("decisions", {})
                    if (values.get("review_code", {}).get("value") == code and
                            math.isclose(values.get("gap", {}).get("value", -1), gap, abs_tol=1e-6)):
                        receipt = data
                        break
            results[row["game_id"]] = dict(label="Second look" if code else "No flag", reason=reason,
                                           flagged=bool(code), gap=gap, model=model, market=market,
                                           payload=payload, receipt=receipt)
    return results
