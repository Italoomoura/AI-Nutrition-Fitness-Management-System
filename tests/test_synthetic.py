"""Synthetic data generator (T31): model rules without a database, and the database writer."""
import random
import time
from datetime import date, timedelta
from decimal import Decimal

import numpy as np
import pytest

from database import db
from nutrition.etl import DATASET_PATH, calculate_nutrients, load_food_dataset
from synthetic.generate import generate, random_password_hash
from synthetic.model import KCAL_PER_KG, simulate

END = date(2026, 12, 1)
CSV_ROWS = {int(r["food_id"]): r for r in load_food_dataset(DATASET_PATH)}
FOODS = [{"food_id": int(r["food_id"]), "category": r["category"], "serving_size_g": r["serving_size_g"],
          "calories_kcal": r["calories_kcal"]} for r in CSV_ROWS.values()]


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
                           FROM staging_records WHERE """ + SYNTHETIC)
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
              WHERE s.user_id IN (SELECT user_id FROM users WHERE is_synthetic)) a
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
