import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock
from ranking_metrics import ObservedMetrics, parse_game


def payload():
    return dict(gameState='OFF', homeTeam=dict(id=1, abbrev='CAR', sog=0),
                awayTeam=dict(id=2, abbrev='BOS', sog=0), plays=[])

class PrefetchTests(unittest.TestCase):
    def test_duplicate_games_fetched_once_and_match_serial(self):
        metrics=ObservedMetrics(cache_dir=None, interval=0)
        metrics._fetch=Mock(return_value=parse_game(payload()))
        metrics.prefetch([1,2,1,2,3])
        self.assertEqual(metrics._fetch.call_count,3)
        self.assertEqual(metrics.game(1),parse_game(payload()))
        self.assertEqual(metrics._fetch.call_count,3)

    def test_valid_cache_reused_expired_and_corrupt_refetched(self):
        with tempfile.TemporaryDirectory() as tmp:
            response=Mock(); response.json.return_value=payload()
            session=Mock(); session.get.return_value=response
            first=ObservedMetrics(cache_dir=tmp,interval=0); first._session=Mock(return_value=session)
            expected=first.game(1)
            second=ObservedMetrics(cache_dir=tmp,interval=0); second._session=Mock(side_effect=AssertionError('Network should not be used'))
            self.assertEqual(second.game(1),expected)
            path=Path(tmp)/'1.json'
            cached=json.loads(path.read_text()); cached['saved_at']=time.time()-7*3600
            path.write_text(json.dumps(cached))
            third=ObservedMetrics(cache_dir=tmp,interval=0); third._session=Mock(return_value=session)
            self.assertEqual(third.game(1),expected)
            self.assertEqual(session.get.call_count,2)
            path.write_text('broken')
            fourth=ObservedMetrics(cache_dir=tmp,interval=0); fourth._session=Mock(return_value=session)
            self.assertEqual(fourth.game(1),expected)
            self.assertEqual(session.get.call_count,3)

    def test_bad_logs_not_persisted_and_retry_next_refresh(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad=payload(); bad['homeTeam']['sog']=2
            response=Mock();response.json.return_value=bad
            session=Mock();session.get.return_value=response
            for _ in range(2):
                metrics=ObservedMetrics(cache_dir=tmp,interval=0);metrics._session=Mock(return_value=session)
                self.assertIsNone(metrics.game(1))
            self.assertFalse((Path(tmp)/'1.json').exists())
            self.assertEqual(session.get.call_count,2)
