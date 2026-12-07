import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest

SAMPLE = Path(__file__).resolve().parent.parent / "nutrition" / "food_nutrition_sample.csv"


@pytest.fixture(scope="session")
def pg():
    """A clean PostgreSQL schema. Set TEST_DATABASE_URL to run the database tests (skipped otherwise)."""
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL is not set")
    import psycopg
    from psycopg.rows import dict_row

    from database import db

    conn = psycopg.connect(url, row_factory=dict_row)
    conn.execute("DROP TABLE IF EXISTS meal_entries, etl_staging, food_items, user_profiles, users CASCADE")
    conn.commit()
    db.setup(conn, SAMPLE)
    yield conn
    conn.close()
