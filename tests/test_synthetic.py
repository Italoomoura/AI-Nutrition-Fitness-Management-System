import random
import time
from datetime import date, timedelta, timezone

import numpy as np
import pytest

from database import db
from nutrition.etl import DATASET_PATH, calculate_burned, calculate_nutrients, load_food_dataset
from synthetic.generate import generate as _generate
from synthetic.generate import random_password_hash
from synthetic.model import (ACTIVITY_LEVELS, KCAL_PER_KG, SESSIONS_PER_WEEK, simulate)

END = date(2026, 12, 1)


def generate(*args, **kwargs):
    """The T31 and T32 tests do not look at heart rate, so they skip it (it is tested in test_synthetic_heart_rate.py)."""
    kwargs.setdefault("heart_rate", False)
    return _generate(*args, **kwargs)
CSV_ROWS = {int(r["food_id"]): r for r in load_food_dataset(DATASET_PATH)}
FOODS = [{"food_id": int(r["food_id"]), "category": r["category"], "serving_size_g": r["serving_size_g"],
          "calories_kcal": r["calories_kcal"]} for r in CSV_ROWS.values()]


EXERCISE_IDS = list(range(1, 31))                 # the 30 rows of fitness/exercise_met.csv


@pytest.fixture(scope="module")
def sim():
    return simulate(FOODS, users=60, days=60, seed=42, end_date=END)


# ------------------------------------------------------------------ the model (no database)

def test_same_seed_gives_the_same_data_and_another_seed_does_not(sim):
    again = simulate(FOODS, users=60, days=60, seed=42, end_date=END)
    assert np.array_equal(sim.weights, again.weights)
    assert all(np.array_equal(sim.meals[key], again.meals[key]) for key in sim.meals)
    assert sim.users == again.users
    other = simulate(FOODS, users=60, days=60, seed=43, end_date=END)
    assert not np.array_equal(sim.weights, other.weights)


def test_profiles_are_valid_and_the_target_weight_fits_the_goal(sim):
    assert [u["username"] for u in sim.users] == [f"synth_{i:04d}" for i in range(1, 61)]
    assert {u["goal"] for u in sim.users} == {"lose_weight", "gain_muscle", "maintain"}
    assert {u["adherence_level"] for u in sim.users} == {"high", "medium", "low"}
    for u in sim.users:
        assert 18 <= u["age"] <= 59
        assert u["sex"] in ("male", "female")
        assert 148 <= u["height_cm"] <= 200
        assert 45 <= u["start_weight_kg"] <= 150
        assert 30 <= u["target_weight_kg"] <= 300
        if u["goal"] == "lose_weight":
            assert u["target_weight_kg"] <= u["start_weight_kg"] - 2
        elif u["goal"] == "gain_muscle":
            assert u["target_weight_kg"] >= u["start_weight_kg"] + 2
        else:
            assert u["target_weight_kg"] == u["start_weight_kg"]


def test_weights_stay_between_40_and_200_and_dates_end_on_the_end_date(sim):
    assert sim.weights.shape == (60, 60)
    assert 40 <= sim.weights.min() and sim.weights.max() <= 200
    assert sim.days[-1] == END and sim.days[0] == END - timedelta(days=59)
    assert simulate(FOODS, 2, 3, 1).days[-1] == date.today() - timedelta(days=1)   # default: no future dates


def test_two_to_four_meals_a_day_inside_the_day(sim):
    meals = sim.meals
    key = meals["user"] * 1000 + meals["day"]
    pairs = np.unique(np.stack([key, meals["slot"]]), axis=1)
    per_day = np.bincount(np.unique(pairs[0], return_inverse=True)[1])
    assert per_day.min() >= 2 and per_day.max() <= 4
    assert len(np.unique(key)) == 60 * 60                                   # every user has meals on every day
    assert meals["minute"].min() >= 6 * 60 and meals["minute"].max() <= 20 * 60 + 30   # same UTC and Berlin day
    assert meals["quantity_g"].min() >= 10


def test_calories_follow_the_plan_and_weight_follows_energy_balance(sim):
    assert abs(sim.intake_kcal.mean() / sim.planned_kcal.mean() - 1) < 0.03
    assert (abs(sim.intake_kcal - sim.planned_kcal) / sim.planned_kcal > 0.25).mean() < 0.02
    lose_high = [i for i, u in enumerate(sim.users) if u["goal"] == "lose_weight" and u["adherence_level"] == "high"]
    lose_low = [i for i, u in enumerate(sim.users) if u["goal"] == "lose_weight" and u["adherence_level"] == "low"]

    def change(rows):
        return float(np.mean([sim.weights[i, :5].mean() - sim.weights[i, -5:].mean() for i in rows]))

    assert change(lose_high) > 1.5 > 0 > -3 < change(lose_low) < change(lose_high)   # adherence matters


def test_the_energy_constant_is_documented():
    assert KCAL_PER_KG == 7700
    import synthetic.model
    assert "7700" in synthetic.model.__doc__ and "approximation" in synthetic.model.__doc__


def test_a_food_group_without_foods_is_reported():
    with pytest.raises(ValueError, match="no foods"):
        simulate([f for f in FOODS if f["category"] != "Fruit"], 2, 2, 1, END)


def test_random_password_hashes_never_match():
    first, second = random_password_hash(), random_password_hash()
    assert first != second
    assert db.verify_password("password", first) is False


# ------------------------------------------------------------------ the database writer

@pytest.fixture
def conn(pg):
    generate(pg, users=0, do_reset=True)
    pg.commit()
    yield pg
    pg.rollback()
    generate(pg, users=0, do_reset=True)
    pg.commit()


SYNTHETIC = "user_id IN (SELECT user_id FROM users WHERE is_synthetic)"      # other tests leave rows in the tables


def one(conn, query, params=None):
    return conn.execute(query, params).fetchone()


def table_counts(conn):
    return one(conn, """SELECT (SELECT count(*) FROM users) AS users, (SELECT count(*) FROM user_profiles) AS profiles,
                               (SELECT count(*) FROM staging_records) AS staging,
                               (SELECT count(*) FROM integration_meals) AS meals,
                               (SELECT count(*) FROM integration_exercises) AS exercises,
                               (SELECT count(*) FROM integration_heart_rate_readings) AS readings,
                               (SELECT count(*) FROM integration_weight_log) AS weights""")


def test_foreign_keys_to_staging_are_indexed(conn):
    """Without these indexes deleting staging rows (--reset) scans the meals table once per row: 11 s instead of 0.3 s."""
    names = {r["indexname"] for r in conn.execute(
        "SELECT indexname FROM pg_indexes WHERE tablename IN ('integration_meals', 'integration_exercises')").fetchall()}
    assert {"idx_integration_meals_staging", "idx_integration_exercises_staging"} <= names


def test_reset_of_50_users_for_180_days_is_fast(conn):
    generate(conn, users=50, days=180, seed=1, end_date=END)
    started = time.perf_counter()
    assert generate(conn, users=0, do_reset=True)["deleted_users"] == 50
    assert time.perf_counter() - started < 20


def test_every_layer_is_written(conn):
    summary = generate(conn, users=6, days=20, seed=5, end_date=END)
    conn.commit()
    assert summary["users"] == 6 and summary["staging_rows"] == 120
    assert one(conn, "SELECT count(*) AS n FROM users WHERE is_synthetic")["n"] == 6
    assert one(conn, "SELECT count(*) AS n FROM user_profiles p JOIN users u USING (user_id) "
                     "WHERE u.is_synthetic AND p.target_weight_kg IS NOT NULL AND p.sex IS NOT NULL")["n"] == 6
    staging = one(conn, """SELECT count(*) AS n, count(DISTINCT (user_id, created_at::date)) AS days,
                                  count(*) FILTER (WHERE status = 'PROCESSED' AND record_type = 'MEAL'
                                                   AND raw_text = 'synthetic') AS ok
                           FROM staging_records WHERE record_type = 'MEAL' AND """ + SYNTHETIC)
    assert staging == {"n": 120, "days": 120, "ok": 120}                     # one row per user and day, no trigger work
    assert one(conn, f"SELECT count(*) AS n FROM integration_meals WHERE {SYNTHETIC}")["n"] == summary["meal_rows"]
    weights = one(conn, "SELECT count(*) AS n, min(weight_kg) AS low, max(weight_kg) AS high, "
                        f"max(logged_on) AS last FROM integration_weight_log WHERE {SYNTHETIC}")
    assert weights["n"] == 120 and 40 <= weights["low"] and weights["high"] <= 200 and weights["last"] == END
    assert one(conn, f"SELECT max(consumed_at) AS last FROM integration_meals WHERE {SYNTHETIC}")["last"].date() == END
    assert one(conn, f"SELECT count(*) AS n FROM staging_records WHERE {SYNTHETIC} AND status <> 'PROCESSED'")["n"] == 0


def test_payload_and_meal_rows_say_the_same(conn):
    generate(conn, users=5, days=15, seed=9, end_date=END)
    different = one(conn, """
        SELECT count(*) AS n
        FROM (SELECT s.id, e.ord, (e.elem ->> 'food_id')::INTEGER AS food_id, (e.elem ->> 'quantity_g')::NUMERIC AS q
              FROM staging_records s, jsonb_array_elements(s.payload) WITH ORDINALITY AS e(elem, ord)
              WHERE s.record_type = 'MEAL' AND s.user_id IN (SELECT user_id FROM users WHERE is_synthetic)) a
        FULL JOIN (SELECT staging_id AS id, row_number() OVER (PARTITION BY staging_id ORDER BY entry_id) AS ord,
                          food_id, quantity_g AS q FROM integration_meals
                   WHERE user_id IN (SELECT user_id FROM users WHERE is_synthetic)) b USING (id, ord)
        WHERE a.food_id IS DISTINCT FROM b.food_id OR a.q IS DISTINCT FROM b.q""")["n"]
    assert different == 0


def test_a_sample_of_20_rows_equals_the_python_reference(conn):
    generate(conn, users=8, days=30, seed=11, end_date=END)
    rows = conn.execute(f"SELECT * FROM integration_meals WHERE {SYNTHETIC} ORDER BY entry_id").fetchall()
    assert len(rows) > 500
    for row in random.Random(0).sample(rows, 20):
        expected = calculate_nutrients(CSV_ROWS[row["food_id"]], row["quantity_g"])
        for field, value in expected.items():
            assert row[field] == value, (row["entry_id"], field)


def test_the_same_seed_gives_the_same_totals_in_the_database(conn):
    def totals():
        return one(conn, f"""SELECT (SELECT count(*) FROM integration_meals WHERE {SYNTHETIC}) AS meals,
                                    (SELECT sum(calories_kcal) FROM integration_meals WHERE {SYNTHETIC}) AS kcal,
                                    (SELECT sum(weight_kg) FROM integration_weight_log WHERE {SYNTHETIC}) AS kg""")

    generate(conn, users=5, days=20, seed=3, end_date=END)
    first = totals()
    generate(conn, users=5, days=20, seed=3, end_date=END, do_reset=True)
    assert totals() == first
    generate(conn, users=5, days=20, seed=4, end_date=END, do_reset=True)
    assert totals() != first


def test_reset_deletes_only_synthetic_users(conn):
    real = db.register_user(conn, "real_person_t31", "a password")
    conn.execute("INSERT INTO staging_records (user_id, record_type, raw_text, payload) "
                 "VALUES (%s, 'MEAL', 'one apple', '[{\"food_id\": 1, \"quantity_g\": 100}]')", (real,))
    conn.execute("INSERT INTO integration_weight_log (user_id, logged_on, weight_kg) VALUES (%s, %s, 70)", (real, END))
    conn.commit()
    before = table_counts(conn)
    generate(conn, users=4, days=10, seed=1, end_date=END)
    conn.commit()
    assert table_counts(conn)["users"] == before["users"] + 4
    generate(conn, users=0, do_reset=True)
    conn.commit()
    assert table_counts(conn) == before                      # exactly the rows from before, nothing else deleted
    assert one(conn, "SELECT count(*) AS n FROM integration_meals WHERE user_id = %s", (real,))["n"] == 1
    assert one(conn, "SELECT count(*) AS n FROM users WHERE username = 'real_person_t31'")["n"] == 1
    conn.execute("DELETE FROM users WHERE user_id = %s", (real,))
    conn.commit()


def test_existing_synthetic_users_need_reset_and_the_future_is_refused(conn):
    generate(conn, users=2, days=3, seed=1, end_date=END)
    with pytest.raises(SystemExit, match="--reset"):
        generate(conn, users=2, days=3, seed=1, end_date=END)
    conn.rollback()
    with pytest.raises(ValueError, match="future"):
        generate(conn, users=1, days=1, seed=1, end_date=date.today() + timedelta(days=1))


def test_50_users_for_180_days_finish_in_under_two_minutes(conn):
    started = time.perf_counter()
    summary = generate(conn, users=50, days=180, seed=42, end_date=END)
    assert time.perf_counter() - started < 120
    assert summary["staging_rows"] == 9000 and summary["weight_rows"] == 9000
    assert one(conn, f"SELECT count(*) AS n FROM integration_weight_log WHERE {SYNTHETIC}")["n"] == 9000
    assert one(conn, f"SELECT count(*) AS n FROM user_profiles WHERE {SYNTHETIC} AND target_weight_kg IS NULL")["n"] == 0


# ====================================================================== exercise sessions (T32)
# ------------------------------------------------------------------ the model (no database)

@pytest.fixture(scope="module")
def big():
    """300 users x 70 days (10 weeks): enough users in every activity level for averages."""
    return simulate(FOODS, users=300, days=70, seed=7, end_date=END, exercise_ids=EXERCISE_IDS)


def per_week(sim_, users):
    """Average sessions per user and per 7 days for the given user positions."""
    days = len(sim_.days)
    return int(np.isin(sim_.sessions["user"], users).sum()) / len(users) / (days / 7)


def test_sessions_are_repeatable_and_depend_on_the_seed():
    a = simulate(FOODS, 40, 40, 5, END, EXERCISE_IDS).sessions
    b = simulate(FOODS, 40, 40, 5, END, EXERCISE_IDS).sessions
    c = simulate(FOODS, 40, 40, 6, END, EXERCISE_IDS).sessions
    assert all(np.array_equal(a[k], b[k]) for k in a)
    assert not np.array_equal(a["duration_min"][:50], c["duration_min"][:50])


def test_adding_exercise_does_not_change_meals_or_weights():
    """The sessions use their own random stream, so the T31 data of the same seed is exactly the same."""
    without = simulate(FOODS, 30, 40, 42, END)
    with_exercise = simulate(FOODS, 30, 40, 42, END, EXERCISE_IDS)
    assert len(without.sessions["user"]) == 0
    assert np.array_equal(without.weights, with_exercise.weights)
    assert np.array_equal(without.intake_kcal, with_exercise.intake_kcal)
    assert all(np.array_equal(without.meals[k], with_exercise.meals[k]) for k in without.meals)
    assert without.users == with_exercise.users


def test_no_exercise_table_means_no_sessions():
    assert len(simulate(FOODS, 5, 10, 1, END, exercise_ids=[]).sessions["user"]) == 0


def test_every_session_is_valid(big):
    s = big.sessions
    assert len(s["user"]) > 1000
    assert set(s["exercise_id"].tolist()) <= set(EXERCISE_IDS)
    assert s["duration_min"].min() == 20 and s["duration_min"].max() == 90 and (s["duration_min"] % 5 == 0).all()
    assert 6 * 60 <= s["minute"].min() and s["minute"].max() <= 20 * 60            # 06:00 to 20:00 UTC
    assert s["minute"].max() + 90 + 5 < 24 * 60                                      # the logging time stays on the same day
    assert 0 <= s["day"].min() and s["day"].max() < 70 and 0 <= s["user"].min() and s["user"].max() < 300


def test_one_session_a_day_and_zero_to_five_a_week(big):
    s = big.sessions
    pairs = set(zip(s["user"].tolist(), s["day"].tolist()))
    assert len(pairs) == len(s["user"])                                              # never two sessions on a day
    order = np.lexsort((s["day"], s["user"]))
    assert np.array_equal(order, np.arange(len(order)))                              # sorted by user and day
    weekly = {}
    for user, day in pairs:
        weekly[(user, day // 7)] = weekly.get((user, day // 7), 0) + 1
    assert max(weekly.values()) <= 5
    weeks_without = 300 * 10 - len(weekly)
    assert weeks_without > 0                                                         # some weeks have 0 sessions
    assert sorted(set(weekly.values())) == [1, 2, 3, 4, 5]


def test_a_short_last_week_cannot_hold_more_sessions_than_days():
    sim_ = simulate(FOODS, 200, 9, 3, END, EXERCISE_IDS)                            # weeks of 7 and 2 days
    last = sim_.sessions["day"] >= 7
    counts = np.bincount(sim_.sessions["user"][last], minlength=200)
    assert counts.max() <= 2 and counts.max() == 2


def test_higher_activity_level_means_more_sessions_on_average(big):
    level = np.array([u["activity_level"] for u in big.users])
    means = [per_week(big, np.flatnonzero(level == name)) for name in ACTIVITY_LEVELS]
    assert means == sorted(means) and len(set(means)) == 5                          # strictly increasing
    for name, mean in zip(ACTIVITY_LEVELS, means):                                  # and close to the table
        expected = sum(i * p for i, p in enumerate(SESSIONS_PER_WEEK[name]))
        assert mean == pytest.approx(expected, abs=0.35), name


def test_each_user_keeps_to_three_favourite_exercises(big):
    s = big.sessions
    for user in range(0, 300, 25):
        assert len(set(s["exercise_id"][s["user"] == user].tolist())) <= 3


def test_the_session_probabilities_are_complete():
    for name in ACTIVITY_LEVELS:
        assert len(SESSIONS_PER_WEEK[name]) == 6 and sum(SESSIONS_PER_WEEK[name]) == pytest.approx(1)


# ------------------------------------------------------------------ the database writer

def exercise_rows(conn, where=SYNTHETIC):
    return conn.execute(f"""SELECT e.*, x.met_value FROM integration_exercises e
                            JOIN integration_exercise_items x USING (exercise_id)
                            WHERE e.{where} ORDER BY e.entry_id""").fetchall()


def test_exercise_staging_rows_follow_the_t31_rule(conn):
    summary = generate(conn, users=6, days=30, seed=21, end_date=END)
    staging = one(conn, f"""SELECT count(*) AS n, count(DISTINCT (user_id, created_at::date)) AS user_days,
                                   count(*) FILTER (WHERE status = 'PROCESSED' AND raw_text = 'synthetic') AS ok
                            FROM staging_records WHERE record_type = 'EXERCISE' AND {SYNTHETIC}""")
    assert staging["n"] == summary["sessions"] > 20
    assert staging["ok"] == staging["n"]                                            # PROCESSED, so the trigger did not run
    # one row per user and day: no two EXERCISE rows share a user and the day of the session
    assert one(conn, f"""SELECT count(*) AS n FROM (SELECT user_id, performed_at::date FROM integration_exercises
                         WHERE {SYNTHETIC} GROUP BY 1, 2 HAVING count(*) > 1) t""")["n"] == 0
    # every staging row has exactly one exercise row, with the same exercise and duration as its payload
    assert one(conn, f"""
        SELECT count(*) AS n
        FROM staging_records s
        FULL JOIN integration_exercises e ON e.staging_id = s.id
        WHERE (s.record_type = 'EXERCISE' AND s.{SYNTHETIC} OR e.{SYNTHETIC})
          AND (s.id IS NULL OR e.entry_id IS NULL
               OR (s.payload -> 0 ->> 'exercise_id')::INTEGER <> e.exercise_id
               OR (s.payload -> 0 ->> 'duration_min')::NUMERIC <> e.duration_min
               OR jsonb_array_length(s.payload) <> 1)""")["n"] == 0


def test_calories_use_the_weight_of_that_day_and_equal_the_python_reference(conn):
    generate(conn, users=10, days=40, seed=22, end_date=END)
    rows = exercise_rows(conn)
    assert len(rows) > 50
    for row in rows:                                                                # every row, not only a sample
        assert row["calories_burned_kcal"] == calculate_burned(row["met_value"], row["weight_kg_used"], row["duration_min"])
    # the weight stored is the weight logged on the day of the session (1 decimal), not the profile weight
    assert one(conn, f"""SELECT count(*) AS n FROM integration_exercises e
                         JOIN integration_weight_log l ON l.user_id = e.user_id
                              AND l.logged_on = (e.performed_at AT TIME ZONE 'UTC')::date
                         WHERE e.{SYNTHETIC} AND e.weight_kg_used <> ROUND(l.weight_kg, 1)""")["n"] == 0
    assert len({r["weight_kg_used"] for r in rows}) > 20                            # it changes from day to day
    for row in random.Random(1).sample(rows, 20):                                   # the sample of 20 of the card
        assert row["calories_burned_kcal"] == calculate_burned(row["met_value"], row["weight_kg_used"], row["duration_min"])


def test_a_sample_gives_the_same_calories_in_the_real_procedure(conn):
    """T17 rule: ask process_staging_record (the trigger) for the same exercise, weight and minutes."""
    generate(conn, users=6, days=30, seed=23, end_date=END)
    rows = exercise_rows(conn)
    sample = random.Random(2).sample(rows, 20)
    real = db.register_user(conn, "real_person_t32", "a password")
    for row in sample:
        db.update_profile(conn, real, weight_kg=row["weight_kg_used"], age=30, height_cm=175, sex="male")
        status, error, entries = db.save_exercise(conn, real, "check", [{"exercise_id": row["exercise_id"],
                                                                         "duration_min": row["duration_min"]}])
        assert status == "PROCESSED", error
        got = conn.execute("SELECT calories_burned_kcal, weight_kg_used FROM integration_exercises "
                           "WHERE user_id = %s ORDER BY entry_id DESC LIMIT 1", (real,)).fetchone()
        assert got["calories_burned_kcal"] == row["calories_burned_kcal"]
        assert got["weight_kg_used"] == row["weight_kg_used"]
    conn.execute("DELETE FROM users WHERE user_id = %s", (real,))
    conn.commit()


def test_start_time_and_duration_are_in_the_columns_the_heart_rate_data_needs(conn):
    generate(conn, users=5, days=20, seed=24, end_date=END)
    rows = exercise_rows(conn)
    for row in rows:
        start = row["performed_at"].astimezone(timezone.utc)                       # the connection may use another zone
        assert 6 <= start.hour <= 20
        assert 20 <= row["duration_min"] <= 90
        assert row["created_at"] > start                                            # logged after the session
    assert max(r["performed_at"] for r in rows).astimezone(timezone.utc).date() <= END      # no future dates
    assert one(conn, f"SELECT count(*) AS n FROM integration_exercises WHERE {SYNTHETIC} AND "
                     "performed_at > now()")["n"] == 0


def test_sessions_per_week_by_activity_level_in_sql(conn):
    summary = generate(conn, users=80, days=84, seed=25, end_date=END)             # 12 weeks
    levels = conn.execute("""
        SELECT p.activity_level, count(DISTINCT u.user_id) AS users, count(e.entry_id) AS sessions,
               count(e.entry_id)::numeric / count(DISTINCT u.user_id) / 12 AS per_week
        FROM users u JOIN user_profiles p USING (user_id)
        LEFT JOIN integration_exercises e ON e.user_id = u.user_id
        WHERE u.is_synthetic GROUP BY p.activity_level""").fetchall()
    assert sum(r["sessions"] for r in levels) == summary["sessions"]
    by_level = {r["activity_level"]: r for r in levels if r["users"] >= 6}           # skip levels with very few users
    assert len(by_level) >= 4
    ordered = [float(by_level[name]["per_week"]) for name in ACTIVITY_LEVELS if name in by_level]
    assert ordered == sorted(ordered)


def test_reset_removes_the_sessions_and_keeps_the_real_ones(conn):
    real = db.register_user(conn, "real_exerciser_t32", "a password")
    db.update_profile(conn, real, weight_kg=70, age=30, height_cm=175, sex="male")
    assert db.save_exercise(conn, real, "walk", [{"exercise_id": 1, "duration_min": 30}])[0] == "PROCESSED"
    conn.commit()
    before = table_counts(conn)
    generate(conn, users=5, days=30, seed=26, end_date=END)
    conn.commit()
    assert table_counts(conn)["exercises"] > before["exercises"]
    generate(conn, users=0, do_reset=True)
    conn.commit()
    assert table_counts(conn) == before                                              # sessions and EXERCISE staging rows gone
    assert one(conn, "SELECT count(*) AS n FROM integration_exercises WHERE user_id = %s", (real,))["n"] == 1
    conn.execute("DELETE FROM users WHERE user_id = %s", (real,))
    conn.commit()


def test_reset_with_a_new_run_regenerates_the_same_sessions(conn):
    def totals():
        return one(conn, f"SELECT count(*) AS n, sum(calories_burned_kcal) AS kcal, sum(duration_min) AS minutes "
                         f"FROM integration_exercises WHERE {SYNTHETIC}")

    generate(conn, users=8, days=30, seed=27, end_date=END)
    first = totals()
    assert first["n"] > 0
    generate(conn, users=8, days=30, seed=27, end_date=END, do_reset=True)
    assert totals() == first
    generate(conn, users=8, days=30, seed=28, end_date=END, do_reset=True)
    assert totals() != first


def test_50_users_for_180_days_with_exercise_still_finish_fast(conn):
    started = time.perf_counter()
    summary = generate(conn, users=50, days=180, seed=42, end_date=END)
    assert time.perf_counter() - started < 120
    assert 2000 < summary["sessions"] < 3500
    assert one(conn, f"SELECT count(*) AS n FROM integration_exercises WHERE {SYNTHETIC}")["n"] == summary["sessions"]
