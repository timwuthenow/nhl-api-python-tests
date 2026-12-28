"""Shared production settings; keep one process for the in-process job lock."""
import os
bind = '0.0.0.0:' + os.environ.get('PORT', '5000')
workers = 1
worker_class = 'gthread'
threads = 4
timeout = 600
accesslog = '-'
errorlog = '-'
preload_app = False


def post_worker_init(worker):
    """Capture the nightly slate even when nobody visits the site."""
    from matchup_forecasts import start_scheduler
    from matchup_rank_trial import restore_opening_slate, restore_public_history
    restore_opening_slate()
    restore_public_history()
    worker.forecast_scheduler = start_scheduler()


def worker_exit(server, worker):
    scheduler = getattr(worker, "forecast_scheduler", None)
    if scheduler:
        scheduler.shutdown(wait=False)
