"""Stores check results in PostgreSQL.

psycopg.connect() reads the address and login from the PGHOST, PGUSER,
PGPASSWORD and PGDATABASE environment variables.
"""

import psycopg

from monitor.checker import PingResult

SCHEMA = """
CREATE TABLE IF NOT EXISTS devices (
    id    SERIAL PRIMARY KEY,
    name  TEXT NOT NULL UNIQUE,
    host  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS checks (
    id           BIGSERIAL PRIMARY KEY,
    device_id    INTEGER NOT NULL REFERENCES devices (id),
    checked_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    is_up        BOOLEAN NOT NULL,
    latency_ms   REAL,
    packet_loss  REAL NOT NULL
);

CREATE INDEX IF NOT EXISTS checks_device_time ON checks (device_id, checked_at);
"""


def save_results(results: list[tuple[dict, PingResult]]) -> None:
    """Save one round of checks in a single transaction."""
    with psycopg.connect(connect_timeout=5) as connection:
        connection.execute(SCHEMA)
        for device, result in results:
            # Add the device, or update its address if it already exists.
            device_id = connection.execute(
                """
                INSERT INTO devices (name, host) VALUES (%s, %s)
                ON CONFLICT (name) DO UPDATE SET host = EXCLUDED.host
                RETURNING id
                """,
                (device["name"], device["host"]),
            ).fetchone()[0]

            connection.execute(
                """
                INSERT INTO checks (device_id, is_up, latency_ms, packet_loss)
                VALUES (%s, %s, %s, %s)
                """,
                (device_id, result.is_up, result.latency_ms, result.packet_loss),
            )
