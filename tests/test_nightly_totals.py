from datetime import datetime, timezone
import json
import os
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from forecast_store import open_store
from matchup_forecasts import fixture_key
from matchup_model import regulation_scores
from matchup_nightly_totals import capture, history
from matchup_workshop import compile_rule


class NightlyTotalsTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, DATABASE_URL="", MATCHUP_DATABASE_URL="",
                                     MATCHUP_FORECAST_DB=folder+"/archive"))
        self.clock = self.enterContext(patch("matchup_nightly_totals.now"))
        self.clock.return_value = datetime(2026,12,3,20,tzinfo=timezone.utc)
        definition = compile_rule("total_gte", 6.5)[1]
        with open_store() as db:
            db("INSERT INTO second_look_drafts VALUES (?,?)", (4,json.dumps(dict(kind="total_gte",threshold=6.5,definition=definition,label="At least 6.5"))))
            db("INSERT INTO second_look_publications VALUES (1,4,'today')")
        self.game = dict(id=1, gameDate="2026-12-03", startTimeUTC="2026-12-04T00:00:00Z",
                         awayTeam=dict(abbrev="WSH"),homeTeam=dict(abbrev="EDM"),gameState="FUT")
        self.records = {fixture_key(self.game):("pregame",dict(home_rate=3.5,away_rate=3))}
        self.row = dict(game_id=1,recorded="pregame",graded=True,superseded=False,home_reg=4,away_reg=3)
        data = dict(answers=dict(metric_value=dict(number=6.5),flag=dict(number=1)),
                    receipt=dict(decisions=dict(metric_value=dict(value=6.5),flag=dict(value=1))))
        self.post = self.enterContext(patch("matchup_nightly_totals.requests.post",return_value=Mock(text=json.dumps(data),json=lambda:data)))

    def run_slate(self):
        capture(dict(games=[self.game]), self.records, "fake-secret")

    def test_freeze_once_and_grade_regulation_only(self):
        self.run_slate()
        self.run_slate()
        self.post.assert_called_once()
        self.assertEqual(history([self.row])["hits"], 1)
        home,away = regulation_scores(dict(homeTeam=dict(score=4),awayTeam=dict(score=3),
                                            gameOutcome=dict(lastPeriodType="OT")))
        result = history([dict(self.row,home_reg=home,away_reg=away)])
        self.assertEqual(result["rows"][0]["actual"], 6)
        self.assertEqual(result["hits"], 0)
        self.assertEqual(history([dict(self.row,superseded=True)])["graded"], 0)

    def test_no_capture_for_started_or_unpublished_game(self):
        self.game["gameState"] = "LIVE"
        self.run_slate()
        self.game["gameState"] = "FUT"
        with open_store() as db:
            db("INSERT INTO second_look_publications VALUES (2,1,'later')")
        self.run_slate()
        self.post.assert_not_called()
        self.assertEqual(history([self.row])["rows"], [])
