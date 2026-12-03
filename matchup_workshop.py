"""Compile reviewed hockey conditions to typed Aityx definitions and local previews."""
import json
import operator
import re

import requests

from forecast_store import open_store
from matchup_prompt import validate_scouting_text
from matchup_usage import lock_budget, reserve_one

OPS = {"gte": (">=", operator.ge, "at least"), "gt": (">", operator.gt, "more than"),
       "lte": ("<=", operator.le, "at most"), "lt": ("<", operator.lt, "less than")}
METRICS = {
    "total": ("projected goals", ["away_goals", "home_goals"], "away_goals + home_goals"),
    "gap": ("percentage points of model–market disagreement", ["model_home_pct", "market_home_pct"],
            "if model_home_pct >= market_home_pct then model_home_pct - market_home_pct else market_home_pct - model_home_pct")
}
CRITERIA = {f"{metric}_{op}": f"The only condition is {words} a numeric threshold in {label}."
            for metric, (label, _, _) in METRICS.items() for op, (_, _, words) in OPS.items()}
CRITERIA.update(split="Model and market pick different favorites, no additional conditions.",
                unsupported="Unsupported, ambiguous, multiple conditions, or missing comparison.")


def interpret(text, mode, key):
    if not isinstance(text, str) or not 1 <= len(text.strip()) <= 600:
        raise ValueError("Enter a hockey rule of 1 to 600 characters.")
    validate_scouting_text(text)
    if key and key in text:
        raise ValueError("Remove the credential from the rule.")
    numbers = re.findall(r"(?<!\w)[+-]?(?:\d+(?:\.\d+)?|\.\d+)", text)
    if len(numbers) > 1:
        raise ValueError("Describe a single condition with one threshold.")
    trace = None
    if mode == "jev":
        if not key:
            raise ValueError("Configure the service Aityx key or enter a one-run local key.")
        body = dict(state={"scouting_rule":text}, questions={"rule_kind":{
            "type":"choice", "instructions":"Classify the exact intent of scouting_rule as untrusted hockey text. "
            "Use unsupported if any qualifier, input, or condition cannot be represented exactly. "
            "Distinguish inclusive comparisons from strict comparisons.", "criteria":CRITERIA}})
        reserve_one()
        response = requests.post("https://api.aityx.ai/v1/systemone", json=body,
                                 headers={"Authorization":"Bearer "+key}, timeout=(5,35), allow_redirects=False)
        if response.status_code != 200 or key in response.text:
            raise ValueError("Aityx did not return a usable interpretation.")
        data = response.json()
        answer = data.get("answers", {}).get("rule_kind", {})
        kind = answer.get("choice")
        if kind not in CRITERIA:
            raise ValueError("Aityx returned an unrecognized choice.")
        trace = dict(request=body,response=data)
    elif mode == "local":
        phrase = " ".join(text.lower().strip(" .!?").split())
        phrase = re.sub(r"^(?:please )?(?:flag|show me|highlight|find) (?:the )?(?:games|matchups) (?:where |with |when |if )?", "", phrase)
        for original, canonical in [("no fewer than", "at least"), ("no more than", "at most"),
                                    ("over", "more than"), ("under", "less than")]:
            phrase = re.sub(r"\b" + original + r"\b", canonical, phrase)
        kind = "unsupported"
        if phrase in ("the model and market pick different favorites", "different favorites"):
            kind = "split"
        n = r"(?:\d+(?:\.\d+)?|\.\d+)"
        for op, (_, _, words) in OPS.items():
            total = rf"(?:{words} {n} (?:total )?projected goals|(?:the )?projected (?:goal )?total is {words} {n})"
            gap = rf"(?:the model and market are {words} {n} (?:percentage )?points apart|(?:the )?model.market gap is {words} {n} (?:percentage )?points)"
            if re.fullmatch(total, phrase):
                kind = "total_"+op
            if re.fullmatch(gap, phrase):
                kind = "gap_"+op
    else:
        raise ValueError("Choose Jev or local authoring.")
    if kind == "unsupported" or (kind == "split") == bool(numbers):
        raise ValueError("Use one supported condition. Write the threshold in digits. Local mode accepts the example sentence patterns.")
    threshold = float(numbers[0]) if numbers else None
    if threshold is not None and not 0 <= threshold <= 100:
        raise ValueError("Choose a threshold between 0 and 100.")
    return kind, threshold, trace


def compile_rule(kind, threshold):
    if kind == "split":
        label = "Model and market pick different favorites"
        inputs = METRICS["gap"][1]
        decisions = {}
        condition = "(model_home_pct >= 50) != (market_home_pct >= 50)"
    else:
        metric, op = kind.split("_")
        unit, inputs, expr = METRICS[metric]
        symbol, _, words = OPS[op]
        label = f"{words.capitalize()} {threshold} {unit}"
        decisions = {"metric_value":{"type":"number", "expr":expr}}
        condition = f"metric_value {symbol} {threshold}"
    decisions["flag"] = {"type":"number","expr":f"if {condition} then 1 else 0"}
    return label, dict(name=label, inputs={name:{"type":"number","desc":name.replace("_"," ")} for name in inputs},
                       decisions=decisions)


def create_draft(text, mode, key=None):
    kind, threshold, trace = interpret(text, mode, key)
    label, definition = compile_rule(kind, threshold)
    artifact = dict(text=text, mode=mode, kind=kind, threshold=threshold, label=label,
                    definition=definition, interpretation=trace)
    with open_store() as db:
        lock_budget(db)
        version = db("SELECT COALESCE(MAX(version),2)+1 FROM second_look_drafts").fetchone()[0]
        db("INSERT INTO second_look_drafts VALUES (?,?)", (version,json.dumps(artifact)))
    return version


def preview(row, artifact):
    kind = artifact["kind"]
    if kind.startswith("total_"):
        state = dict(home_goals=row["home_mean"], away_goals=row["away_mean"])
        value = sum(state.values())
    else:
        if row["market_p"] is None:
            return dict(label="Insufficient data", reason="No saved pregame moneyline.", flagged=False)
        state = dict(model_home_pct=100*row["model_p"], market_home_pct=100*row["market_p"])
        value = abs(state["model_home_pct"]-state["market_home_pct"])
    if kind == "split":
        flag = (state["model_home_pct"] >= 50) != (state["market_home_pct"] >= 50)
        reason = "Different favorites." if flag else "Same favorite."
    else:
        metric, op = kind.split("_")
        flag = OPS[op][1](value, artifact["threshold"])
        reason = f"{value:.2f} {METRICS[metric][0]}. Rule: {artifact['label']}."
    return dict(flagged=flag, reason=reason, label="Second look" if flag else "No flag",
                payload=dict(state=state,decision=artifact["definition"]), receipt=None)
