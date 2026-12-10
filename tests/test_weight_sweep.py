import unittest
from matchup_weight_sweep import experiment, transfer


class WeightSweepTests(unittest.TestCase):
    def test_valid_shifts_and_zero_baseline(self):
        self.assertEqual(transfer(2,0,10),(25,20,5,5,10,35))
        self.assertEqual(transfer(0,2,-10),transfer(2,0,10))
        with self.assertRaises(ValueError):
            transfer(3,0,10)
        r=experiment(2,0,0,"net")
        self.assertEqual(r["baseline"]["flips"],0)
        self.assertEqual(len(r["runs"]),26)
        self.assertGreaterEqual(r["n"],300)
        self.assertEqual(r["runs"][0]["net"],max(x["net"] for x in r["runs"]))

    def test_slider_page_renders_shift_and_rejects_negative_weights(self):
        from app import app
        with app.test_client() as client:
            page=client.get("/matchups/moneyline/weights?source=2&target=0&shift=10")
            self.assertEqual(page.status_code,200)
            self.assertIn(b'Ten-point leaderboard',page.data)
            self.assertEqual(client.get("/matchups/moneyline/weights?source=3&target=2&shift=10").status_code,400)

    def test_promotion_preserves_earlier_locks_and_audit_is_paired(self):
        from matchup_rank_trial import RETURN_WEIGHTS, active_return_weights
        self.assertEqual(active_return_weights("2026-12-10"), RETURN_WEIGHTS)
        self.assertEqual(active_return_weights("2026-12-11"), transfer(2,0,10))
        selected=experiment(2,0,10,"net")["selected"]
        for row in selected["audit"]:
            self.assertEqual(row["rule_hits"]-row["hits"],row["gains"]-row["losses"])
        self.assertTrue(all(m["profit"]==-10 for m in selected["big_misses"]))
