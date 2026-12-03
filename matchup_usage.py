"""Serialize Aityx reservations in the same database as the forecast archive."""
import math
import os
import time

from forecast_store import open_store


class UsageLimit(ValueError):
    def __init__(self, retry_after):
        self.retry_after = retry_after
        super().__init__(f"Aityx call budget exceeded. Try a smaller run or wait {retry_after} seconds.")


def lock_budget(db):
    # Updating a fixed row serializes competing transactions on SQLite and Postgres.
    db("INSERT INTO aityx_budget_lock (id) VALUES (1) ON CONFLICT DO NOTHING")
    db("UPDATE aityx_budget_lock SET id=1 WHERE id=1")


def reserve_locked(db, count):
    now = time.time()
    db("DELETE FROM aityx_usage WHERE reserved <= ?", (now - 86400,))
    usage = db("SELECT reserved,calls FROM aityx_usage ORDER BY reserved").fetchall()
    retry = 0
    for window, name, default in [(900, "AITYX_CALLS_PER_15_MIN", 24),
                                  (86400, "AITYX_CALLS_PER_DAY", 64)]:
        try:
            limit = int(os.environ.get(name, default))
            if limit < 0:
                raise ValueError()
        except ValueError:
            raise ValueError(f"Configure {name} with a nonnegative whole number.") from None
        if count > limit:
            raise ValueError(f"This run exceeds {name} ({limit}). Reduce the run size or adjust the service limit.")
        active = [(stamp, calls) for stamp, calls in usage if stamp > now-window]
        excess = count + sum(calls for _, calls in active) - limit
        for stamp, calls in active:
            if excess <= 0:
                break
            excess -= calls
            retry = max(retry, math.ceil(stamp + window - now))
    if retry:
        raise UsageLimit(retry)
    db("INSERT INTO aityx_usage (reserved,calls) VALUES (?,?)", (now, count))


def reserve_one():
    with open_store() as db:
        lock_budget(db)
        reserve_locked(db, 1)
