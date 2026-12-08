"""The background writer, with a fake store: no database."""
import threading

import psycopg
from prometheus_client import REGISTRY

from captionguard.api.writer import PredictionWriter


class FakeStore:
    """Like Postgres: all rows of a save, or none. `gate` holds back the first save, so a batch piles up behind it."""

    def __init__(self, error=None):
        self.error, self.saves, self.gate, self.busy = error, [], threading.Event(), threading.Event()

    def save(self, rows):
        self.busy.set()
        self.gate.wait(5)
        if self.error:
            raise self.error
        if ("bad",) in rows:
            raise psycopg.DataError("NUL")
        self.saves.append(rows)


def run(store, requests) -> float:
    """Send the requests, stop the writer, return how many store errors were counted."""
    def errors():
        return REGISTRY.get_sample_value("captionguard_store_errors_total")

    before = errors()
    writer = PredictionWriter(store)
    writer.add(requests[0])
    assert store.busy.wait(5)
    for rows in requests[1:]:   # returns at once, although the store is stuck
        writer.add(rows)
    store.gate.set()
    writer.stop()
    assert not writer.thread.is_alive()
    return errors() - before


def test_waiting_requests_are_saved_together():
    store = FakeStore()
    assert run(store, [[("a",)], [("b",)], [("c",), ("d",)]]) == 0
    assert store.saves == [[("a",)], [("b",), ("c",), ("d",)]]


def test_one_bad_request_does_not_lose_the_others():
    store = FakeStore()
    assert run(store, [[("a",)], [("b",)], [("bad",)], [("c",)]]) == 1
    assert store.saves == [[("a",)], [("b",)], [("c",)]]


def test_database_down_is_counted():
    assert run(FakeStore(psycopg.OperationalError("down")), [[("a",)], [("b",)], [("c",)]]) == 3
