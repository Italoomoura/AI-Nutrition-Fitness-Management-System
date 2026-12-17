"""Heart-rate readings in a TimescaleDB hypertable, and the fallback when the extension is missing.

Tests that need the extension are skipped when it is not installed on the test database server
(the same way the database tests are skipped without TEST_DATABASE_URL).
"""
import uuid
from datetime import datetime, timezone

import psycopg
import pytest

from database import db
from tests.conftest import SAMPLE


def extension_usable(conn):
    """True when TimescaleDB is installed and preloaded on this server (the same check setup() uses)."""
    with conn.transaction():
        return db.timescaledb_problem(conn) is None


@pytest.fixture
def timescale(pg):
    if not extension_usable(pg):
        pytest.skip("the TimescaleDB extension is not available on the test database server")
    return pg


def new_user(pg):
    return db.register_user(pg, f"hr_{uuid.uuid4().hex[:8]}", "password123")


def reading(pg, user_id, bpm, day=1):
    pg.execute("INSERT INTO integration_heart_rate_readings (user_id, ts, bpm, context) VALUES (%s, %s, %s, 'test')",
               (user_id, datetime(2026, 12, day, 8, 0, tzinfo=timezone.utc), bpm))
    pg.commit()


# ---------------------------------------------------------------- with the extension
def test_heart_rate_table_is_listed_as_a_hypertable(timescale):
    rows = timescale.execute(
        "SELECT hypertable_name, num_dimensions FROM timescaledb_information.hypertables").fetchall()
    assert {"hypertable_name": "integration_heart_rate_readings", "num_dimensions": 1} in rows
    assert db.is_hypertable(timescale)
    column = timescale.execute(
        "SELECT column_name FROM timescaledb_information.dimensions WHERE hypertable_name = 'integration_heart_rate_readings'"
    ).fetchone()["column_name"]
    assert column == "ts"


def test_running_it_again_is_safe(timescale, capsys):
    assert db.enable_timescaledb(timescale) is True
    assert db.setup(timescale, SAMPLE) > 0                        # the whole setup again
    count = timescale.execute(
        "SELECT count(*) AS n FROM timescaledb_information.hypertables WHERE hypertable_name = 'integration_heart_rate_readings'"
    ).fetchone()["n"]
    assert count == 1
    assert "Warning" not in capsys.readouterr().out


def test_constraints_still_work_on_the_hypertable(timescale):
    uid = new_user(timescale)
    reading(timescale, uid, 72)
    assert timescale.execute("SELECT count(*) AS n FROM integration_heart_rate_readings WHERE user_id = %s", (uid,)).fetchone()["n"] == 1
    with pytest.raises(psycopg.errors.CheckViolation):            # bpm must be 30-230
        reading(timescale, uid, 20)
    timescale.rollback()
    with pytest.raises(psycopg.errors.ForeignKeyViolation):       # unknown user
        reading(timescale, 999999999, 70)
    timescale.rollback()


def test_rows_that_already_exist_are_kept_when_the_table_becomes_a_hypertable(timescale):
    table = f"hr_probe_{uuid.uuid4().hex[:8]}"
    timescale.execute(f"CREATE TABLE {table} (user_id INTEGER NOT NULL, ts TIMESTAMPTZ NOT NULL, bpm SMALLINT NOT NULL)")
    timescale.execute(f"INSERT INTO {table} VALUES (1, '2026-12-01 08:00+00', 70), (1, '2026-12-02 08:00+00', 75)")
    timescale.commit()
    try:
        assert db.enable_timescaledb(timescale, table) is True
        assert db.is_hypertable(timescale, table)
        assert timescale.execute(f"SELECT count(*) AS n FROM {table}").fetchone()["n"] == 2
    finally:
        timescale.execute(f"DROP TABLE {table}")
        timescale.commit()


def test_compression_policy_when_the_build_supports_it(timescale):
    if timescale.execute("SHOW timescaledb.license").fetchone()["timescaledb.license"] != "timescale":
        pytest.skip("this TimescaleDB build has no compression")
    job = timescale.execute(
        "SELECT config FROM timescaledb_information.jobs WHERE proc_name = 'policy_compression' "
        "AND hypertable_name = 'integration_heart_rate_readings'").fetchone()
    assert job is not None and job["config"]["compress_after"] == "30 days"


# ---------------------------------------------------------------- without the extension (runs everywhere)
def break_extension(monkeypatch):
    """Make CREATE EXTENSION fail the way it does on a server without TimescaleDB."""
    monkeypatch.setattr(db, "CREATE_EXTENSION_SQL", "CREATE EXTENSION IF NOT EXISTS timescaledb_not_installed")


def test_without_the_extension_one_warning_is_printed_and_the_table_still_works(pg, monkeypatch, capsys):
    break_extension(monkeypatch)
    assert db.enable_timescaledb(pg) is False
    lines = capsys.readouterr().out.strip().splitlines()
    assert len(lines) == 1 and lines[0].startswith("Warning: TimescaleDB is not available")
    uid = new_user(pg)                                            # the connection is usable after the failure
    reading(pg, uid, 80, day=2)
    assert pg.execute("SELECT bpm FROM integration_heart_rate_readings WHERE user_id = %s", (uid,)).fetchone()["bpm"] == 80


def test_setup_does_not_crash_without_the_extension(pg, monkeypatch, capsys):
    break_extension(monkeypatch)
    assert db.setup(pg, SAMPLE) > 0                               # foods still loaded
    out = capsys.readouterr().out
    assert out.count("Warning: TimescaleDB is not available") == 1
    assert pg.execute("SELECT count(*) AS n FROM integration_exercise_items").fetchone()["n"] > 0


def test_is_hypertable_is_false_for_a_plain_table(pg):
    table = f"plain_{uuid.uuid4().hex[:8]}"
    pg.execute(f"CREATE TABLE {table} (x INTEGER)")
    pg.commit()
    try:
        assert db.is_hypertable(pg, table) is False
    finally:
        pg.execute(f"DROP TABLE {table}")
        pg.commit()
