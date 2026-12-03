# NHL Power Rankings

A Flask-based web application that calculates and displays NHL team power rankings based on recent performance, statistical analysis, and season standings. The rankings update automatically every 30 minutes using the official NHL Stats API. I built this as a learn Python and the NHL APIs project since I partake in Reddit's NHL Powerrankings. I figured being someone who works in Open Source Software, this is a great way for transparency for how my methods work this year. 

## 2026–27 season

Season settings live in `season_config.py`; the last-10 schedule fetcher uses that
season ID.
The defending-champion label is Carolina, as supplied by the rankings author.

Elite scores start from the user-supplied preseason Stanley Cup odds in
`preseason_ratings.py`. Odds are ordered from shortest to longest; average tied
ranks map linearly from 65 to 35. This deliberately uses market order rather than
claiming Cup probabilities are regular-season win probabilities. The scale is a
simple modeling choice, not a fitted or backtested estimate.

`score = preseason_score * (1 - weight) + performance_score * weight`, where
`weight = min(games_played / 10, 1)`. At one game the preseason share is 90%, at
five it is 50%, and at ten it is zero. Opponent strength uses the same blend based
on each opponent's games played. A team at ten games has no direct preseason
weight, though opponents with fewer games may still influence its schedule score.
Teams with zero games in current standings receive their preseason seed.

Optional `PRESEASON_SCORE_ADJUSTMENTS` apply only to the starting score and fade
out with it. Use them only for news not already priced into the supplied odds.
For example, `{"FLA": -3.0}` is a subjective three-point starting-score downgrade,
not an estimated injury effect or three rank positions. The default is empty
because the supplied odds' timing relative to Barkov's injury is unknown.

The page shows the preseason weight and provides odds, starting score, and manual
adjustment in each team's expanded details. Actual records and goal totals stay
unchanged. The original calculator and manually pasted Reddit rankings retain
their scoring. This reduces score extremes, not necessarily rank movement.

## Features

- Real-time power rankings calculation
- Weighted scoring system considering:
  - Recent performance (last 14 days)
  - Season standings
  - Special teams performance
  - Goal and shot differentials
  - Quality wins (comebacks, close games)
  - Road performance
- Automatic updates every 30 minutes
- Mobile-responsive web interface
- Color-coded rankings (top 3 teams in green, bottom 3 in red)
- Manual refresh capability

## NHL API Integration

This project uses the unofficial NHL Stats API endpoints:

```
Base URL: https://statsapi.web.nhl.com/api/v1
```

Key endpoints used:
- Team Stats: `/teams/{teamId}/stats`
- Schedule: `/schedule?teamId={teamId}&startDate={date}&endDate={date}`
- Game Details: `/game/{gameId}/feed/live`

Note: While these APIs are publicly available, they are not officially documented by the NHL. The endpoints may change without notice.

## Setup Instructions

### Prerequisites

- Python 3.9+
- pip
- Virtual environment (recommended)

### Local Development Setup

1. Clone the repository:
```bash
https://github.com/timwuthenow/nhl-api-pyton-tests.git
cd nhl-power-rankings
```

2. Create and activate virtual environment:
```bash
python -m venv .venv

# On Windows:
.venv\Scripts\activate
# On Mac/Linux:
source .venv/bin/activate
```

3. Install dependencies:
```bash
pip install -r requirements.txt
python -m playwright install chromium
```

The rankings PNG exporter needs Chromium. On Linux, use
`python -m playwright install --with-deps chromium` to install its system libraries too.

4. Generate a secret key:
```bash
python generate_key.py
```

5. Create `.env` file (on Mac you can't use port 5000 which is fun so I use 5002):
```
FLASK_ENV=development
PORT=5002
UPDATE_INTERVAL_MINUTES=30
LOG_LEVEL=INFO
SECRET_KEY=<your-generated-key>
```

6. Run the application:
```bash
python app.py
```

The application will be available at `http://localhost:5002`

### Deployment

This application can be deployed to Railway:

1. Create a Railway account
2. Connect your GitHub repository
3. Set environment variables in Railway dashboard:
```
FLASK_ENV=production
PORT=5002
UPDATE_INTERVAL_MINUTES=30
LOG_LEVEL=INFO
SECRET_KEY=<your-generated-key>
```

## Project Structure

```
nhl-rankings/
│
├── app.py                      # Main Flask application
├── config.py                   # Configuration settings
├── nhl_rankings_calculator.py  # Rankings calculation logic
├── nhl_game_processor.py       # Game data processing
├── nhl_stats_fetcher.py       # NHL API interaction
│
├── templates/
│   ├── base.html              # Base template
│   └── rankings.html          # Rankings display template
│
├── static/                     # Static assets
│   ├── css/
│   └── js/
│
├── requirements.txt           # Python dependencies
├── Procfile                  # Deployment configuration
├── .env                      # Local environment variables
└── .gitignore
```

## Ranking Algorithm

The power rankings are calculated using a weighted scoring system:

1. Recent Performance (75 points max):
   - Points percentage in last 14 days
   - Road wins bonus

2. Season Impact (25 points max):
   - Regulation wins (2.0x weight)
   - Overtime wins (1.5x weight)
   - Shootout wins (1.0x weight)

3. Performance Metrics (50 points max):
   - Goal differential per game
   - Shot differential per game
   - Save percentage above 85%
   - Shooting percentage above 8%

4. Special Teams (30 points max):
   - Power play efficiency
   - Penalty kill efficiency

5. Quality Wins (20 points max):
   - Close game performance
   - Comeback wins
   - First goal percentage

## API Response Examples

### Team Stats Response
```json
{
  "stats": [{
    "type": {
      "displayName": "statsSingleSeason"
    },
    "splits": [{
      "stat": {
        "gamesPlayed": 82,
        "wins": 50,
        "losses": 25,
        "ot": 7,
        "pts": 107,
        "ptPctg": "65.2",
        "goalsPerGame": 3.562,
        "goalsAgainst": 2.562
        // ... additional stats
      }
    }]
  }]
}
```

### Game Data Response
```json
{
  "gameData": {
    "status": {
      "detailedState": "Final"
    },
    "teams": {
      "away": {
        "id": 123,
        "name": "Team Name"
      },
      "home": {
        "id": 456,
        "name": "Team Name"
      }
    }
  },
  "liveData": {
    "boxscore": {
      "teams": {
        "away": {
          "teamStats": {
            "teamSkaterStats": {
              "goals": 3,
              "shots": 30,
              "powerPlayGoals": 1,
              "powerPlayOpportunities": 4
              // ... additional stats
            }
          }
        }
      }
    }
  }
}
```

## Contributing

Contributions are welcome! Please feel free to submit a Pull Request.

## License

This project is licensed under the MIT License - see the LICENSE file for details.
![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)

## Acknowledgments

- NHL Stats API (unofficial)
- Team logos provided by NHL
- Rankings algorithm inspired by various sports analytics approaches

## Disclaimer

This project is not affiliated with or endorsed by the National Hockey League (NHL).
Team logos and statistics are property of the NHL and their respective teams.
## ai-slop-poster player portraits

All 32 teams use official NHL headshots, with wider crops for selected hockey smiles. Player choices, original
source URLs, and per-player crop positions are in
`static/player-portraits/sources.json`; the unmodified PNGs are stored beside it.
`player_portraits.py` embeds these files for reliable page and export rendering.
The crops and monochrome effect are CSS only. Unknown teams retain their logo
layout. Florida uses Brady and Matthew Tkachuk; Vegas uses Marner and Carolina Martinook.
The named preview is `output/ai-slop-poster.png`; image downloads use the
`ai-slop-poster` prefix.
Restart the server after changing the portrait selections or files.

### Funny Version

The Reddit poster’s version picker defaults to **Funny Version**, with a gag for all 32 teams. Choose **AI Slop Poster — players** for the original player-photo edition. PNG downloads use `funny-version-…png` or `ai-slop-poster-…png` accordingly.

Funny Version uses downloaded raster photos and meme/product images for all 32 teams. Images and captions live in `static/funny-version/`; `sources.json` records the original image URLs and source pages. Carolina uses “Tropical Depressions.” Framing is CSS only and the player edition is unchanged. The older SVG doodles are kept but are not selected. Restart the app after changing cached images.

### Ranking model v2

The performance score uses 45% points percentage, 35% capped goal margin per game, and 20% observed five-on-five shot share over the last 10 completed regular-season games. Each game’s margin is capped at ±3; shootout bonus goals are excluded. Average opponent strength adds at most ±5 performance points. The existing preseason seed fades out by season game 10. Weights are heuristic, not backtested or calibrated.

`ranking_metrics.py` fetches official NHL play-by-play once per game per refresh, paces requests and retries transient/rate-limit errors. Five-on-five shots include goals; special teams, empty nets, and shootouts are excluded. Event shot totals must match the official totals before a game is accepted. The page displays coverage and uses a neutral shot score if the complete window is unavailable. PDO is calculated from pooled shooting and save percentages and shown for context only. Simulated xG, Corsi, Fenwick, and duplicate goal/result bonuses have been removed from scoring. The elite page withholds old PP/PK percentages because their underlying opportunity counts were incorrect.

### Ranking model v3 (current)

Schedule adjustment is disabled for every team; schedule grades remain informational. Scoring is exactly 45% record, 35% capped goal margin, and 20% five-on-five shot share, followed by the existing preseason blend. This supersedes v2’s schedule bonus/penalty. Official NHL `powerplay` and `penaltykill` reports supply season-to-date PP, PK, net PP and net PK using actual opportunities. Net PP subtracts shorthanded goals allowed; net PK credits shorthanded goals scored. These are displayed as context only to avoid scoring the same goals again. Missing or mismatched reports show unavailable.

### Ranking model v4 (current)

Preseason weighting is disabled for all teams, including opponent-strength context. Saved Cup odds remain reference-only. Final score equals the rounded performance score: 45% record, 35% capped goal margin and 20% observed five-on-five shot share. Schedule and special teams remain informational. Unplayed teams receive a neutral 50. This supersedes the preseason blending described above.

### Ranking model v5 (current)

Weights are now 45% record, 20% capped goal margin, 20% five-on-five shot share, and 15% combined net special teams. Preseason and schedule still have zero influence. The official season-to-date net PP and net PK rates are smoothed separately with 20 neutral opportunities at fixed 20%/80% reference rates, then summed. The score is `clip(50 + 2*(smoothed_combined - 100), 0, 100)`. Missing units contribute their neutral reference. Raw combined rates and the actual score contribution are displayed. Goal-margin weight was reduced from 35% to 20% to limit overlapping goal credit; this remains a heuristic, not a calibrated model.

### Ranking model v6 (current)

Weights: 45% record, 25% capped goal margin, 20% five-on-five shot share, 10% combined net special teams. Preseason and schedule remain disabled. Verified partial shot logs are retained: scoring shot share = `50 + (observed_share - 50) * verified_games / total_games`. Full coverage is unchanged; no usable shots stays neutral. PDO and shooting/save percentages describe only the verified sample and are labeled partial when appropriate. The bad event feed remains excluded. This coverage adjustment is a simple heuristic, not a statistical confidence interval.

The same-game 10%/15% comparison is saved in `output/special-teams-weight-comparison.json`; the 15% case assigns 20% to margin, while the 10% case assigns 25%. Both use the corrected partial-data treatment and identical game inputs.

### Experimental matchup model v1

Open `/matchups` for scheduled or hypothetical matchups, full-game win probabilities and zero-margin American moneylines. This is independent of ranking v6. Official 32-team schedules are cached for 15 minutes in `output/matchup_schedule.json`; failed refreshes visibly fall back to the previous complete snapshot. Current official goalie summary statistics are descriptive only; starters are not inferred.

The model uses independent Poisson regulation goal counts, removes OT/SO deciding goals from training, and splits regulation ties 50/50. Team attack/defense rates shrink with 12 league-average games; the league mean shrinks toward 3.0 with 100 team-games. Opposing attack and defense multiply relative to that mean. Home/away multipliers are 1.05/0.95, and back-to-back offense is multiplied by 0.96. All constants are heuristics. Empty-net effects, starter/injury adjustments, xG, travel and opponent strength are not yet modeled. Future dates are disabled because future rest/results are unknown.

Historical checks predict each game using strictly earlier dates and require three prior games for both teams. The page reports Brier score, log loss and accuracy against fixed baselines. These short current-season checks are not evidence of calibration or betting profitability. Optional manually entered two-sided odds are converted to implied probabilities and proportionally normalized to remove overround; displayed differences are not validated edges. No paid odds provider or credentials are required.

### Refresh performance

Elite refreshes collect team schedules once, deduplicate their game IDs and prefetch play-by-play with four reusable worker threads. Initial request starts are paced at two per second across the pool, with existing retry/backoff behavior. Each worker owns its HTTP session. Both teams reuse the same parsed game. Validated completed-game payloads are cached in `output/observed-games/` for six hours, then refetched for stat corrections; invalid or failed responses are never persisted. Scoring and database writes remain sequential, with unchanged v6 weights. The previous implementation already deduplicated games within a refresh; disk caching now also avoids repeated downloads across refreshes.

### Ranking model v7 (current)

The 45% record component now blends 60% official full-season points percentage and 40% last-ten points percentage: 27% season record + 18% recent record in the overall score. Last-ten capped margin (25%), observed shot share (20%), and season net special teams (10%) are unchanged. Unplayed teams use neutral 50% record. Team details expose both percentages and their separate contributions. Season record includes the recent games; this intentionally emphasizes recent performance, rather than treating the windows as independent samples.

Schedule requests now run in a bounded four-worker pool, each with its own session, before the existing deduplicated, rate-paced game-log pool. Score calculation and database writes remain sequential. The six-hour validated game cache remains in effect.

### Railway startup and background updates

Deploy with `gunicorn --config gunicorn.conf.py app:app` (the Dockerfile, Procfile and Railway TOML share this command). Configuration uses one process, four threads, Railway's `PORT`, no preload and a 600-second timeout. Keep one process: background refresh status and duplicate-job protection are process-local.

Startup performs no NHL connectivity probe or synchronous rankings generation. Missing/outdated elite rankings initialize in one background job; `/health` responds while it runs and includes the job state. The elite page shows a loading/retry screen until current-model rankings are available. Manual refresh returns HTTP 202; clients poll `/api/rankings-refresh-status` for `running`, `complete` or `failed`. Existing valid rankings stay visible during manual refresh. External scripts that previously expected the completed rankings in the POST response must poll for completion instead.

For the Railway worker-timeout loop, deploy these changes and remove any dashboard Start Command override or set it to the shared command above. A dashboard override or old deployed revision can bypass repository settings. Verify `/health` returns 200 during a cold start and that the background job eventually completes. Local changes do not update the deployed Railway service until pushed/deployed. Persistent storage is optional for boot safety but avoids rebuilding rankings after ephemeral storage is replaced; configure storage separately if needed.

### Nightly matchup forecasts

Open `/matchups` for today's official NHL regular-season slate in Eastern time. Select a date to review results or a game to inspect its probabilities and inputs. The production Gunicorn worker checks the schedule on startup and every 15 minutes. Visiting the page also checks today's slate. A fresh schedule can record each game's first forecast before its scheduled start. Rescheduled fixtures get a new forecast identity. Final scores from the NHL settle the recorded picks on the next schedule refresh.

Forecasts default to `output/matchup_forecasts.sqlite3`. Set `MATCHUP_FORECAST_DB` to a file on a persistent Railway volume to keep the season record across deployments. Historical estimates for games missed before startup or during downtime are displayed separately and excluded from recorded accuracy, Brier score and log loss.

The slate and game detail show each team's projected regulation goals. Forecast History reads saved predictions and settled scores without contacting the NHL. It grades goal error against the regulation score, removing the deciding overtime or shootout goal. The history includes only genuine pregame records.

For PostgreSQL on Railway, set the **web service** variable `MATCHUP_DATABASE_URL` to the existing Postgres service's `DATABASE_URL` reference (for a service named Postgres, `${{Postgres.DATABASE_URL}}`). The app also recognizes `DATABASE_URL`. When neither is set, local development uses SQLite. The foreground app and Gunicorn's capture job use the same store. The database role needs permission to create and update the two matchup tables. To transfer an existing SQLite archive, run `python forecast_store.py output/matchup_forecasts.sqlite3` in an environment with that file and the destination Postgres connection configured. Imports are repeatable and preserve already-saved forecasts.

Forecast History also compares full-game model and market win probabilities. The capture job and Matchups page check ESPN's NHL scoreboard for DraftKings prices on fixtures with a recorded forecast. The first complete pair collected before scheduled puck drop is retained with its observation time. Both feeds must identify the same teams, venue assignment and start time, and both must still show a pregame fixture. The market home probability is the home implied probability divided by the sum of both implied probabilities. Nightly and season totals use the same settled fixtures for both predictors and separate model revisions. Source outages and missing lines leave a visible gap. Manually entered preview prices and reconstructed forecasts do not enter this benchmark.

### Previous results and Aityx market review

Select a completed slate from Forecast History. Games without a recorded pregame prediction appear as reconstructions using strictly earlier game dates. The December 2, 2026 example includes linked archived two-way moneylines for its three games. Replays are excluded from the forward season totals.

Run one operator-initiated Aityx review of a saved forecast and its paired quote:

```sh
.venv/bin/python matchup_decision.py 2026-12-03 TOR
```

The local terminal prompts privately for the key when no server-side `AITYX_API_KEY` is configured. On Railway set that variable on the web service, seal it, and deploy the change. Run `python matchup_decision.py 2026-12-03 TOR` inside the deployed service. With a shared PostgreSQL archive the result appears in Forecast History. Use a service-specific key where available. Keep the key out of the repository, browser and command arguments.

The command submits two win percentages and the checked-in market review policy to Aityx System One. The proposed v1 rule flags different favorites first, then same-favorite disagreements of at least five percentage points. This threshold is an editorial review choice. The archive retains the submitted definition, inputs, provider receipt and classification. Repeating a successful review reuses its stored result. A page view never initiates a paid Aityx call.

The combined-call section on Aityx Reviews shows the exact Jev questions, decision, shared state, mode header, HTTP status and complete response. The goalie what-if form previews both possible readings locally. To execute a personalized draft once, use the command shown beneath the form with the desired note and deduction. Only the operator command calls Aityx. A partial response with Jev answers and a decision error is retained alongside successful attempts.

### Goalie-aware forecasts

The nightly slate and Forecast History compare the frozen goal-rate baseline with a separate Aityx policy (`decisions/goalie_aware_v1.json`). The December 3 run used the supplied MoneyPuck.com snapshot in `goalie_starters/2026-12-03.json`. “Likely” remains distinct from confirmed. A dated starter file can be supplied for subsequent slates in the same format using `GOALIE_STARTERS_DIR`. Otherwise the app checks NHL pregame boxscores for explicit starter flags. The source feed can lack those flags before puck drop.

Gunicorn's existing 15-minute job evaluates upcoming games within an hour of puck drop when the service has its own `AITYX_API_KEY`. It waits until the final 20-minute window when starters are unconfirmed. Both teams are assessed in a single decision call per eligible fixture. Keep the worker running before puck drop and configure the shared forecast database for persistence. Opening a page does not execute a paid goalie decision. The first execution reserves a unique fixture/baseline/version record. Failed, late or interrupted executions are excluded from paired grades; the store retains the status for inspection.

NHL goalie game logs are restricted to regular-season appearances for the current team strictly before the slate date. From team and individual saves and shots, the app shrinks the starter’s save percentage toward the team rate with 300 shots. The opponent's estimated goal change is (team SV% − smoothed starter SV%) × team shots per 60 goalie minutes. System One decides whether to apply this estimate (confirmed, matched stats, at least 150 shots) and caps it at ±0.5 goals. Both policy skips and adjustments retain their evidence, exact decision request, response and timestamp. These v1 assumptions are exploratory. Save percentage includes shot-quality and deployment effects. Season evaluation uses only matched pregame forecasts and identical final outcomes, including zero-adjustment games. MoneyPuck team win odds and the personal revenge scenario do not enter this policy.

### Custom scoring scenarios

In **Matchups**, select a game in the forecast comparison, then choose **Run a prompt**. Select one saved fixture or the entire saved slate and enter the size of the goal change. Each fixture sends one request to Aityx. Jev interprets the condition separately for each team's scoring. Aityx applies the selected change to the frozen PowerRankings goal rates, and PowerRankings converts the adjusted rates into full-game win probabilities.

The result URL reopens the saved scenario, including the prompt and provider receipt. Anyone with that URL and access to the app can inspect them. These what-if runs are separate from season grading.

For hosted runs, configure Railway service secrets `AITYX_API_KEY` and `MATCHUP_OPERATOR_TOKEN`. Enter the operator token in the form to authorize a run. The server uses the Aityx key directly. Localhost can also accept a one-run key through the form.

#### Aityx limits and scoring permissions

Paid runs from the custom form, scheduled goalie policy and review commands share the forecast database's call budget. Set `AITYX_CALLS_PER_15_MIN` (default 24) and `AITYX_CALLS_PER_DAY` (default 64) to whole numbers on the service. The windows roll continuously. Zero disables new calls. Point all replicas at the same persistent PostgreSQL database to share limits across restarts. A 12-game slate reserves 12 calls before dispatch. Failed attempts count, and reopening a saved run is free.

For each custom run, select the allowed direction separately for away and home teams. The initial selections support the Florida–Toronto example (away decrease, home unchanged). Text supplies hockey context. The server constructs the rules, restricts the adjustment to the selected magnitude (up to three goals), and checks the returned directions, numbers and receipt before accepting a scenario projection. Jev can still misinterpret free text within the permitted directions. Saved official forecasts and season grading are independent of custom results.

When v4 (at least 6.5 projected regulation goals) is published, the Gunicorn forecast scheduler checks the current Eastern-date slate on startup and every 15 minutes. It captures matching saved Aityx receipts before the scheduled start, or executes v4 using the service's AITYX_API_KEY and shared call budget. Rolling back v4 stops new captures. Forecast history compares each frozen flag to the official regulation total once the game is final. Before moving the local demo to a fresh PostgreSQL store, import the local forecast archive with forecast_store.py so the v4 definition, publication and receipts move together.

After saving the moneylines and goalie forecasts, each fresh pregame scheduler refresh checks for three-way split picks. With the service's AITYX_API_KEY it executes the 25/25/50 tie-break on eligible splits, reuses saved receipts and shares the existing call budget. Forecast History compares the four sources on the same settled games with a timely fourth pick, including overtime and shootouts.

The Season Replay in Forecast History compares the two split-pick blends through December 2, 2026. Each team must have finished ten regular-season games before the game date. The matchup model rebuilds team scoring and defensive rates from prior dates for every slate. It does not use weekly editorial ranking positions. Actual starters are identified retrospectively, and their goalie logs use the same prior-date cutoff. Moneylines are archived prices without a guaranteed pregame observation time.

To reproduce the archived cohort, run `python matchup_season_replay.py` with the 2026–27 NHL schedule cache available. The report lists changed picks, matched-split accuracy and Brier score, overall accuracy with baseline picks on non-splits, and the comparison excluding the week used to choose the heavier weights. Replay results remain separate from the prospective ledger.
