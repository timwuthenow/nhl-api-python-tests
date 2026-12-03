import json
import unittest

from matchup_rank_cadence import SOURCE, replay


class RankCadenceTest(unittest.TestCase):
    def test_game_day_and_future_results_cannot_change_either_pick(self):
        games = json.loads(SOURCE.read_text())
        fixture = dict(day="2026-12-02", home="UTA", away="WPG", market_p=54.27435387673957)
        full = replay([fixture], games)
        past = [g for g in games if g["gameDate"] < fixture["day"]]
        self.assertEqual(full, replay([fixture], past))
        self.assertEqual((full[0]["weekly"], full[0]["daily"]), ("WPG", "UTA"))
        monday = dict(fixture, day="2026-11-30")
        row = replay([monday], games)[0]
        self.assertEqual(row["weekly_scores"], row["daily_scores"])
        self.assertEqual(row["weekly_scores"], full[0]["weekly_scores"])
