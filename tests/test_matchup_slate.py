from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from flask import Flask

from matchup_forecasts import forecast_records, slate_report
from matchup_routes import matchups
from forecast_store import history_report


class NightlySlateTests(unittest.TestCase):
    def setUp(self):
        self.day = "2026-12-03"
        game = dict(id=1, gameDate=self.day, startTimeUTC="2026-12-04T00:00:00Z",
                    awayTeam={"abbrev": "MIN"}, homeTeam={"abbrev": "COL"}, gameState="FUT")
        self.snapshot = dict(games=[game], season="20262027", fetched_at="2026-12-03T15:00:00Z")
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enter_patch(patch.dict("os.environ", MATCHUP_FORECAST_DB=str(Path(tmp.name) / "games.db")))
        self.enter_patch(patch.dict("os.environ", MATCHUP_DATABASE_URL="", DATABASE_URL=""))
        self.enter_patch(patch("matchup_routes.capture_market"))
        self.clock = self.enter_patch(patch("matchup_forecasts.datetime", wraps=datetime))
        self.clock.now.return_value = datetime(2026, 12, 3, 16, tzinfo=timezone.utc)

    def enter_patch(self, patcher):
        self.addCleanup(patcher.stop)
        return patcher.start()

    def test_first_forecast_is_frozen_and_graded_only_after_final(self):
        records = forecast_records(self.snapshot, False)
        self.assertEqual(len(records), 1)
        self.assertIsNone(slate_report(self.snapshot, records, self.day)[1])
        with patch('matchup_forecasts.predict', side_effect=AssertionError):
            self.assertEqual(forecast_records(self.snapshot, False), records)
        game = self.snapshot["games"][0]
        game.update(gameState="OFF")
        game["homeTeam"]["score"], game["awayTeam"]["score"] = 3, 2
        rows, daily, season = slate_report(self.snapshot, records, self.day)
        self.assertEqual(rows[0]["winner"], "COL")
        self.assertEqual(daily["n"], 1)
        self.assertEqual(daily, season)
        game["startTimeUTC"] = "2026-12-04T01:00:00Z"
        self.assertIsNone(slate_report(self.snapshot, records, self.day)[1])

    def test_stale_postponed_and_started_games_never_enter_record(self):
        self.assertFalse(forecast_records(self.snapshot, True))
        game = self.snapshot["games"][0]
        game["gameScheduleState"] = "PPD"
        self.assertFalse(forecast_records(self.snapshot, False))
        game["gameScheduleState"] = "OK"
        game["startTimeUTC"] = "2026-12-03T15:59:00Z"
        self.assertFalse(forecast_records(self.snapshot, False))

    def test_slate_is_entry_point_and_details_use_official_pair(self):
        app = Flask(__name__, template_folder=str(Path(__file__).resolve().parents[1] / "templates"))
        app.register_blueprint(matchups)
        app.jinja_env.globals.update(season_label="2026-27")
        with patch('matchup_routes.load_games', return_value=(self.snapshot, False)), patch('matchup_routes.goalie_context', return_value=[]):
            client = app.test_client()
            page = client.get('/matchups?date=' + self.day)
            self.assertEqual(page.status_code, 200)
            self.assertIn(b'MIN @ COL', page.data)
            self.assertNotIn(b'Hypothetical matchup', page.data)
            detail = client.get('/matchups?game=1&date=' + self.day)
            self.assertIn(b'MIN at COL', detail.data)
            empty = client.get('/matchups?date=2026-12-01')
            self.assertIn(b'No regular-season games', empty.data)


    def test_history_preserves_projection_and_grades_regulation(self):
        forecast_records(self.snapshot, False)
        initial = history_report()["games"][0]
        self.assertFalse(initial["graded"])
        game = self.snapshot["games"][0]
        game.update(gameState="OFF", gameOutcome={"lastPeriodType": "SO"})
        game["homeTeam"]["score"], game["awayTeam"]["score"] = 4, 3
        forecast_records(self.snapshot, False)
        report = history_report(team="MIN", season="20262027")
        saved = report["games"][0]
        self.assertEqual((saved["away_reg"], saved["home_reg"]), (3, 3))
        self.assertEqual((saved["away_final"], saved["home_final"]), (3, 4))
        self.assertEqual(saved["home_mean"], initial["home_mean"])
        self.assertAlmostEqual(report["mae"], (abs(saved["home_mean"]-3)+abs(saved["away_mean"]-3))/2)
        self.assertEqual(history_report(team="FLA")["games"], [])
        game["startTimeUTC"] = "2026-12-04T01:30:00Z"
        self.snapshot["fetched_at"] = "2026-12-05T01:00:00Z"
        forecast_records(self.snapshot, False)
        self.assertTrue(history_report()["games"][0]["superseded"])
        self.assertEqual(history_report()["graded"], 0)

    def test_saved_market_is_frozen_and_scored_on_paired_finals(self):
        from matchup_market import capture_market
        from matchup_model import implied_odds
        records = forecast_records(self.snapshot, False)
        odds = {"moneyline": {"home": {"close": {"odds": "+130"}}, "away": {"close": {"odds": "-155"}}},
                "provider": {"name": "DraftKings"}}
        game = {"status": {"type": {"state": "pre"}}, "date": "2026-12-04T00:00Z", "odds": [odds],
                "competitors": [{"homeAway": "home", "team": {"abbreviation": "COL"}},
                                {"homeAway": "away", "team": {"abbreviation": "MIN"}}]}
        self.assertEqual(history_report()["summaries"][0]["n"], 0)
        with patch("matchup_market.datetime", wraps=datetime) as clock, patch("matchup_market.requests.get") as get:
            get.return_value.json.return_value = {"events": [{"id": "1", "competitions": [game]}]}
            clock.now.return_value = datetime(2026,12,3,17,tzinfo=timezone.utc)
            game["status"]["type"]["state"] = "in"
            capture_market(self.snapshot, records)
            self.assertIsNone(history_report()["games"][0]["market_p"])
            game["status"]["type"]["state"] = "pre"
            capture_market(self.snapshot, records)
            odds["moneyline"]["home"]["close"]["odds"] = "+200"
            capture_market(self.snapshot, records)
            self.assertEqual(get.call_count, 2)
        fixture = self.snapshot["games"][0]
        fixture.update(gameState="OFF")
        fixture["homeTeam"]["score"], fixture["awayTeam"]["score"] = 4, 2
        forecast_records(self.snapshot, False)
        report = history_report()
        self.assertEqual(report["games"][0]["home_ml"], 130)
        q = implied_odds(130)/(implied_odds(130)+implied_odds(-155))
        for summary in report["summaries"]:
            self.assertEqual((summary["n"], summary["market_hits"], summary["model_hits"]), (1,0,1))
            self.assertAlmostEqual(summary["market_brier"], (q-1)**2)
            self.assertAlmostEqual(summary["model_brier"], (report["games"][0]["model_p"]-1)**2)

    def test_aityx_run_stores_and_reuses_verified_receipt(self):
        from matchup_decision import evaluate, LABELS
        row = dict(game_id=1, recorded="t1", observed="t2", model_p=.48, market_p=.41)
        with patch("matchup_decision.requests.post") as post:
            post.return_value.status_code = 200
            post.return_value.json.return_value = {"receipt": {"id":"test"},
                "answers":{"gap":{"number":7},"review_code":{"number":1}}}
            self.assertEqual(evaluate(row, "test-key"), LABELS[1])
            self.assertEqual(evaluate(row, "test-key"), LABELS[1])
            self.assertEqual(post.call_count, 1)
            row["model_p"] = .6
            with self.assertRaises(ValueError):
                evaluate(row, "test-key")

    def test_replay_keeps_archived_prices_out_of_forward_scores(self):
        from matchup_recap import replay_recap
        g = dict(id=2026020446, homeTeam={"score":2}, awayTeam={"score":3})
        row = dict(game=g, result=dict(home="STL",away="PIT",home_win=.636),
                   winner="PIT", recorded=None)
        summary = replay_recap([row])
        self.assertEqual((summary["hits"], summary["market_hits"], summary["paired"]), (0,0,1))
        self.assertAlmostEqual(summary["model_brier"], .636**2)
        row["recorded"] = "before-game"
        self.assertFalse(replay_recap([row])["rows"])

    def test_combined_request_preserves_base_and_declares_jev_inputs(self):
        import json
        from matchup_decision import POLICY
        from matchup_scenario import combined_request, DEFAULT_NOTE
        review = {"decision": json.loads(POLICY.read_text()), "state": {"model_home_pct":48.5, "market_home_pct":41.7}}
        questions = {"market_review": {"type": "choice"}}
        draft = combined_request(review, questions, 3.11, DEFAULT_NOTE, 1)
        self.assertEqual(draft["state"]["goal_deduction"], 1)
        self.assertNotIn("goalie_signal", draft["state"])
        self.assertIn("goalie_signal", draft["questions"])
        self.assertTrue(all(field.get("desc") for field in draft["decision"]["inputs"].values()))
        self.assertNotIn("goalie_signal", questions)
        self.assertNotIn("applied_deduction", review["decision"]["decisions"])
        with self.assertRaises(ValueError):
            combined_request(review, questions, 3.11, DEFAULT_NOTE, float('nan'))
