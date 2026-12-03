import unittest
from app import app
from matchup_rank_workshop import V7, evaluate, request_body


class RankWorkshopTest(unittest.TestCase):
    def test_baseline_and_selection(self):
        report = evaluate(V7)
        self.assertEqual(report["changes"], [])
        self.assertEqual(report["profiles"][0]["late"]["rule"], 79)
        self.assertEqual(report["selected"], max(report["profiles"][:-1], key=lambda p: p["early"]["rank"])["label"])
        self.assertEqual(report["decision"], request_body([50]*6, V7)["decision"])

    def test_invalid_weights(self):
        with app.test_client() as client:
            response = client.get("/matchups/ranking-workshop?shot_share=101")
            self.assertEqual(response.status_code, 400)
            self.assertIn(b"add up to 100", response.data)
