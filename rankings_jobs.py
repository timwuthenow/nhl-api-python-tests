"""One background refresh per process; deployment uses one threaded worker."""
import logging
from threading import Lock, Thread


class RankingsJob:
    def __init__(self):
        self.lock = Lock()
        self.state = {'state': 'idle', 'error': None}

    def status(self):
        with self.lock:
            return dict(self.state)

    def start(self, generate):
        with self.lock:
            if self.state['state'] == 'running':
                return False
            self.state = {'state': 'running', 'error': None}
        def run():
            try:
                result = generate()
                if result is None or result.empty or len(result) != 32:
                    raise RuntimeError('Refresh did not produce all 32 teams; check server logs.')
                state = {'state': 'complete', 'error': None}
            except Exception:
                logging.exception('Background rankings refresh failed')
                state = {'state': 'failed', 'error': 'Rankings update failed. Check server logs and retry.'}
            with self.lock:
                self.state = state
        Thread(target=run, name='rankings-refresh', daemon=True).start()
        return True


rankings_job = RankingsJob()


def refresh_daily_rankings():
    """Catch up once after 6 a.m. Eastern, including on process restart."""
    from datetime import datetime
    from database_manager import DatabaseManager, EASTERN, snapshot_time
    from elite_rankings_calculator import get_ultimate_rankings

    now = datetime.now(EASTERN)
    cutoff = now.replace(hour=6, minute=0, second=0, microsecond=0)
    if now < cutoff or rankings_job.status()["state"] == "running":
        return
    saved = DatabaseManager().get_rankings_metadata("ultimate")
    if saved and saved["team_count"] == 32 and snapshot_time(saved["last_updated"]) >= cutoff:
        return
    rankings_job.start(get_ultimate_rankings)
