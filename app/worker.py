"""The background worker (Sprint 9): a thread that sends queued messages every few seconds while the server runs.

It only calls process_outbox, which is safe to run at any time and from several processes at once, so this
file is deliberately tiny. A failure in one pass is logged and the loop continues: a worker that dies
silently is worse than one that keeps trying.
"""

import logging
import threading

from app.outbox import process_outbox

log = logging.getLogger("mortgagemate.worker")


class OutboxWorker:
    def __init__(self, store, mailer, allowed_domains, interval_seconds: float = 10.0) -> None:
        self._args = (store, mailer, allowed_domains)
        self._interval = interval_seconds
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, name="outbox-worker", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=10)

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                run = process_outbox(*self._args)
                if run.sent or run.failed or run.retry_later or run.uncertain:
                    log.info("outbox pass: %s", run)
            except Exception:
                log.exception("outbox pass failed; will try again")
            self._stop.wait(self._interval)
