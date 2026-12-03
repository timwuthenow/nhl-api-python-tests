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
