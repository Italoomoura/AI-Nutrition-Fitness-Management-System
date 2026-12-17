"""Synthetic users with meals, a weight history, exercise sessions and heart-rate readings (T31, T32, T33).

    python -m synthetic.generate --users 50 --days 180 --seed 42
    python -m synthetic.generate --users 50 --days 180 --seed 42 --reset      (delete synthetic data first)
    python -m synthetic.generate --users 0 --reset                            (only delete synthetic data)

The simulation is in synthetic/model.py. This file writes it to PostgreSQL:

* users (is_synthetic = TRUE, unusable random password hashes) and user_profiles with a target weight;
* one staging_records row per user and day (MEAL, already PROCESSED, raw_text 'synthetic'). A row inserted as
  PROCESSED does not fire the staging trigger, which would be too slow for bulk data;
* integration_meals with ONE set-based INSERT ... SELECT that uses the same formula as the stored procedure
  (ROUND(value * quantity_g / serving_size_g, 2));
* one integration_weight_log row per user and day;
* exercise sessions (T32): one staging_records row per user and day with a session (EXERCISE, PROCESSED, payload
  [{"exercise_id", "duration_min"}]) and ONE set-based INSERT ... SELECT into integration_exercises. The calories burned
  are ROUND(MET * weight_kg_used * duration_min / 60, 2) with the weight of THAT day from integration_weight_log
  (rounded to 1 decimal, as the column weight_kg_used stores it), the rule of process_staging_record (T17).
  performed_at is the start of the session and duration_min its length, which is what the heart-rate data (T33) needs;
* heart-rate readings (T33, synthetic/heart_rate.py): one reading per hour all day plus one per minute during every
  session, in integration_heart_rate_readings (context 'rest' or 'exercise'). About 7.5 million rows for 1000 users and
  180 days. They are loaded with a binary COPY built from NumPy arrays, 50 users at a time, never row by row.
  Use --no-heart-rate to skip them.

Everything happens in one transaction: it is complete or nothing is written.
Use --end-date to repeat a run exactly (the default end date is yesterday, and weekends depend on the date).
"""
import argparse
import csv
import json
import os
import struct
import sys
import time
from datetime import date, datetime, timedelta, timezone

import numpy as np
import psycopg
from psycopg.rows import tuple_row

import config
from nutrition.etl import DATASET_PATH
from synthetic.heart_rate import heart_rate_for_user
from synthetic.model import simulate

PLAN_TABLE = "synthetic_meal_plan"
EXERCISE_PLAN_TABLE = "synthetic_exercise_plan"
HEART_RATE_TABLE = "integration_heart_rate_readings"
HEART_RATE_BATCH_USERS = 50                       # users per batch: about 400,000 rows, 15 MB, written at once
POSTGRES_EPOCH_SECONDS = 946684800                # 2000-01-01 00:00:00 UTC in Unix seconds (the zero of a binary timestamptz)


def _fetch(conn, query, params=None):
    """All rows of a query as tuples (the connection may use dict rows, like the test fixture)."""
    with conn.cursor(row_factory=tuple_row) as cur:
        return cur.execute(query, params).fetchall()


def random_password_hash():
    """A hash in the format of database.db.hash_password that no password matches (nobody knows the secret)."""
    return f"{os.urandom(16).hex()}${os.urandom(64).hex()}"


def load_foods(conn, csv_path=DATASET_PATH):
    """Foods from the database with their category (the category is only in the CSV, matched by food_id)."""
    with open(csv_path, encoding="utf-8-sig", newline="") as file:
        categories = {int(row["food_id"]): row.get("category") for row in csv.DictReader(file)}
    rows = _fetch(conn, "SELECT food_id, serving_size_g, calories_kcal FROM integration_food_items")
    foods = [{"food_id": r[0], "serving_size_g": r[1], "calories_kcal": r[2], "category": categories.get(r[0])}
             for r in rows]
    if not foods:
        raise SystemExit("integration_food_items is empty. Run python -m database.db first.")
    return [f for f in foods if f["category"]]


def load_exercise_ids(conn):
    """The exercises of the reference table (integration_exercise_items)."""
    ids = [r[0] for r in _fetch(conn, "SELECT exercise_id FROM integration_exercise_items ORDER BY exercise_id")]
    if not ids:
        raise SystemExit("integration_exercise_items is empty. Run python -m database.db first.")
    return ids


def load_exercise_met(conn):
    """{exercise_id: MET} from the reference table (the heart rate rises with the MET value)."""
    return {int(r[0]): float(r[1]) for r in _fetch(conn, "SELECT exercise_id, met_value FROM integration_exercise_items")}


def reset(conn):
    """Delete the synthetic users and everything that belongs to them. Returns the number of users deleted."""
    return conn.execute("DELETE FROM users WHERE is_synthetic").rowcount


def _utc(day, minute):
    return datetime(day.year, day.month, day.day, tzinfo=timezone.utc) + timedelta(minutes=int(minute))


def generate(conn, users=50, days=180, seed=42, end_date=None, do_reset=False, heart_rate=True):
    """Write the synthetic data and return a summary dict. conn: psycopg connection (tuple rows)."""
    end_date = end_date or date.today() - timedelta(days=1)
    if end_date > date.today():
        raise ValueError("end_date must not be in the future.")
    started = time.perf_counter()
    foods = load_foods(conn)
    exercise_ids = load_exercise_ids(conn)

    deleted = 0
    with conn.transaction():
        if do_reset:
            deleted = reset(conn)
        if users == 0:
            return {"users": 0, "deleted_users": deleted, "seconds": time.perf_counter() - started}
        if _fetch(conn, "SELECT EXISTS (SELECT 1 FROM users WHERE is_synthetic)")[0][0]:
            raise SystemExit("Synthetic users already exist. Add --reset to delete them and generate again.")
        sim = simulate(foods, users, days, seed, end_date, exercise_ids)
        readings = _write(conn, sim, seed, heart_rate)
    summary = summarize(sim)
    summary.update(readings)
    summary.update({"deleted_users": deleted, "seconds": time.perf_counter() - started})
    return summary


def _write(conn, sim, seed=42, heart_rate=True):
    """Write everything. Returns the heart-rate row counts."""
    n_users, n_days = len(sim.users), len(sim.days)
    first_day = sim.days[0]
    rows = _fetch(
        conn,
        "INSERT INTO users (username, password_hash, is_synthetic, created_at) "
        "SELECT t.name, t.hash, TRUE, %s FROM unnest(%s::text[], %s::text[]) AS t(name, hash) "
        "RETURNING username, user_id",
        (_utc(first_day, 0), [u["username"] for u in sim.users],
         [random_password_hash() for _ in sim.users]))
    ids = dict(rows)
    user_ids = [ids[u["username"]] for u in sim.users]

    with conn.cursor() as cur:
        with cur.copy("COPY user_profiles (user_id, age, height_cm, weight_kg, activity_level, goal, sex, "
                      "target_weight_kg) FROM STDIN") as copy:
            for uid, u in zip(user_ids, sim.users):
                copy.write_row((uid, u["age"], u["height_cm"], u["weight_kg"], u["activity_level"], u["goal"],
                                u["sex"], u["target_weight_kg"]))

        # Reserve the staging ids first, so the meals can point to them without reading anything back.
        staging_ids = [r[0] for r in _fetch(
            conn, "SELECT nextval(pg_get_serial_sequence('staging_records', 'id')) FROM generate_series(1, %s)",
            (n_users * n_days,))]

        meals = sim.meals
        payloads = {}
        for user, day, food_id, quantity in zip(meals["user"].tolist(), meals["day"].tolist(),
                                                meals["food_id"].tolist(), meals["quantity_g"].tolist()):
            payloads.setdefault(user * n_days + day, []).append({"food_id": food_id, "quantity_g": quantity})
        # Items of one day keep the order of 'ord' because the arrays were built slot by slot.
        with cur.copy("COPY staging_records (id, user_id, record_type, raw_text, payload, status, created_at, "
                      "processed_at) FROM STDIN") as copy:
            for i in range(n_users):
                for d in range(n_days):
                    key = i * n_days + d
                    saved_at = _utc(sim.days[d], sim.last_minute[i, d] + 5)
                    copy.write_row((staging_ids[key], user_ids[i], "MEAL", "synthetic", json.dumps(payloads[key]),
                                    "PROCESSED", saved_at, saved_at))

        cur.execute(f"CREATE TEMP TABLE {PLAN_TABLE} (staging_id BIGINT, user_id INTEGER, ord INTEGER, "
                    "food_id INTEGER, quantity_g NUMERIC(8,2), day DATE, minute INTEGER)")
        with cur.copy(f"COPY {PLAN_TABLE} FROM STDIN") as copy:
            for user, day, order, food_id, quantity, minute in zip(
                    meals["user"].tolist(), meals["day"].tolist(), meals["ord"].tolist(),
                    meals["food_id"].tolist(), meals["quantity_g"].tolist(), meals["minute"].tolist()):
                copy.write_row((staging_ids[user * n_days + day], user_ids[user], order, food_id, quantity,
                                sim.days[day], minute))

        # The same formula as process_staging_record, for all rows at once.
        cur.execute(f"""
            INSERT INTO integration_meals (user_id, staging_id, food_id, quantity_g, calories_kcal, protein_g,
                                           carbohydrates_g, fat_g, fibre_g, consumed_at, created_at)
            SELECT p.user_id, p.staging_id, f.food_id, p.quantity_g,
                   ROUND(f.calories_kcal   * p.quantity_g / f.serving_size_g, 2),
                   ROUND(f.protein_g       * p.quantity_g / f.serving_size_g, 2),
                   ROUND(f.carbohydrates_g * p.quantity_g / f.serving_size_g, 2),
                   ROUND(f.fat_g           * p.quantity_g / f.serving_size_g, 2),
                   ROUND(f.fibre_g         * p.quantity_g / f.serving_size_g, 2),
                   (p.day + p.minute * INTERVAL '1 minute') AT TIME ZONE 'UTC',
                   s.created_at
            FROM {PLAN_TABLE} p
            JOIN integration_food_items f ON f.food_id = p.food_id
            JOIN staging_records s ON s.id = p.staging_id
            ORDER BY p.staging_id, p.ord""")
        cur.execute(f"DROP TABLE {PLAN_TABLE}")          # explicit: ON COMMIT DROP would wait for the caller's commit

        with cur.copy("COPY integration_weight_log (user_id, logged_on, weight_kg) FROM STDIN") as copy:
            for i in range(n_users):
                for d in range(n_days):
                    copy.write_row((user_ids[i], sim.days[d], float(sim.weights[i, d])))

        _write_sessions(conn, cur, sim, user_ids)
        if not heart_rate:
            return {"heart_rate_rows": 0, "heart_rate_rest": 0, "heart_rate_exercise": 0, "heart_rate_seconds": 0.0}
        return _write_heart_rate(conn, cur, sim, user_ids, seed)


def _binary_rows(user_id, seconds, bpm, context):
    """Rows in the PostgreSQL binary COPY format for (user_id INTEGER, ts TIMESTAMPTZ, bpm SMALLINT, context TEXT).
    Every row has the same size, so the whole block is one NumPy structured array: no Python loop per row."""
    size = len(context)
    dtype = np.dtype([("fields", ">i2"), ("n_user", ">i4"), ("user", ">i4"), ("n_ts", ">i4"), ("ts", ">i8"),
                      ("n_bpm", ">i4"), ("bpm", ">i2"), ("n_ctx", ">i4"), ("ctx", f"S{size}")])
    rows = np.empty(len(seconds), dtype=dtype)
    rows["fields"], rows["n_user"], rows["n_ts"], rows["n_bpm"], rows["n_ctx"] = 4, 4, 8, 2, size
    rows["user"] = user_id
    rows["ts"] = (seconds - POSTGRES_EPOCH_SECONDS) * 1_000_000          # microseconds since 2000-01-01 UTC
    rows["bpm"] = bpm
    rows["ctx"] = context.encode()
    return rows.tobytes()


def _write_heart_rate(conn, cur, sim, user_ids, seed):
    """Heart-rate readings of every user with ONE binary COPY (psycopg copy), built 50 users at a time."""
    started = time.perf_counter()
    met = load_exercise_met(conn)
    rest_rows = exercise_rows = 0
    with cur.copy(f"COPY {HEART_RATE_TABLE} (user_id, ts, bpm, context) FROM STDIN (FORMAT BINARY)") as copy:
        copy.write(b"PGCOPY\n\xff\r\n\x00" + struct.pack(">ii", 0, 0))      # signature, flags, header extension length
        for first in range(0, len(sim.users), HEART_RATE_BATCH_USERS):
            batch = range(first, min(first + HEART_RATE_BATCH_USERS, len(sim.users)))
            readings = {user: heart_rate_for_user(sim, user, met, seed) for user in batch}
            for kind, context in ((False, "rest"), (True, "exercise")):
                parts = []
                for user in batch:
                    seconds, bpm, is_exercise = readings[user]
                    pick = is_exercise == kind
                    order = np.argsort(seconds[pick], kind="stable")
                    parts.append((np.full(int(pick.sum()), user_ids[user], dtype=np.int64),
                                  seconds[pick][order], bpm[pick][order]))
                owner, seconds, bpm = (np.concatenate([p[i] for p in parts]) for i in range(3))
                copy.write(_binary_rows(owner, seconds, bpm, context))
                if kind:
                    exercise_rows += len(seconds)
                else:
                    rest_rows += len(seconds)
        copy.write(struct.pack(">h", -1))                                        # trailer
    return {"heart_rate_rows": rest_rows + exercise_rows, "heart_rate_rest": rest_rows,
            "heart_rate_exercise": exercise_rows, "heart_rate_seconds": time.perf_counter() - started}


def _write_sessions(conn, cur, sim, user_ids):
    """Staging rows and integration_exercises for the sessions. The weight log must already be written."""
    sessions = sim.sessions
    n = len(sessions["user"])
    if n == 0:
        return
    users, days = sessions["user"].tolist(), sessions["day"].tolist()
    exercises, minutes = sessions["exercise_id"].tolist(), sessions["duration_min"].tolist()
    starts = sessions["minute"].tolist()
    staging_ids = [r[0] for r in _fetch(
        conn, "SELECT nextval(pg_get_serial_sequence('staging_records', 'id')) FROM generate_series(1, %s)", (n,))]

    with cur.copy("COPY staging_records (id, user_id, record_type, raw_text, payload, status, created_at, "
                  "processed_at) FROM STDIN") as copy:
        for sid, user, day, exercise, duration, start in zip(staging_ids, users, days, exercises, minutes, starts):
            saved_at = _utc(sim.days[day], start + duration + 5)          # logged 5 minutes after the session
            copy.write_row((sid, user_ids[user], "EXERCISE", "synthetic",
                            json.dumps([{"exercise_id": exercise, "duration_min": duration}]),
                            "PROCESSED", saved_at, saved_at))

    cur.execute(f"CREATE TEMP TABLE {EXERCISE_PLAN_TABLE} (staging_id BIGINT, user_id INTEGER, exercise_id INTEGER, "
                "duration_min NUMERIC(7,2), day DATE, minute INTEGER)")
    with cur.copy(f"COPY {EXERCISE_PLAN_TABLE} FROM STDIN") as copy:
        for sid, user, day, exercise, duration, start in zip(staging_ids, users, days, exercises, minutes, starts):
            copy.write_row((sid, user_ids[user], exercise, duration, sim.days[day], start))

    # The rule of process_staging_record: ROUND(MET * weight_kg * duration_min / 60, 2). The weight is the one logged
    # on the day of the session, rounded to the 1 decimal that weight_kg_used stores (the calories use the stored value).
    cur.execute(f"""
        INSERT INTO integration_exercises (user_id, staging_id, exercise_id, duration_min, weight_kg_used,
                                           calories_burned_kcal, performed_at, created_at)
        SELECT p.user_id, p.staging_id, p.exercise_id, p.duration_min, w.used,
               ROUND(x.met_value * w.used * p.duration_min / 60, 2),
               (p.day + p.minute * INTERVAL '1 minute') AT TIME ZONE 'UTC',
               s.created_at
        FROM {EXERCISE_PLAN_TABLE} p
        JOIN integration_exercise_items x ON x.exercise_id = p.exercise_id
        JOIN integration_weight_log l ON l.user_id = p.user_id AND l.logged_on = p.day
        CROSS JOIN LATERAL (SELECT ROUND(l.weight_kg, 1) AS used) w
        JOIN staging_records s ON s.id = p.staging_id
        ORDER BY p.staging_id""")
    if cur.rowcount != n:
        raise RuntimeError(f"Expected {n} exercise rows but wrote {cur.rowcount}: a session has no weight or exercise.")
    cur.execute(f"DROP TABLE {EXERCISE_PLAN_TABLE}")


def summarize(sim):
    """Counts and averages for the console (computed from the simulation, not from the database)."""
    by_goal, by_level = {}, {}
    for u in sim.users:
        by_goal[u["goal"]] = by_goal.get(u["goal"], 0) + 1
        by_level[u["adherence_level"]] = by_level.get(u["adherence_level"], 0) + 1
    return {
        "users": len(sim.users), "days": len(sim.days), "first_day": sim.days[0], "last_day": sim.days[-1],
        "meal_rows": int(len(sim.meals["user"])), "weight_rows": int(sim.weights.size),
        "staging_rows": len(sim.users) * len(sim.days), "sessions": int(len(sim.sessions["user"])), "by_goal": by_goal, "by_level": by_level,
        "mean_kcal_per_day": float(sim.intake_kcal.mean()),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description="Generate synthetic users with meals, weight history and exercise.")
    parser.add_argument("--users", type=int, default=50, help="number of users (0 with --reset only deletes)")
    parser.add_argument("--days", type=int, default=180, help="days of history per user")
    parser.add_argument("--seed", type=int, default=42, help="random seed: the same seed gives the same data")
    parser.add_argument("--end-date", type=date.fromisoformat, default=None, metavar="YYYY-MM-DD",
                        help="last day of data (default: yesterday)")
    parser.add_argument("--reset", action="store_true", help="delete the synthetic users and their data first")
    parser.add_argument("--no-heart-rate", action="store_true",
                        help="skip the heart-rate readings (about 7.5 million rows for 1000 users x 180 days)")
    args = parser.parse_args(argv)

    with psycopg.connect(config.DATABASE_URL) as conn:
        summary = generate(conn, args.users, args.days, args.seed, args.end_date, args.reset, not args.no_heart_rate)
    if summary.get("deleted_users"):
        print(f"Deleted {summary['deleted_users']} synthetic users and their data.")
    if summary["users"]:
        print(f"Synthetic data ready in {summary['seconds']:.1f} s "
              f"(seed {args.seed}, {summary['first_day']} to {summary['last_day']}).")
        print(f"users: {summary['users']} | staging rows: {summary['staging_rows']:,} | "
              f"meal rows: {summary['meal_rows']:,} | weight rows: {summary['weight_rows']:,}")
        print(f"exercise sessions: {summary['sessions']:,} (one EXERCISE staging row each)")
        if summary["heart_rate_rows"]:
            print(f"heart-rate readings: {summary['heart_rate_rows']:,} (rest {summary['heart_rate_rest']:,}, "
                  f"exercise {summary['heart_rate_exercise']:,}) loaded in {summary['heart_rate_seconds']:.1f} s")
        print("goals: " + ", ".join(f"{k} {v}" for k, v in sorted(summary["by_goal"].items())))
        print("adherence: " + ", ".join(f"{k} {v}" for k, v in sorted(summary["by_level"].items())))
        print(f"average intake: {summary['mean_kcal_per_day']:.0f} kcal per day")
    return 0


if __name__ == "__main__":
    sys.exit(main())
