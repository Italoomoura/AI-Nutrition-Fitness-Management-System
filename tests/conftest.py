import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest

from nutrition.etl import DATASET_PATH

SAMPLE = DATASET_PATH


@pytest.fixture(scope="session")
def pg():
    """A clean PostgreSQL schema. Requires a database ending in _test."""
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL is not set")

    import psycopg
    from psycopg.rows import dict_row

    from database import db

    # Safety check: never run destructive tests on a non-test database.
    params = psycopg.conninfo.conninfo_to_dict(url)
    dbname = params.get("dbname") or params.get("database")

    if not dbname or not dbname.endswith("_test"):
        pytest.fail(
            "Database tests require a database name ending in '_test'. "
            "Check TEST_DATABASE_URL."
        )

    conn = psycopg.connect(url, row_factory=dict_row)
    conn.execute(
        "DROP TABLE IF EXISTS integration_heart_rate_readings, integration_weight_log, integration_exercises, integration_meals, staging_records, "
        "integration_exercise_items, integration_food_items, user_profiles, users CASCADE"
    )
    conn.commit()

    db.setup(conn, SAMPLE)
    yield conn
    conn.close()