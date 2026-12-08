"""Saves predictions in a background thread, so /predict does not wait for Postgres (NFR-03).

The thread saves whatever has piled up in one transaction: one row when it is quiet, many under load. If the pod
crashes, the predictions still in the queue are lost, which is fine here.
"""
from __future__ import annotations

import logging
import queue
import threading

import psycopg

from captionguard.api import metrics
from captionguard.api.store import PredictionStore

log = logging.getLogger("captionguard.api")

MAX_WAITING = 5000   # requests; more than this means Postgres cannot keep up, so drop instead of filling the memory
MAX_BATCH = 200      # requests per transaction


class PredictionWriter:
    def __init__(self, store: PredictionStore):
        self.store = store
        self.waiting: queue.Queue = queue.Queue(MAX_WAITING)
        self.stopping = threading.Event()
        self.thread = threading.Thread(target=self._run, name="prediction-writer", daemon=True)
        self.thread.start()

    def add(self, rows: list[tuple]) -> None:
        """The rows of one request, as in PredictionStore.save. Never waits."""
        try:
            self.waiting.put_nowait(rows)
        except queue.Full:
            metrics.STORE_ERRORS.inc()

    def stop(self) -> None:
        """Save what is left (at most 5 s), then end the thread."""
        self.stopping.set()
        self.thread.join(timeout=5)

    def _run(self) -> None:
        while not (self.stopping.is_set() and self.waiting.empty()):
            try:
                batch = [self.waiting.get(timeout=0.2)]
            except queue.Empty:
                continue
            while len(batch) < MAX_BATCH and not self.waiting.empty():
                batch.append(self.waiting.get())
            self._save(batch)

    def _save(self, batch: list[list[tuple]]) -> None:
        """Errors are counted and logged (without the text). They must never end the thread."""
        try:
            self.store.save([row for rows in batch for row in rows])
        except Exception as e:
            # Postgres is up, so one request has a text it refuses (a NUL character): do not lose the others.
            if len(batch) > 1 and not isinstance(e, psycopg.OperationalError):
                for rows in batch:
                    self._save([rows])
                return
            metrics.STORE_ERRORS.inc(len(batch))
            log.warning("predictions of %d requests not stored: %s", len(batch), type(e).__name__)
