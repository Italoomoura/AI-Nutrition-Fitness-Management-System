"""Database layer: connection, setup, accounts (password hashing) and all queries.

Every query that touches user data is parameterised and filtered by user_id.
Run  python -m database.db [path/to/food_nutrition.csv]  once to create the tables and load integration_food_items.
"""
import csv
import hashlib
import hmac
import json
import os
import sys
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

import config
from nutrition.etl import DATASET_PATH, load_food_dataset

EXERCISE_CSV = Path(__file__).resolve().parent.parent / "fitness" / "exercise_met.csv"


def connect(url=None):
    return psycopg.connect(url or config.DATABASE_URL, row_factory=dict_row)


# ---------------------------------------------------------------- setup
def load_exercise_items(conn, csv_path=EXERCISE_CSV):
    """Load fitness/exercise_met.csv into integration_exercise_items. Safe to run again: existing rows are updated."""
    with open(csv_path, newline="", encoding="utf-8") as file:
        rows = [
            {"exercise_id": int(r["exercise_id"]), "exercise_name": r["exercise_name"].strip(),
             "met_value": r["met_value"], "source": (r.get("source") or "").strip() or None}
            for r in csv.DictReader(file)
            if (r.get("exercise_id") or "").strip()
        ]
    with conn.cursor() as cur:
        cur.executemany(
            """INSERT INTO integration_exercise_items (exercise_id, exercise_name, met_value, source)
               VALUES (%(exercise_id)s, %(exercise_name)s, %(met_value)s, %(source)s)
               ON CONFLICT (exercise_id) DO UPDATE SET
                   exercise_name = EXCLUDED.exercise_name, met_value = EXCLUDED.met_value,
                   source = EXCLUDED.source""",
            rows,
        )
    conn.commit()
    return len(rows)


def setup(conn, csv_path=DATASET_PATH):
    """Create tables, trigger and procedure (schema.sql) and load integration_food_items and integration_exercise_items from the CSVs."""
    conn.execute((Path(__file__).parent / "schema.sql").read_text(encoding="utf-8"))
    rows = load_food_dataset(csv_path)
    with conn.cursor() as cur:
        cur.executemany(
            """INSERT INTO integration_food_items (food_id, food_name, serving_size_g, calories_kcal, protein_g,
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
    load_exercise_items(conn)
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
    allowed = {"age", "height_cm", "weight_kg", "activity_level", "goal", "sex", "target_weight_kg"}
    fields = {k: v for k, v in fields.items() if k in allowed}
    if not fields:
        return
    assignments = ", ".join(f"{k} = %({k})s" for k in fields)  # keys come from the allow-list above
    conn.execute(f"UPDATE user_profiles SET {assignments} WHERE user_id = %(user_id)s", {**fields, "user_id": user_id})
    conn.commit()


# ---------------------------------------------------------------- weight log
def log_weight(conn, user_id, kg, day=None):
    """Save the weight of a day (today by default); logging the same day again replaces it. Returns the saved Decimal."""
    try:
        kg = Decimal(str(kg))
    except (InvalidOperation, ValueError):
        raise ValueError("The weight must be a number.")
    if not kg.is_finite() or not 20 <= kg <= 400:
        raise ValueError("The weight must be between 20 and 400 kg.")
    conn.execute(
        """INSERT INTO integration_weight_log (user_id, logged_on, weight_kg) VALUES (%s, %s, %s)
           ON CONFLICT (user_id, logged_on) DO UPDATE SET weight_kg = EXCLUDED.weight_kg""",
        (user_id, day or date.today(), kg),
    )
    conn.commit()
    return kg


def get_weights(conn, user_id):
    """All weights of the user, oldest first."""
    return conn.execute(
        "SELECT logged_on, weight_kg FROM integration_weight_log WHERE user_id = %s ORDER BY logged_on",
        (user_id,),
    ).fetchall()


# ---------------------------------------------------------------- foods and meals
def load_foods(conn):
    return conn.execute("SELECT * FROM integration_food_items ORDER BY food_id").fetchall()


def load_exercises(conn):
    return conn.execute("SELECT * FROM integration_exercise_items ORDER BY exercise_id").fetchall()


def save_meal(conn, user_id, raw_text, items):
    """Insert the approved payload into the staging table. The trigger processes it right away.

    items: list of {"food_id": int, "quantity_g": number}.
    Returns (status, error_message, entries) where entries are the new integration_meals rows.
    """
    payload = [{"food_id": int(i["food_id"]), "quantity_g": float(i["quantity_g"])} for i in items]
    staging = conn.execute(
        "INSERT INTO staging_records (user_id, record_type, raw_text, payload) VALUES (%s, 'MEAL', %s, %s) RETURNING id",
        (user_id, raw_text, json.dumps(payload)),
    ).fetchone()
    conn.commit()
    row = conn.execute("SELECT status, error_message FROM staging_records WHERE id = %s", (staging["id"],)).fetchone()
    entries = []
    if row["status"] == "PROCESSED":
        entries = conn.execute(
            """SELECT m.*, f.food_name FROM integration_meals m JOIN integration_food_items f USING (food_id)
               WHERE m.staging_id = %s AND m.user_id = %s ORDER BY m.entry_id""",
            (staging["id"], user_id),
        ).fetchall()
    return row["status"], row["error_message"], entries


def get_history(conn, user_id, limit=20):
    return conn.execute(
        """SELECT m.consumed_at, f.food_name, m.quantity_g, m.calories_kcal, m.protein_g,
                  m.carbohydrates_g, m.fat_g, m.fibre_g
           FROM integration_meals m JOIN integration_food_items f USING (food_id)
           WHERE m.user_id = %s ORDER BY m.consumed_at DESC, m.entry_id DESC LIMIT %s""",
        (user_id, limit),
    ).fetchall()


def get_entries_for_dashboard(conn, user_id):
    return conn.execute(
        """SELECT m.consumed_at, f.food_name, m.quantity_g, m.calories_kcal, m.protein_g,
                  m.carbohydrates_g, m.fat_g, m.fibre_g
           FROM integration_meals m JOIN integration_food_items f USING (food_id)
           WHERE m.user_id = %s ORDER BY m.consumed_at""",
        (user_id,),
    ).fetchall()


def save_exercise(conn, user_id, raw_text, items):
    """Insert the approved exercise payload into the staging table; the trigger calculates the calories.

    items: list of {"exercise_id": int, "duration_min": number}.
    Returns (status, error_message, entries) where entries are the new integration_exercises rows.
    """
    payload = [{"exercise_id": int(i["exercise_id"]), "duration_min": float(i["duration_min"])} for i in items]
    staging = conn.execute(
        "INSERT INTO staging_records (user_id, record_type, raw_text, payload) VALUES (%s, 'EXERCISE', %s, %s) RETURNING id",
        (user_id, raw_text, json.dumps(payload)),
    ).fetchone()
    conn.commit()
    row = conn.execute("SELECT status, error_message FROM staging_records WHERE id = %s", (staging["id"],)).fetchone()
    entries = []
    if row["status"] == "PROCESSED":
        entries = conn.execute(
            """SELECT e.*, i.exercise_name, i.met_value
               FROM integration_exercises e JOIN integration_exercise_items i USING (exercise_id)
               WHERE e.staging_id = %s AND e.user_id = %s ORDER BY e.entry_id""",
            (staging["id"], user_id),
        ).fetchall()
    return row["status"], row["error_message"], entries


def get_exercises(conn, user_id, limit=50):
    return conn.execute(
        """SELECT e.entry_id, e.performed_at, e.duration_min, e.calories_burned_kcal,
                  i.exercise_name, i.met_value
           FROM integration_exercises e JOIN integration_exercise_items i USING (exercise_id)
           WHERE e.user_id = %s ORDER BY e.performed_at DESC, e.entry_id DESC LIMIT %s""",
        (user_id, limit),
    ).fetchall()


def get_exercises_for_dashboard(conn, user_id):
    """Return all exercise records for the user's dashboard."""
    return conn.execute(
        """SELECT e.performed_at,
                  e.duration_min,
                  e.calories_burned_kcal,
                  i.exercise_name
           FROM integration_exercises e
           JOIN integration_exercise_items i USING (exercise_id)
           WHERE e.user_id = %s
           ORDER BY e.performed_at, e.entry_id""",
        (user_id,),
    ).fetchall()


if __name__ == "__main__":
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else DATASET_PATH
    with psycopg.connect(config.DATABASE_URL) as connection:
        foods = setup(connection, path)
        exercises = connection.execute("SELECT count(*) AS n FROM integration_exercise_items").fetchone()[0]
        print(f"Database ready. {foods} foods and {exercises} exercises loaded.")