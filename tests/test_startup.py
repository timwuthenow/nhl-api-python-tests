import time
import unittest
from threading import Event
from unittest.mock import Mock, patch
import pandas as pd
from rankings_jobs import RankingsJob
import app as application


class StartupTests(unittest.TestCase):
    def test_cold_boot_health_and_page_do_not_wait_for_generation(self):
        started, release, finished = Event(), Event(), Event()
        def slow_generate():
            started.set()
            release.wait(5)
            finished.set()
            return pd.DataFrame({'team': list(range(32))})
        job=RankingsJob()
        db=Mock(); db.get_latest_rankings.return_value=pd.DataFrame()
        with patch.object(application,'rankings_job',job), patch.object(application,'DatabaseManager',return_value=db), patch.object(application,'get_ultimate_rankings',side_effect=slow_generate) as generate, patch.object(application,'test_nhl_api_connection',side_effect=AssertionError('Network during startup')):
            try:
                start=time.monotonic()
                app=application.create_app()
                self.assertLess(time.monotonic()-start,1)
                self.assertTrue(started.wait(1))
                client=app.test_client()
                self.assertEqual(client.get('/health').status_code,200)
                response=client.get('/elite-rankings')
                self.assertIn(b'Preparing your rankings',response.data)
                response=client.post('/refresh_ultimate_rankings')
                self.assertEqual(response.status_code,202)
                self.assertFalse(response.json['started'])
                self.assertEqual(generate.call_count,1)
                self.assertEqual(client.get('/api/rankings-refresh-status').json['state'],'running')
            finally:
                release.set(); finished.wait(1)

    def test_failure_visible_and_retry_possible(self):
        job=RankingsJob()
        def fail(): raise RuntimeError('fake failure')
        self.assertTrue(job.start(fail))
        for _ in range(100):
            if job.status()['state']!='running': break
            time.sleep(.005)
        self.assertEqual(job.status()['state'],'failed')
        self.assertTrue(job.start(lambda: pd.DataFrame({'team':range(32)})))
        for _ in range(100):
            if job.status()['state']!='running': break
            time.sleep(.005)
        self.assertEqual(job.status()['state'],'complete')
