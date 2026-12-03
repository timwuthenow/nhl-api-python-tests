# PowerRankings decision demo

Assessment of checkout `b546165`, December 3, 2026. The proposed first release adds one optional Decision Lab to the existing Flask deployment. Its acceptance test is that a reviewer can publish a second decision, see it appear in the navigation, and run it against the same slate while the application build ID stays fixed.

## What the current application already supplies

| Responsibility | Evidence in this checkout | Proposed owner |
|---|---|---|
| Raw observations | `last_10_fetcher.py` supplies recent games. `UltimateRankingsCalculator.get_nhl_standings`, `ranking_metrics.ObservedMetrics` and `special_teams.fetch_special_teams` collect standings, play-by-play and league reports. | Python ingests and validates once. Record source, game IDs, retrieval time and coverage. |
| Derived statistics | `ranking_metrics.parse_game` and `ObservedMetrics.team` aggregate five-on-five shots, goals, shooting and save percentages. `matchup_model.training_stats` derives team attack and defense inputs using games strictly before a selected date. | Python supplies typed, reusable features. This keeps statistical work common across decisions. |
| Estimated quantities | `matchup_model.predict` estimates goal rates from observed goals and a 12-game prior, then evaluates Poisson distributions. Its home, rest and tied-regulation adjustments are fixed assumptions. The v7 ranking path uses an explicit formula. | Version the predictor, its assumptions and its inputs together. A change to the meaning of its probabilities warrants separate evaluation. |
| Methodology | `ranking_metrics.performance_components` weights season points percentage 27%, recent points percentage 18%, capped margin score 25%, adjusted shot score 20% and special teams 10%. `special_teams.combined_special_teams` smooths each unit with 20 neutral opportunities. | Keep component calculations available locally. A named weight profile is sufficient for changing five constants. External execution earns its place when a reviewer can author, test and publish conditional policies. |
| Conditional logic | Shootouts contribute zero goal margin, margins cap at ±3, and missing shot coverage shrinks share toward 50. Season points percentage is neutral for an unplayed team. A played team missing its entire recent schedule causes the scorer to raise. | Preserve those distinctions in fixtures. Eligibility, minimum evidence, season-stage rules and watch preferences are candidates for executable policy. |
| Application and presentation | `app.create_app` registers elite ranking, refresh/status, Reddit output and API routes. `matchup_routes.index` serves a Jinja matchup preview. `rankings_jobs.RankingsJob` runs generation in a background thread. Docker/Gunicorn on Railway is the configured deployment, with one worker and four threads. | Flask owns authorization, rendering, subscriptions to enabled decisions and job orchestration. The decision provider receives validated facts and returns typed answers. |

Follow `elite_rankings_calculator.get_ultimate_rankings` for the published elite score. It can seed rows from a basic CSV, fetches current standings and schedules, prefetches game observations, calculates team scores, rounds to one decimal, sorts descending and persists the result. The older `app.update_rankings` and `nhl_rankings_calculator.RankingsCalculator` are separate paths. Method names for clutch, momentum and strength of schedule in the elite calculator do not establish a scoring dependency. Schedule adjustment is zero, the preseason blend passes through performance, and legacy expected-goals columns do not supply a verified xG model. The matchup predictor's expected goal counts are a different quantity from shot-quality xG.

## A baseline we can demonstrate

Nine local dated elite CSVs each contain 32 teams. October 4 has no model-version field, the next seven carry v6, and November 29 carries v7. These CSVs are outside Git tracking. The local SQLite rankings table held 32 rows at inspection. `DatabaseManager.save_rankings` replaces the previous rows for that ranking type. Play-by-play cache entries expire for corrections. Neither a date in a filename nor a current cache establishes exactly what was known before a historical game.

On `nhl_power_rankings_ultimate_20261129.csv`, rounding each exported performance score to one decimal reproduced all 32 published scores. As a sensitivity check, transfer ten percentage points from recent to season record. With all other components fixed, the candidate is the unrounded performance score plus 0.10 times (season points percentage minus recent points percentage), then rounded once. Both percentage fields use 0–100.

| Team | Published rank | Published score | Candidate rank | Candidate score |
|---|---:|---:|---:|---:|
| Carolina | 1 | 78.3 | 1 | 78.1 |
| Colorado | 2 | 65.7 | 3 | 64.4 |
| Minnesota | 3 | 65.7 | 2 | 65.9 |
| Vegas | 5 | 61.7 | 4 | 61.9 |

This offline arithmetic checks the export boundary. Full parity needs a replay through the real calculators. The November export contains ties at 65.7 and 44.1. The writer sorts only on rounded score. Store the original team order, observed tie order, pandas version and rounding semantics. For a candidate comparison, disclose a deterministic secondary key, such as baseline position. A different order inside a baseline tie deserves a distinct label in the UI.

**Baseline gate.** Freeze one complete run before introducing a provider. Retain the ordered basic rows, exact standings, schedule lists, raw game and special-team responses, missing-source flags, source times, code revision and dependency versions in a content-hashed manifest. Inject these at the existing fetch boundaries, use a temporary database, and run the existing calculator twice offline. Compare all 32 scores and positions exactly at the published precision, compare component values within a declared floating-point tolerance, and assert identical missing-field behavior. Include no games, partial coverage, OT/SO, capped margins, missing special teams, tied scores and an unavailable schedule. Run the same contexts through an external baseline definition before interpreting any candidate differences. Existing coverage includes `tests/test_ranking_metrics.py`, `test_special_teams.py`, `test_matchup_model.py` and `test_startup.py`. All 37 discovered tests passed in the local environment during this assessment.

## Decision contracts

Start with two context types and a small vocabulary of result displays. Each snapshot carries schema version, entity ID, season and phase, effective cutoff, observation and retrieval times, source versions and a hash. Use UTC instants for comparisons. Preserve the local game date for hockey scheduling. Declare units and nullable fields in the schema. A missing input carries a reason and its coverage.

| Context | First fields and extensions |
|---|---|
| Team v1 | Team, games played, season and last-ten points percentages, capped margin, adjusted shot share, special-teams score, shot coverage, and published rank with its own as-of time. Expose regulation/OT/SO counts before offering different win weights. |
| Matchup v1 | Game ID, scheduled UTC start, home, away, season, neutral site, latest eligible team snapshots, projected regulation goals per team, home win probability, training sample counts, model version and data age. Derive rest from earlier games. |
| Optional extensions | A preference profile supplies favorite teams, time zone and viewing window. A slate references matchup IDs so a comparison can consider competing games. Player context needs stable IDs, team affiliation and timestamped availability. Market observations need source, market definition, both prices and quote time. Historical context references prior snapshots. Expose uncertainty intervals only after estimating them. |

A proposed registry entry for the first card follows. Names and versions below belong to PowerRankings.

```json
{
  "id": "should-i-watch", "version": 1, "name": "Should I Watch?",
  "description": "Recommend games on the selected slate",
  "context": "matchup.v1", "inputSchema": "watch-input.v1",
  "required": ["homeWinProbability", "homeGoalRate", "awayGoalRate"],
  "optional": ["favoriteTeams", "startUtc", "viewingWindow"],
  "outputSchema": "recommendation.v1", "display": "score-card",
  "provider": "aityx", "definitionRef": "<retained artifact digest>",
  "trigger": "slate-refresh", "evaluation": "watch-scenarios.v1",
  "owner": "editor", "visibility": "demo", "enabled": true
}
```

The recommendation contract requires an outcome (watch, optional, skip or insufficient evidence), a nullable 0–100 score, factor codes linked to input fields, and a short explanation. For rankings, use a numeric score and factor contributions, then sort all teams together locally. Keep a small allowlist of display types, field selectors, triggers and schema versions. Validate units, finite numbers, enum values and required fields on both sides. A novel player feed, unsupported calculation or shot map requires development. Another decision using existing inputs and card types should require only a registry publication.

Store immutable decision revisions and an atomically updated active revision in durable storage read at runtime. Reuse SQLite for a single-instance demo after confirming the volume survives a Railway redeploy. Keep an append-only run record keyed by decision revision, definition digest, canonical input hash, predictor version and preference scope. One Flask blueprint can discover visible entries, submit a run and retrieve its status/result. Render the sidebar and cards from the registry. Never let a registry entry select executable Python, arbitrary URLs, templates or HTML.

## Aityx integration evidence and remaining checks

The local retention demo issues a bearer-authenticated JSON POST to `https://api.aityx.ai/v1/systemone`. It sends `{questions,state}` for interpretation and `{decision,state}` for explicit logic, reads typed answers and a receipt, and checks both HTTP failure and `decision_error`. Another local project supplies a TypeScript client and an example of selectable decision tables. These are client implementation references. This assessment made no authenticated provider call. The source files are `retention-demo/server.mjs` in the `aityx` project and `packages/aityx_js/src/client.ts` in `aityx-demos`.

Aletyx documents generation from questions or documents, identified decision definitions, validated inputs and evaluation receipts. Its preview terms place long-term retention with the customer. Repeating a prompt after cache expiry can generate a different definition. Store the exact published artifact and receipt. The public preview description also supports typed numeric decisions and execution traces. [Preview terms](https://aletyx.com/legal/aityx-terms/) · [Product announcement](https://aletyx.com/news/aityx-launches-technology-preview/)

Implement one server-side adapter with an application contract of `execute(definition, validated_state) → answers, receipt, diagnostics`. First verify one retained hockey definition twice on identical input, one missing-field case, and one changed input. Check typed answers, trace availability, precision, latency, billable usage and which fields in a receipt are stable. Keep raw receipts and map stable evidence into the UI. The known explicit-definition request removes a dependency on a hosted model catalog. Hosted edit/publish APIs, durable provider IDs, account permissions, batch semantics, payload ceilings, quotas and idempotency guarantees still need account-specific verification. Keep authoring, version selection and rollback in the application until a tested provider contract supports delegating them.

Cache successful validated responses by run key, coalesce concurrent duplicate requests, and precompute shared slate decisions. A short web request can return a pending run while a background job uses bounded connect/read timeouts. Classify bad credentials, malformed answers and insufficient credit separately from transient errors. Honor server backoff and limit concurrency. Retry ambiguous paid submissions only with verified idempotency or an explicit rerun. On outage, show a timestamped prior result for the exact snapshot if available, otherwise show unavailable. Never label a stored receipt as a fresh execution.

## What to build and what each decision needs

| Decision | First usable result | Further evidence required |
|---|---|---|
| Game Watchability | Use predicted balance and combined goal rates on a frozen slate. Show how a favorite-team or viewing-window rule changes one game. Score the slate once per distinct preference profile. | Tag rivalries with provenance. Playoff leverage requires a standings/scenario model. The current matchup page rejects future selected dates, so construct upcoming contexts with a separate observation cutoff. |
| Ranking anomaly | Compare season standing and recent form against rank. Report the gap, source coverage and which component moves the team when varied. | Define ties and score thresholds. Label over/underperformance as a policy interpretation. |
| Prediction reliability | Use data age, game counts and missing inputs to record, review, defer or reject a forecast. | Current goalie summaries are team usage. Confirmed starters, lineup news, calibrated intervals and independent-model disagreement need additional sources or models. |
| Market comparison | Reuse `implied_odds` and the two-way normalization already in `matchup_routes.index`. Persist both same-book prices, timestamp and settlement convention, then compare with `predict.home_win`. | Acquire historical quotes with suitable rights. Freeze quotes and forecasts pregame. Track paper results, Brier, log loss and reliability bins against the de-vigged market on identical games. The editorial ranking score has no probability interpretation. |
| Daily digest | Group validated receipts by date and order watch recommendations, anomalies and evidence gaps. Link each claim to its input snapshot. | Cross-game ordering needs a complete slate and consistent policy versions. Missing runs must remain visible. |

For the Workshop, resolve a natural-language request against an input catalog first. For “more five-on-five xG and less credit for shootout wins,” flag the absent shot-quality xG feed and identify which outcome counts are available. Generate a candidate definition, validate contracts, show a structured diff, run boundary scenarios and compare on a frozen cohort. An editor publishes a version or forks it with parent revision, ownership and visibility. Rollback changes the active reference. User accounts, sharing permissions, fixtures, a difference viewer and publication history belong to PowerRankings. A generated definition remains a draft until it passes review.

## Evaluation and operating cost

Replay each policy against the same immutable cohort. Join rankings by their publication time as well as the game's cutoff. A corrected final schedule filtered by date can still contain later corrections. Mark reconstructed runs as exploratory. For forward evaluation, freeze model and policy before the evaluation window, record every eligible game and every abstention before puck drop, then attach outcomes later. Report rank deltas, ties, top-five turnover, one-factor sensitivity and factor changes. Report forecast Brier/log loss and calibration only for probability outputs, alongside coverage, sample size, market and fixed-home baselines. Compare accepted forecasts on matched games and disclose selection effects. Track execution cost and latency separately. Last season's exact daily ranking history requires point-in-time inputs or archived releases for those dates. The nine exports support selected comparisons.

Assume 32 teams, eight games on an illustrative day, three decisions per game and two ranking policies. At one request per entity and policy, daily volume is 64 team evaluations plus 24 game evaluations. A single external candidate beside the existing local baseline halves the external ranking count to 32. An illustrative 180-day daily replay of two policies takes 11,520 team evaluations. Three policies over G actual scheduled games take 3G evaluations. U distinct ranking policies cost 32U per fresh snapshot. Comparing two uncached watch policies on eight games takes 16 calls. Multiply only personalized decisions by distinct preference inputs, and count cache misses separately from page views. Schedule after source refresh, invalidate on corrected input or publication, and queue historical work outside web requests. Measure receipt sizes and reserve durable storage proportional to distinct runs × mean retained bytes.

The publisher distinguishes execution from question-based usage and charges repeated question calls at the question rate. A current numerical rate card could not be verified from the public pricing page in this assessment. Estimate cost as the sum over call types of billable units × account rate, including authoring, plus persistent storage and hosting. Capture actual usage for one slate before extrapolating to a season. Use individual requests until batch billing and response mapping have been verified. [Publisher billing terms](https://aletyx.com/legal/aityx-terms/)

## Implementation sequence and demo acceptance

Effort estimates assume one engineer, an approved preview account and access to durable storage.

1. **Freeze evidence and verify execution, 1–2 days.** Capture a complete rankings fixture and a pregame slate. Pass offline parity and the authenticated adapter checks. Confirm storage persistence and the account rate card.
2. **Ship the first Decision Lab, 2–4 days.** Add the registry, one blueprint, one card and one background runner. Publish Watchability. With the same build running, register a second matchup decision, such as Prediction Reliability, using the same card contract. Demonstrate discovery, distinct outcomes, receipt inspection, disabling and rollback. A weight change alone would only demonstrate configuration.
3. **Compare ranking methodologies, 2–4 days.** Add the team context and ranked-table renderer once. Match baseline outputs, then publish the season-heavy candidate and compare all 32 teams. Show the factor delta for Minnesota and Colorado. Keep the editorial ranking publication under its existing refresh workflow.
4. **Extend after the demo, roughly 1–3 weeks depending on account and feed access.** Add Workshop drafting and approval, private forks, forward evaluation and a daily digest. Scope licensed odds and historical reconstruction separately once source coverage and costs are known.

For a live audience, freeze the slate and show its timestamp. Display the build revision, snapshot hash and decision revision before and after publication. A changed card on an identical snapshot demonstrates policy evolution. A newly registered decision appearing in the sidebar and executing on the same build demonstrates the broader extensibility claim.
