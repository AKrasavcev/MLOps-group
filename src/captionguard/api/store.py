"""Prediction store: one row per prediction in Postgres, plus the true label once a reviewer sends it.

Shared by all API pods, so /feedback works no matter which pod made the prediction.
"""
from __future__ import annotations

from psycopg_pool import ConnectionPool

WINDOW = 200        # live accuracy = the last 200 labelled predictions ...
MIN_LABELLED = 50   # ... and unknown below 50, so one wrong answer cannot fire the alert

# The lock stops two pods that start together from creating the table at the same time.
SCHEMA = """
SELECT pg_advisory_xact_lock(4242);
CREATE TABLE IF NOT EXISTS predictions (
    request_id    uuid PRIMARY KEY,
    ts            timestamptz NOT NULL DEFAULT now(),
    text          text NOT NULL,
    n_words       int NOT NULL,
    p_ai          real NOT NULL,
    label         text NOT NULL,
    model_version text NOT NULL,
    true_label    text,
    feedback_ts   timestamptz
);
CREATE INDEX IF NOT EXISTS predictions_feedback ON predictions (model_version, feedback_ts DESC)
    WHERE true_label IS NOT NULL;
CREATE TABLE IF NOT EXISTS drift_checks (
    newest_prediction timestamptz PRIMARY KEY,
    ts                timestamptz NOT NULL DEFAULT now(),
    n                 int NOT NULL,
    drift_share       real NOT NULL
);
"""


def create_schema(conn) -> None:
    conn.execute(SCHEMA)
    conn.commit()


class PredictionStore:
    def __init__(self, url: str):
        # synchronous_commit=off: do not wait for the disk on every request. A Postgres crash can lose the
        # last moments of predictions, which is fine here.
        # timeout: when Postgres is down, give up after 0.5 s instead of holding the request.
        self.pool = ConnectionPool(
            url, min_size=1, max_size=4, timeout=0.5, open=False, configure=create_schema,
            kwargs={"options": "-c synchronous_commit=off", "connect_timeout": 3})

    def open(self) -> None:
        self.pool.open()   # connects in the background, so the API also starts without Postgres

    def close(self) -> None:
        self.pool.close()

    def save(self, rows: list[tuple]) -> None:
        """rows: (request_id, text, n_words, p_ai, label, model_version)"""
        with self.pool.connection() as conn, conn.cursor() as cur:
            cur.executemany("INSERT INTO predictions (request_id, text, n_words, p_ai, label, model_version) "
                            "VALUES (%s, %s, %s, %s, %s, %s)", rows)

    def add_feedback(self, request_id, true_label: str) -> bool:
        """False if there is no such prediction."""
        with self.pool.connection() as conn:
            cur = conn.execute("UPDATE predictions SET true_label = %s, feedback_ts = now() WHERE request_id = %s",
                               (true_label, request_id))
            return cur.rowcount == 1

    def live_accuracy(self, model_version: str) -> float | None:
        """Only the model being served counts, so a newly promoted model starts with a clean window."""
        with self.pool.connection() as conn:
            n, accuracy = conn.execute(
                "SELECT count(*), avg((label = true_label)::int)::float FROM ("
                "  SELECT label, true_label FROM predictions"
                "  WHERE true_label IS NOT NULL AND model_version = %s"
                "  ORDER BY feedback_ts DESC LIMIT %s) AS last", (model_version, WINDOW)).fetchone()
        return accuracy if n >= MIN_LABELLED else None

    def drift_share(self) -> float | None:
        """Result of the latest drift check (captionguard.monitoring.drift_job)."""
        with self.pool.connection() as conn:
            row = conn.execute(
                "SELECT drift_share FROM drift_checks ORDER BY newest_prediction DESC LIMIT 1").fetchone()
        return row[0] if row else None
