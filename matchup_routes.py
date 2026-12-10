"""Matchup preview UI, deliberately separate from editorial power rankings."""
import os
import time
from datetime import datetime, date
from matchup_forecasts import EASTERN, forecast_records, slate_report
from matchup_recap import replay_recap
from matchup_comparison import comparison_table
from matchup_market import capture_market
from flask import Blueprint, render_template, request
from matchup_model import load_games, backtest, implied_odds, goalie_context

matchups = Blueprint('matchups', __name__)

@matchups.route('/matchups')
def index():
    today = datetime.now(EASTERN).date().isoformat()
    cutoff = request.args.get('date', today)
    home = away = result = evaluation = market = snapshot = None
    selected = daily = season = goalies = error = market_error = None
    slate = []
    stale = False
    try:
        cutoff = date.fromisoformat(cutoff).isoformat()
        snapshot, stale = load_games()
        records = forecast_records(snapshot, stale)
        if not stale:
            capture_market(snapshot, records)
        slate, daily, season = slate_report(snapshot, records, cutoff)
        # Existing scheduled team-pair links still open the corresponding game.
        selected = next((row for row in slate if row["result"] and (
            str(row["game"]["id"]) == request.args.get("game") or
            (row["result"]["home"], row["result"]["away"]) ==
            (request.args.get("home"), request.args.get("away")))), None)
        if selected:
            result = selected["result"]
            home, away = result["home"], result["away"]
            evaluation = backtest(snapshot["games"], min(cutoff, today))
        if result and cutoff == today:
            rows = goalie_context(int(time.time() // 900))
            if rows is not None:
                goalies = {team: sorted([r for r in rows if team in r.get("teamAbbrevs", "").split(",")], key=lambda r: r.get("gamesStarted", 0), reverse=True) for team in (home, away)}
        if result and (request.args.get('home_odds') or request.args.get('away_odds')):
            try:
                hi, ai = implied_odds(request.args.get('home_odds', '')), implied_odds(request.args.get('away_odds', ''))
                market = dict(home=hi/(hi+ai), away=ai/(hi+ai), overround=(hi+ai-1)*100,
                              difference=(result['home_win']-hi/(hi+ai))*100)
            except (ValueError, TypeError):
                market_error = 'Enter both prices from the same two-way moneyline market, using -100 or lower / +100 or higher.'
    except ValueError as exc:
        error = str(exc)
    from forecast_store import history_report
    from matchup_prompt import saved_prompt
    scheduled = {row["game"]["id"]: row for row in slate}
    goalie_rows = []
    scenario = saved_prompt(request.args.get("scenario"))
    selected_row = None
    if slate:
        for row in history_report()["games"]:
            fixture = scheduled.get(row["game_id"])
            if not fixture or fixture["recorded"] != row["recorded"] or str(row["day"]) != cutoff:
                continue
            saved = scenario.get(row["game_id"])
            row["custom"] = saved if saved and saved["recorded"] == row["recorded"] else None
            row["fixture"] = fixture
            goalie_rows.append(row)
            if fixture is selected:
                selected_row = row
    from matchup_second_look import assess, publication
    policy = publication()
    view_version = request.args.get("policy", type=int)
    if view_version not in (1, 2) and view_version not in policy["drafts"]:
        view_version = policy["version"]
    import json
    draft = policy["drafts"].get(view_version)
    decision_json = json.dumps(draft["definition"], indent=2) if draft else None
    alerts = assess(goalie_rows, view_version)
    for row in goalie_rows:
        row["alert"] = alerts[row["game_id"]]
    covered = {row["game_id"] for row in goalie_rows}
    remaining = [row for row in slate if row["game"]["id"] not in covered]
    return render_template('matchups.html', selected_row=selected_row, remaining=remaining,
                           policy=policy, view_version=view_version, alerts=alerts, decision_json=decision_json,
                           eligible=[r for r in goalie_rows if not r["superseded"]],
                           local_operator=local_operator(), has_key=bool(os.getenv("AITYX_API_KEY")),
                           scenario=scenario, comparison=comparison_table(goalie_rows,request.args,'asc'),
                           recap=replay_recap(slate), daily=daily, season=season, selected=selected,
                           eastern=EASTERN, home=home, away=away, cutoff=cutoff,
                           today=today, result=result, evaluation=evaluation, market=market,
                           goalies=goalies, market_error=market_error, error=error, stale=stale, slate=slate,
                           last_update=snapshot['fetched_at'] if snapshot else None)


@matchups.get('/matchups/history')
def history():
    from forecast_store import history_report
    from matchup_model import TEAMS
    team = request.args.get("team", "")
    season = request.args.get("season", "")
    report = history_report(team, season)
    from matchup_recap import weekly_tiebreaks, season_tiebreaks
    from matchup_rank_market import forward_results
    replay = season_tiebreaks(team, season)
    if replay and replay["rank_rule"]["demo"]:
        demo = replay["rank_rule"]["demo"]
        demo["games"] = forward_results(demo, report["games"])
    from matchup_nightly_totals import history as totals_history
    from matchup_rank_trial import history as rank_trial_history
    return render_template("matchup_history.html", rank_trial=rank_trial_history(report["games"],team,season), local_operator=local_operator(), has_key=bool(os.getenv("AITYX_API_KEY")), season_replay=replay, week=weekly_tiebreaks(team, season), totals=totals_history(report["games"]), report=report, comparison=comparison_table(report["games"],request.args,"desc"),
                           teams=TEAMS, team=team, season=season)


@matchups.route('/matchups/reviews', methods=['GET', 'POST'])
def reviews():
    import json
    from forecast_store import open_store
    from matchup_scenario import DEFAULT_CONDITION, combined_request
    from matchup_model import win_probabilities

    with open_store() as execute:
        runs = execute("""SELECT f.away,f.home,f.start_utc,r.executed,r.classification,
                                 r.policy,r.evidence,r.receipt,q.away_ml,q.home_ml,r.run_id,f.prediction
                          FROM matchup_reviews r JOIN matchup_forecasts f
                            ON r.game_id=f.game_id AND r.recorded=f.recorded
                          LEFT JOIN matchup_moneylines q ON
                            (f.game_id,f.start_utc,f.home,f.away,f.neutral,r.observed)=
                            (q.game_id,q.start_utc,q.home,q.away,q.neutral,q.observed)
                          ORDER BY r.executed DESC""").fetchall()
        questions = {run_id: dict(endpoint=endpoint, executed=executed, request=json.loads(body),
                                  status=status, response=response)
                     for run_id, endpoint, executed, body, status, response in execute(
                         "SELECT review_id,endpoint,executed,request_body,http_status,response_body FROM matchup_question_calls")}
        experiments = {}
        for rid, stamp, mode, payload, status, raw in execute(
                "SELECT review_id,executed,mode,request_body,http_status,response_body FROM matchup_scenario_runs ORDER BY executed DESC"):
            try:
                result = json.loads(raw)
            except ValueError:
                result = {}
            success = status == 200 and isinstance(result, dict) and not result.get("decision_error") and bool(result.get("receipt", {}).get("decisions"))
            experiments.setdefault(rid, []).append(dict(stamp=stamp, mode=mode, payload=json.loads(payload),
                status=status, raw=raw, success=success))
    cards = []
    for away, home, start, executed, label, policy, evidence, receipt, away_ml, home_ml, run_id, prediction in runs:
        trace = json.loads(receipt)
        body = json.loads(evidence)
        state = body["state"]
        home_model, home_market = state["model_home_pct"], state["market_home_pct"]
        base = json.loads(prediction)
        experiment = experiments.get(run_id, [])
        draft = None
        if run_id in questions:
            editing = request.method == "POST" and request.form.get("review_id") == run_id
            note = request.form.get("note", "") if editing else (experiment[0]["payload"]["state"]["scouting_note"] if experiment else "")
            value = request.form.get("deduction", "") if editing else "1"
            condition = request.form.get("condition", DEFAULT_CONDITION) if editing else DEFAULT_CONDITION
            rule = request.form.get("rule", "conditional") if editing else "conditional"
            draft = dict(note=note, value=value, condition=condition, rule=rule)
            try:
                try:
                    deduction = float(value)
                except ValueError:
                    raise ValueError("Enter a numeric goal deduction.") from None
                draft["payload"] = combined_request(body, questions[run_id]["request"]["questions"],
                                                    base["away_rate"], note, deduction, condition, rule)
                adjusted = max(0, base["away_rate"] - deduction * (0.5 if rule == "half" else 1))
                home_win, _, _ = win_probabilities(base["home_rate"], adjusted)
                draft.update(adjusted=adjusted, away_win=1-home_win)
            except ValueError as exc:
                draft["error"] = str(exc)
        cards.append(dict(run_id=run_id, experiment=experiment, draft=draft, base=base, away=away, home=home, day=datetime.fromisoformat(start.replace("Z", "+00:00")).astimezone(EASTERN).date(),
                          executed=datetime.fromisoformat(executed).astimezone(EASTERN).strftime("%b %d, %Y at %I:%M %p %Z"),
                          label=label, policy=policy, model=home_model, market=home_market,
                          gap=abs(home_model-home_market), away_ml=away_ml, home_ml=home_ml,
                          request_body=body, receipt=trace, question=questions.get(run_id)))
    return render_template("matchup_reviews.html", cards=cards)


def local_operator():
    from urllib.parse import urlsplit
    return (not os.getenv("RAILWAY_ENVIRONMENT_ID") and not os.getenv("MATCHUP_OPERATOR_TOKEN") and
            request.remote_addr in ("127.0.0.1","::1") and
            urlsplit(request.host_url).hostname in ("localhost","127.0.0.1","::1"))


@matchups.post('/matchups/custom-scenario')
def custom_scenario():
    import hmac
    import math
    import os
    from uuid import UUID
    from flask import jsonify, url_for
    from forecast_store import history_report
    from matchup_prompt import run_prompt

    if not request.is_json or request.headers.get("X-Scenario-Run") != "1":
        return jsonify(error="Submit the scenario from the Matchups page."), 400
    denied = operator_guard()
    if denied:
        return denied
    local = local_operator()
    key=os.getenv("AITYX_API_KEY") or (request.headers.get("X-Local-Aityx-Key") if local else None)
    if not key:
        return jsonify(error="Configure AITYX_API_KEY or supply a key in the local preview."),503
    import json
    from matchup_usage import UsageLimit
    if request.content_length is not None and request.content_length > 16384:
        return jsonify(error="Scenario request is too large."), 413
    raw = request.stream.read(16385)
    if len(raw) > 16384:
        return jsonify(error="Scenario request is too large."), 413
    try:
        form = json.loads(raw)
        if not isinstance(form, dict) or set(form) != {
                "batch", "date", "prompt", "scope", "amount", "snapshots", "permissions"}:
            return jsonify(error="Submit only the fields in the scoring form."), 400
        permissions = form["permissions"]
        if not isinstance(permissions, dict):
            raise ValueError()
        batch=str(UUID(form["batch"]))
        day=date.fromisoformat(form["date"]).isoformat()
        prompt=form["prompt"].strip()
        token = os.getenv("MATCHUP_OPERATOR_TOKEN")
        if token and token in prompt:
            return jsonify(error="Remove the operator token from the scenario text."), 400
        if isinstance(form["amount"], bool):
            raise ValueError()
        amount=float(form["amount"])
        scope=str(form["scope"])
        snapshots=form["snapshots"]
        if not isinstance(snapshots,list) or len(snapshots)>32 or not all(isinstance(x,str) and len(x)<=100 for x in snapshots):
            raise ValueError()
        if not prompt or len(prompt)>1200 or not math.isfinite(amount) or not 0 < amount <= 3:
            raise ValueError()
    except (KeyError,ValueError,AttributeError,TypeError,RecursionError,OverflowError):
        return jsonify(error="Enter a condition and a goal change greater than zero and at most three."),400
    rows=[r for r in history_report()["games"] if str(r["day"])==day and f'{r["game_id"]}/{r["recorded"]}' in snapshots and not r["superseded"]
          and (scope=="slate" or str(r["game_id"])==scope)]
    if not rows:
        return jsonify(error="No saved fixtures match this selection."),400
    try:
        run_prompt(batch, rows, prompt, amount, key, permissions)
    except UsageLimit as exc:
        return jsonify(error=str(exc)), 429, {"Retry-After": str(exc.retry_after)}
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    return jsonify(url=url_for("matchups.index",date=day,game=None if scope=="slate" else scope,
                               scenario=batch,_anchor="goalie-comparison" if scope=="slate" else "game-detail"))


def operator_guard():
    import hmac
    from flask import jsonify
    if request.headers.get("Sec-Fetch-Site") == "cross-site" or (
            request.headers.get("Origin") and request.headers["Origin"] != request.host_url.rstrip("/")
            and request.headers["Origin"] != "https://" + request.host):
        return jsonify(error="Submit the scenario from this service."), 403
    if not local_operator():
        expected=os.getenv("MATCHUP_OPERATOR_TOKEN","")
        if not expected or not hmac.compare_digest(expected.encode(),request.headers.get("X-Operator-Token","").encode()):
            return jsonify(error="A valid operator token is required on this service."),403
    return None


@matchups.post("/matchups/second-look/publication")
def publish_second_look():
    from flask import jsonify
    from matchup_second_look import publish
    if request.headers.get("X-Scenario-Run") != "1" or not request.is_json:
        return jsonify(error="Use the policy controls on Matchups."), 400
    denied = operator_guard()
    if denied:
        return denied
    import json
    raw = request.stream.read(1025)
    if len(raw) > 1024:
        return jsonify(error="Request too large."), 413
    try:
        values = json.loads(raw)
        if not isinstance(values, dict) or set(values) != {"revision", "version"} or any(type(x) != int for x in values.values()):
            raise ValueError()
    except ValueError:
        return jsonify(error="Invalid publication."), 400
    try:
        publish(values["revision"], values["version"])
    except ValueError as exc:
        return jsonify(error=str(exc)), 409
    return jsonify(saved=True)


@matchups.post("/matchups/second-look/drafts")
def author_second_look():
    import json
    import requests
    from flask import jsonify
    from matchup_usage import UsageLimit
    from matchup_workshop import create_draft
    if request.headers.get("X-Scenario-Run") != "1" or not request.is_json:
        return jsonify(error="Use the rule workshop."), 400
    denied = operator_guard()
    if denied:
        return denied
    raw = request.stream.read(4097)
    if len(raw) > 4096:
        return jsonify(error="Description too long."), 413
    try:
        fields = json.loads(raw)
        if not isinstance(fields, dict) or set(fields) != {"text","mode"}:
            raise ValueError("Enter a rule and an authoring method.")
        text = fields["text"]
        if not isinstance(text, str):
            raise ValueError("Enter a text description.")
        for secret in (os.getenv("MATCHUP_OPERATOR_TOKEN"), os.getenv("AITYX_API_KEY"), request.headers.get("X-Local-Aityx-Key")):
            if secret and secret in text:
                raise ValueError("Remove the credential from the rule.")
        key = os.getenv("AITYX_API_KEY") or (request.headers.get("X-Local-Aityx-Key") if local_operator() else None)
        version = create_draft(text, fields["mode"], key)
    except UsageLimit as exc:
        return jsonify(error=str(exc)), 429, {"Retry-After":str(exc.retry_after)}
    except requests.RequestException:
        return jsonify(error="Could not reach Aityx."), 502
    except (ValueError, RecursionError) as exc:
        return jsonify(error=str(exc)), 400
    return jsonify(version=version), 201

@matchups.post("/matchups/history/conditional-note")
def conditional_note():
    import json
    import requests
    from flask import jsonify
    from matchup_conditional import run_note
    from matchup_recap import season_tiebreaks
    from matchup_usage import UsageLimit
    if not request.is_json or request.headers.get("X-Scenario-Run") != "1":
        return jsonify(error="Use the scouting note form."), 400
    denied = operator_guard()
    if denied:
        return denied
    key = os.getenv("AITYX_API_KEY") or (request.headers.get("X-Local-Aityx-Key") if local_operator() else None)
    if not key:
        return jsonify(error="Configure the hockey service key or enter a one-run localhost key."), 503
    buf = request.stream.read(4097)
    if len(buf)>4096:
        return jsonify(error="Note too long."), 413
    try:
        form = json.loads(buf)
        if not isinstance(form,dict) or set(form)!={"game","note"}:
            raise ValueError()
        note = form["note"]
        if not isinstance(note,str) or not 1<=len(note.strip())<=600 or any(
                secret and secret in note for secret in (key,os.getenv("MATCHUP_OPERATOR_TOKEN"))):
            raise ValueError()
        row = next((r for r in season_tiebreaks()["splits"] if r["id"]==form["game"]),None)
        if not row:
            raise ValueError()
        return jsonify(run_note(row,note,key))
    except UsageLimit as exc:
        return jsonify(error=str(exc)), 429, {"Retry-After":str(exc.retry_after)}
    except requests.RequestException:
        return jsonify(error="Aityx request failed."), 502
    except (ValueError,KeyError,TypeError,RecursionError):
        return jsonify(error="Invalid note, game, or decision response."), 400


@matchups.get("/matchups/ranking-workshop")
def ranking_workshop():
    import json
    from matchup_rank_workshop import FIELDS, ROOT, evaluate
    custom = None
    error = None
    if request.args:
        try:
            custom = tuple(int(request.args[field]) for field in FIELDS)
            if min(custom) < 0 or max(custom) > 100 or sum(custom) != 100:
                raise ValueError
        except (KeyError, ValueError):
            custom = None
            error = "Enter six whole-number weights from 0 to 100 that add up to 100."
    report = evaluate(custom)
    receipt_files = {
        (27, 18, 25, 0, 10, 20): "rank-workshop-score-receipt.json",
        (15, 20, 25, 10, 10, 20): "rank-workshop-15-20-25-10-10-20-receipt.json",
    }
    filename = receipt_files.get(report["weights"])
    receipt = json.loads((ROOT / filename).read_text()) if filename else None
    return render_template("ranking_workshop.html", report=report, error=error,
                           receipt=receipt), 400 if error else 200


@matchups.get("/matchups/moneyline")
def season_moneyline():
    from matchup_season_money import report, season_games
    scope = request.args.get("scope", "all")
    if scope not in ("all", "locked", "replay"):
        scope = "all"
    return render_template("season_moneyline.html", scope=scope, data=report(season_games(), scope))


@matchups.get("/matchups/moneyline/weights")
def moneyline_weights():
    from matchup_weight_sweep import experiment
    from matchup_rank_trial import RETURN_WEIGHTS
    try:
        source=int(request.args.get("source",2))
        target=int(request.args.get("target",0))
        shift=int(request.args.get("shift",10))
        metric=request.args.get("metric","net")
        if metric not in ("net","hits"):
            raise ValueError("Choose return or correct picks.")
        report=experiment(source,target,shift,metric)
    except ValueError:
        return ("Invalid weight transfer. Choose distinct components and keep weights nonnegative.",400)
    return render_template("moneyline_weights.html",r=report,source=source,target=target,shift=shift,
                           metric=metric,weights=RETURN_WEIGHTS)
