"""Database layer: connection, setup, accounts (password hashing) and all queries.

Every query that touches user data is parameterised and filtered by user_id.
Run  python -m database.db [path/to/food_nutrition.csv]  once to create the tables and load food_items.
"""
import hashlib
import hmac
import json
import os
import sys
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

import config
from nutrition.etl import DATASET_PATH, load_food_dataset


def connect(url=None):
    return psycopg.connect(url or config.DATABASE_URL, row_factory=dict_row)


# ---------------------------------------------------------------- setup
def setup(conn, csv_path=DATASET_PATH):
    """Create tables, trigger and procedure (schema.sql) and load food_items from the CSV."""
    conn.execute((Path(__file__).parent / "schema.sql").read_text(encoding="utf-8"))
    rows = load_food_dataset(csv_path)
    with conn.cursor() as cur:
        cur.executemany(
            """INSERT INTO food_items (food_id, food_name, serving_size_g, calories_kcal, protein_g,
                                       carbohydrates_g, fat_g, fibre_g, source)
               VALUES (%(food_id)s, %(food_name)s, %(serving_size_g)s, %(calories_kcal)s, %(protein_g)s,
                       %(carbohydrates_g)s, %(fat_g)s, %(fibre_g)s, %(source)s)
               ON CONFLICT (food_id) DO UPDATE SET
                   food_name = EXCLUDED.food_name, serving_size_g = EXCLUDED.serving_size_g,
                   calories_kcal = EXCLUDED.calories_kcal, protein_g = EXCLUDED.protein_g,
                   carbohydrates_g = EXCLUDED.carbohydrates_g, fat_g = EXCLUDED.fat_g,
                   fibre_g = EXCLUDED.fibre_g, source = EXCLUDED.source""",
            [{**r, "source": r.get("source")} for r in rows],
        )
    conn.commit()
    return len(rows)


# ---------------------------------------------------------------- passwords (salted scrypt)
_N, _R, _P = 2**14, 8, 1


def hash_password(password):
    salt = os.urandom(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P)
    return f"{salt.hex()}${digest.hex()}"


def verify_password(password, stored):
    try:
        salt_hex, digest_hex = stored.split("$")
        expected = bytes.fromhex(digest_hex)
        digest = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt_hex), n=_N, r=_R, p=_P)
    except ValueError:
        return False
    return hmac.compare_digest(digest, expected)


# ---------------------------------------------------------------- accounts
def register_user(conn, username, password):
    """Create an account. Returns the user_id, or None if the username is taken."""
    try:
        row = conn.execute(
            "INSERT INTO users (username, password_hash) VALUES (%s, %s) RETURNING user_id",
            (username, hash_password(password)),
        ).fetchone()
        conn.execute("INSERT INTO user_profiles (user_id) VALUES (%s)", (row["user_id"],))
        conn.commit()
        return row["user_id"]
    except psycopg.errors.UniqueViolation:
        conn.rollback()
        return None


def login_user(conn, username, password):
    """Return the user_id if the credentials are right, otherwise None."""
    row = conn.execute("SELECT user_id, password_hash FROM users WHERE username = %s", (username,)).fetchone()
    if row and verify_password(password, row["password_hash"]):
        return row["user_id"]
    return None


# ---------------------------------------------------------------- profile
def get_profile(conn, user_id):
    return conn.execute("SELECT * FROM user_profiles WHERE user_id = %s", (user_id,)).fetchone()


def update_profile(conn, user_id, **fields):
    allowed = {"age", "height_cm", "weight_kg", "activity_level", "goal"}
    fields = {k: v for k, v in fields.items() if k in allowed}
    if not fields:
        return
    assignments = ", ".join(f"{k} = %({k})s" for k in fields)  # keys come from the allow-list above
    conn.execute(f"UPDATE user_profiles SET {assignments} WHERE user_id = %(user_id)s", {**fields, "user_id": user_id})
    conn.commit()


# ---------------------------------------------------------------- foods and meals
def load_foods(conn):
    return conn.execute("SELECT * FROM food_items ORDER BY food_id").fetchall()


def save_meal(conn, user_id, raw_text, items):
    """Insert the approved payload into the staging table. The trigger processes it right away.

    items: list of {"food_id": int, "quantity_g": number}.
    Returns (status, error_message, entries) where entries are the new meal_entries rows.
    """
    payload = [{"food_id": int(i["food_id"]), "quantity_g": float(i["quantity_g"])} for i in items]
    staging = conn.execute(
        "INSERT INTO etl_staging (user_id, record_type, raw_text, payload) VALUES (%s, 'MEAL', %s, %s) RETURNING id",
        (user_id, raw_text, json.dumps(payload)),
    ).fetchone()
    conn.commit()
    row = conn.execute("SELECT status, error_message FROM etl_staging WHERE id = %s", (staging["id"],)).fetchone()
    entries = []
    if row["status"] == "PROCESSED":
        entries = conn.execute(
            """SELECT m.*, f.food_name FROM meal_entries m JOIN food_items f USING (food_id)
               WHERE m.staging_id = %s AND m.user_id = %s ORDER BY m.entry_id""",
            (staging["id"], user_id),
        ).fetchall()
    return row["status"], row["error_message"], entries


def get_history(conn, user_id, limit=20):
    return conn.execute(
        """SELECT m.consumed_at, f.food_name, m.quantity_g, m.calories_kcal, m.protein_g,
                  m.carbohydrates_g, m.fat_g, m.fibre_g
           FROM meal_entries m JOIN food_items f USING (food_id)
           WHERE m.user_id = %s ORDER BY m.consumed_at DESC, m.entry_id DESC LIMIT %s""",
        (user_id, limit),
    ).fetchall()


def get_entries_for_dashboard(conn, user_id):
    return conn.execute(
        """SELECT m.consumed_at, f.food_name, m.quantity_g, m.calories_kcal, m.protein_g,
                  m.carbohydrates_g, m.fat_g, m.fibre_g
           FROM meal_entries m JOIN food_items f USING (food_id)
           WHERE m.user_id = %s ORDER BY m.consumed_at""",
        (user_id,),
    ).fetchall()


if __name__ == "__main__":
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else DATASET_PATH
    with psycopg.connect(config.DATABASE_URL) as connection:
        print(f"Database ready. {setup(connection, path)} foods loaded.")
