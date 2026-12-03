import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from flask import Flask
from matchup_routes import matchups
from matchup_second_look import assess, publication, publish


class SecondLookTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, DATABASE_URL="", MATCHUP_DATABASE_URL="",
                                     MATCHUP_FORECAST_DB=str(Path(directory)/"db"),
                                     MATCHUP_OPERATOR_TOKEN="test-operator"))
        app = Flask(__name__)
        app.register_blueprint(matchups)
        self.client = app.test_client()

    def test_publish_rollback_and_stale_editor(self):
        self.assertEqual(publication()["version"], 1)
        target = "/matchups/second-look/publication"
        headers = {"X-Scenario-Run": "1"}
        values = {"revision": 0, "version": 2}
        self.assertEqual(self.client.post(target, json=values, headers=headers).status_code, 403)
        headers["X-Operator-Token"] = "test-operator"
        self.assertEqual(self.client.post(target, json=values, headers=headers).status_code, 200)
        self.assertEqual(self.client.post(target, json=values, headers=headers).status_code, 409)
        publish(1, 1)
        self.assertEqual([row[1] for row in publication()["history"]], [1, 2])

    def test_inclusive_threshold_and_missing_quote(self):
        row = dict(game_id=1, model_p=.40, market_p=.35, recorded="f", observed="q")
        self.assertFalse(assess([row], 1)[1]["flagged"])
        result = assess([row], 2)[1]
        self.assertTrue(result["flagged"])
        self.assertIsNone(result["receipt"])
        self.assertEqual(assess([dict(row, market_p=None)], 2)[1]["label"], "Insufficient data")

    def test_authored_decision_preview_publication_and_rollback(self):
        from matchup_workshop import create_draft
        wording = "Flag games with at least 6.5 projected goals"
        headers = {"X-Scenario-Run":"1", "X-Operator-Token":"test-operator"}
        with patch("matchup_workshop.requests.post") as provider:
            result = self.client.post("/matchups/second-look/drafts", json={"text":wording,"mode":"local"}, headers=headers)
            self.assertEqual(result.status_code, 201)
            version = result.json["version"]
            artifact = publication()["drafts"][version]
            self.assertEqual(artifact["definition"]["decisions"]["flag"]["expr"], "if metric_value >= 6.5 then 1 else 0")
            row = dict(game_id=8, home_mean=3, away_mean=3.5, market_p=None)
            self.assertTrue(assess([row], version)[8]["flagged"])
            self.assertFalse(assess([dict(row,home_mean=2.99)], version)[8]["flagged"])
            self.assertEqual(publication()["version"], 1)
            publish(0, version)
            publish(1, publication()["previous"])
            self.assertEqual(publication()["version"], 1)
            self.assertIn(version, publication()["drafts"])
            with self.assertRaises(ValueError):
                create_draft(wording + " unless Toronto plays", "local")
            provider.assert_not_called()

    def test_jev_selects_only_supported_conditions(self):
        from matchup_workshop import create_draft
        from unittest.mock import Mock
        response = Mock(status_code=200, text="response")
        response.json.return_value = {"answers":{"rule_kind":{"choice":"gap_gt"}}}
        with patch("matchup_workshop.requests.post", return_value=response):
            version = create_draft("Highlight games when their market gap exceeds 7 points", "jev", "sample-key")
            self.assertEqual(publication()["drafts"][version]["kind"], "gap_gt")
            response.json.return_value["answers"]["rule_kind"]["choice"] = "unsupported"
            with self.assertRaises(ValueError):
                create_draft("Teams with 7 injuries", "jev", "sample-key")
