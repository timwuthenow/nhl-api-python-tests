from datetime import datetime
from unittest import TestCase
from unittest.mock import patch

from database_manager import EASTERN
from rankings_jobs import refresh_daily_rankings


class DailyRankingsTests(TestCase):
    def test_daily_cutoff_retry_and_restart(self):
        with patch("datetime.datetime", wraps=datetime) as clock, \
             patch("database_manager.DatabaseManager") as database, \
             patch("rankings_jobs.rankings_job") as job:
            job.status.return_value = {"state": "failed"}
            for hour, stamp, expected in (
                (5, "2026-12-05T11:00:00-05:00", False),
                (6, "2026-12-06T04:59:00-05:00", True),
                (9, "2026-12-06T11:01:00+00:00", False),
                (16, "2026-12-05T22:00:00-05:00", True),
            ):
                clock.now.return_value = datetime(2026, 12, 6, hour, tzinfo=EASTERN)
                database.return_value.get_rankings_metadata.return_value = dict(team_count=32,last_updated=stamp)
                job.start.reset_mock()
                refresh_daily_rankings()
                self.assertEqual(job.start.called, expected)
