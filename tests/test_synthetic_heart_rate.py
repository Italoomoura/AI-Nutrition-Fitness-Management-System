"""T33: synthetic heart-rate readings (rest every hour, exercise every minute).

The first part needs no database. The second part writes to the test database and checks the table, the numbers of
the card (40 to 200 bpm, exercise higher than rest, 50 users in under 2 minutes, time_bucket on a hypertable).
"""
import csv
import time
from datetime import date, datetime, timedelta, timezone

import numpy as np
import pandas as pd
import pytest

from database import db
from synthetic.generate import generate, load_exercise_met, load_foods
from synthetic.heart_rate import (HOUR_OFFSET, MAX_BPM, MIN_BPM, RESTING_BPM, RESTING_RANGE, berlin_offset_hours,
                                  heart_rate_for_user, intensity, max_heart_rate, resting_level)
from synthetic.model import ACTIVITY_LEVELS, simulate
from tests.test_synthetic import END, FOODS

with open("fitness/exercise_met.csv", encoding="utf-8-sig", newline="") as _file:
    MET = {int(r["exercise_id"]): float(r["met_value"]) for r in csv.DictReader(_file)}


@pytest.fixture(scope="module")
def sim():
    """150 users x 60 days, with sessions."""
    return simulate(FOODS, users=150, days=60, seed=42, end_date=END, exercise_ids=list(MET))


@pytest.fixture(scope="module")
def readings(sim):
    return [heart_rate_for_user(sim, user, MET, 42) for user in range(150)]


def local_hour(seconds):
    """Europe/Berlin hour of the day of Unix seconds (with the summer time rule of the module)."""
    days = seconds // 86400
    offset = np.array([berlin_offset_hours(date(1970, 1, 1) + timedelta(days=int(d))) for d in days])
    return (seconds // 3600 + offset) % 24


# ------------------------------------------------------------------ the model (no database)
def test_the_rough_maximum_is_220_minus_age():
    assert max_heart_rate(30) == 190 and max_heart_rate(18) == 202 and max_heart_rate(59) == 161


def test_every_bpm_is_between_40_and_200_and_below_the_age_maximum(sim, readings):
    assert MIN_BPM == 40 and MAX_BPM == 200
    for user, (seconds, bpm, is_exercise) in enumerate(readings):
        assert bpm.dtype == np.int16 and len(seconds) == len(bpm) == len(is_exercise)
        assert bpm.min() >= 40 and bpm.max() <= 200
        assert bpm.max() <= max_heart_rate(sim.users[user]["age"]) - 1             # below the age-based maximum


def test_exercise_is_higher_than_rest_on_average_and_for_every_user_with_sessions(sim, readings):
    every_rest = np.concatenate([bpm[~ex] for _, bpm, ex in readings])
    every_exercise = np.concatenate([bpm[ex] for _, bpm, ex in readings])
    assert every_exercise.mean() > every_rest.mean() + 40
    for _, bpm, ex in readings:
        if ex.any():
            assert bpm[ex].mean() > bpm[~ex].mean() + 20


def test_one_rest_reading_an_hour_and_none_inside_a_workout(sim, readings):
    s = sim.sessions
    for user in (0, 1, 2, 3, 4, 5, 6, 7):
        seconds, _, ex = readings[user]
        rest = np.sort(seconds[~ex])
        assert len(np.unique(rest // 3600)) == len(rest)                          # never two in one hour
        expected = len(sim.days) * 24
        assert 0.94 * expected <= len(rest) <= expected                           # 1% missing, a few hours inside workouts
        mine = np.flatnonzero(s["user"] == user)
        for index in mine:
            first = (sim.days[s["day"][index]] - date(1970, 1, 1)).days * 86400 + int(s["minute"][index]) * 60
            last = first + int(s["duration_min"][index]) * 60
            assert not ((rest >= first) & (rest < last)).any()


def test_one_exercise_reading_a_minute_during_every_session(sim, readings):
    s = sim.sessions
    for user in (0, 1, 2, 3, 4, 5, 6, 7):
        seconds, _, ex = readings[user]
        exercise = seconds[ex]
        for index in np.flatnonzero(s["user"] == user):
            first = (sim.days[s["day"][index]] - date(1970, 1, 1)).days * 86400 + int(s["minute"][index]) * 60
            minutes = int(s["duration_min"][index])
            inside = exercise[(exercise >= first) & (exercise < first + minutes * 60)]
            assert set(((inside - first) // 60).tolist()) <= set(range(minutes))
            assert ((inside - first) % 60 == 0).all()                             # exactly on the minute
            assert 0.8 * minutes <= len(inside) <= minutes                       # 1% missing
            assert len(np.unique(inside)) == len(inside)
        assert len(exercise) <= int(s["duration_min"][s["user"] == user].sum())     # nothing outside the sessions


def test_the_night_is_lower_than_the_day(readings):
    night, day = [], []
    for seconds, bpm, ex in readings[:60]:
        hour = local_hour(seconds[~ex])
        night.append(bpm[~ex][(hour >= 2) & (hour <= 4)])
        day.append(bpm[~ex][(hour >= 12) & (hour <= 17)])
    assert np.concatenate(day).mean() - np.concatenate(night).mean() > 9


def test_more_active_users_rest_at_a_lower_heart_rate():
    big = simulate(FOODS, users=300, days=30, seed=9, end_date=END, exercise_ids=list(MET))
    by_level = {name: [] for name in ACTIVITY_LEVELS}
    for user in range(300):
        _, bpm, ex = heart_rate_for_user(big, user, MET, 9)
        by_level[big.users[user]["activity_level"]].append(bpm[~ex].mean())
    means = [float(np.mean(by_level[name])) for name in ACTIVITY_LEVELS]
    assert means == sorted(means, reverse=True) and len(set(means)) == 5
    assert all(len(v) >= 5 for v in by_level.values())


def test_the_resting_level_depends_on_activity_and_age_and_stays_between_54_and_80():
    rng = np.random.default_rng(0)
    draws = {(level, age): [resting_level({"activity_level": level, "age": age}, rng) for _ in range(400)]
             for level in ACTIVITY_LEVELS for age in (20, 55)}
    for values in draws.values():
        assert RESTING_RANGE[0] <= min(values) and max(values) <= RESTING_RANGE[1]
    for level in ACTIVITY_LEVELS:
        assert np.mean(draws[(level, 55)]) > np.mean(draws[(level, 20)]) + 2          # older: about +3.5 bpm
        assert np.mean(draws[(level, 20)]) == pytest.approx(RESTING_BPM[level] - 1.5, abs=1.2)
    assert [np.mean(draws[(level, 20)]) for level in ACTIVITY_LEVELS] == sorted(
        [np.mean(draws[(level, 20)]) for level in ACTIVITY_LEVELS], reverse=True)


def test_a_harder_exercise_gives_a_higher_heart_rate(sim, readings):
    s = sim.sessions
    mean_bpm, mets = [], []
    for user in range(60):
        seconds, bpm, ex = readings[user]
        for index in np.flatnonzero(s["user"] == user):
            first = (sim.days[s["day"][index]] - date(1970, 1, 1)).days * 86400 + int(s["minute"][index]) * 60
            inside = ex & (seconds >= first) & (seconds < first + int(s["duration_min"][index]) * 60)
            if inside.sum() >= 15:
                mean_bpm.append(bpm[inside].mean())
                mets.append(MET[int(s["exercise_id"][index])])
    mean_bpm, mets = np.array(mean_bpm), np.array(mets)
    assert mean_bpm[mets >= 8].mean() > mean_bpm[mets <= 4].mean() + 15
    assert np.corrcoef(mets, mean_bpm)[0, 1] > 0.4
    assert intensity(2.3) < intensity(5) < intensity(9.8) <= 0.9


def test_exercise_readings_rise_in_the_first_minutes(sim, readings):
    s = sim.sessions
    first_minute, tenth_minute = [], []
    for user in range(40):
        seconds, bpm, ex = readings[user]
        for index in np.flatnonzero(s["user"] == user):
            if s["duration_min"][index] < 30:
                continue
            first = (sim.days[s["day"][index]] - date(1970, 1, 1)).days * 86400 + int(s["minute"][index]) * 60
            for minute, bucket in ((0, first_minute), (10, tenth_minute)):
                hit = ex & (seconds == first + minute * 60)
                if hit.any():
                    bucket.append(int(bpm[hit][0]))
    assert np.mean(tenth_minute) > np.mean(first_minute) + 25


def test_about_one_reading_in_a_hundred_is_missing():
    quiet = simulate(FOODS, users=100, days=60, seed=2, end_date=END, exercise_ids=[])        # no workouts take hours away
    made = sum(len(heart_rate_for_user(quiet, user, MET, 2)[1]) for user in range(100))
    missing = 1 - made / (100 * 60 * 24)
    assert 0.007 <= missing <= 0.013


def test_the_projection_for_1000_users_and_180_days_is_7_to_10_million_rows(sim, readings):
    per_user_day = sum(len(r[1]) for r in readings) / (150 * 60)
    assert 7_000_000 <= per_user_day * 1000 * 180 <= 10_000_000


def test_the_same_seed_gives_the_same_readings_whatever_was_generated_before(sim):
    first = heart_rate_for_user(sim, 5, MET, 42)
    heart_rate_for_user(sim, 9, MET, 42)
    again = heart_rate_for_user(sim, 5, MET, 42)
    assert all(np.array_equal(a, b) for a, b in zip(first, again))
    other = heart_rate_for_user(sim, 5, MET, 43)
    assert not np.array_equal(first[1], other[1])


def test_a_user_without_sessions_still_has_hourly_readings():
    quiet = simulate(FOODS, users=3, days=10, seed=1, end_date=END, exercise_ids=[])
    seconds, bpm, ex = heart_rate_for_user(quiet, 0, MET, 1)
    assert not ex.any() and 200 <= len(bpm) <= 240 and bpm.min() >= 40


def test_summer_time_rule_matches_the_time_zone_database():
    for offset in range(0, 3 * 365):
        day = date(2025, 1, 1) + timedelta(days=offset)
        expected = pd.Timestamp(day.year, day.month, day.day, 12, tz="Europe/Berlin").utcoffset() // timedelta(hours=1)
        assert berlin_offset_hours(day) == expected, day
    assert len(HOUR_OFFSET) == 24 and HOUR_OFFSET.argmin() in (2, 3)


# ------------------------------------------------------------------ the database writer
@pytest.fixture
def conn(pg):
    generate(pg, users=0, do_reset=True)
    pg.commit()
    yield pg
    pg.rollback()
    generate(pg, users=0, do_reset=True)
    pg.commit()


SYNTHETIC = "user_id IN (SELECT user_id FROM users WHERE is_synthetic)"
TABLE = "integration_heart_rate_readings"


def one(conn, query, params=None):
    return conn.execute(query, params).fetchone()


def has_timescaledb(conn):
    with conn.transaction():
        return db.timescaledb_problem(conn) is None


def test_the_rows_in_the_database_are_exactly_the_ones_of_the_model(conn):
    summary = generate(conn, users=6, days=20, seed=31, end_date=END)
    assert summary["heart_rate_rows"] == summary["heart_rate_rest"] + summary["heart_rate_exercise"] > 2000
    counts = {r["context"]: r["n"] for r in conn.execute(
        f"SELECT context, count(*) AS n FROM {TABLE} WHERE {SYNTHETIC} GROUP BY context").fetchall()}
    assert counts == {"rest": summary["heart_rate_rest"], "exercise": summary["heart_rate_exercise"]}
    # the same readings as the model, for every user (the binary COPY wrote what the arrays held)
    met = load_exercise_met(conn)
    sim = simulate(load_foods(conn), 6, 20, 31, END, list(met))
    ids = [r["user_id"] for r in conn.execute("SELECT user_id FROM users WHERE is_synthetic ORDER BY username").fetchall()]
    for user in range(6):
        seconds, bpm, is_exercise = heart_rate_for_user(sim, user, met, 31)
        got = sorted((int(r["t"]), r["bpm"], r["context"]) for r in conn.execute(
            f"SELECT extract(epoch FROM ts)::bigint AS t, bpm, context FROM {TABLE} WHERE user_id = %s", (ids[user],)))
        expected = sorted(zip(seconds.tolist(), bpm.tolist(), np.where(is_exercise, "exercise", "rest").tolist()))
        assert got == expected


def test_bpm_is_between_40_and_200_and_exercise_is_higher_than_rest_in_sql(conn):
    generate(conn, users=10, days=30, seed=32, end_date=END)
    stats = one(conn, f"SELECT min(bpm) AS low, max(bpm) AS high, count(*) FILTER (WHERE bpm IS NULL) AS nulls, "
                      f"count(*) FILTER (WHERE context IS NULL OR context NOT IN ('rest', 'exercise')) AS odd "
                      f"FROM {TABLE} WHERE {SYNTHETIC}")
    assert 40 <= stats["low"] and stats["high"] <= 200 and stats["nulls"] == 0 and stats["odd"] == 0
    means = {r["context"]: float(r["m"]) for r in conn.execute(
        f"SELECT context, avg(bpm) AS m FROM {TABLE} WHERE {SYNTHETIC} GROUP BY context").fetchall()}
    assert means["exercise"] > means["rest"] + 40
    per_user = conn.execute(f"""SELECT user_id, avg(bpm) FILTER (WHERE context = 'exercise') AS ex,
                                       avg(bpm) FILTER (WHERE context = 'rest') AS rest
                                FROM {TABLE} WHERE {SYNTHETIC} GROUP BY user_id""").fetchall()
    assert all(r["ex"] is None or r["ex"] > r["rest"] for r in per_user)


def test_exercise_readings_are_inside_sessions_and_rest_readings_outside(conn):
    generate(conn, users=8, days=30, seed=33, end_date=END)
    inside = f"""EXISTS (SELECT 1 FROM integration_exercises e WHERE e.user_id = h.user_id AND h.ts >= e.performed_at
                          AND h.ts < e.performed_at + e.duration_min * INTERVAL '1 minute')"""
    assert one(conn, f"SELECT count(*) AS n FROM {TABLE} h WHERE h.{SYNTHETIC} AND h.context = 'exercise' AND NOT {inside}")["n"] == 0
    assert one(conn, f"SELECT count(*) AS n FROM {TABLE} h WHERE h.{SYNTHETIC} AND h.context = 'rest' AND {inside}")["n"] == 0
    assert one(conn, f"SELECT count(*) AS n FROM {TABLE} WHERE {SYNTHETIC} AND ts > now()")["n"] == 0


def test_time_bucket_works_on_the_hypertable(conn):
    if not has_timescaledb(conn):
        pytest.skip("the TimescaleDB extension is not available on the test database server")
    assert db.is_hypertable(conn)
    generate(conn, users=5, days=20, seed=34, end_date=END)
    rows = conn.execute(f"""SELECT time_bucket('1 day', ts) AS day, avg(bpm) AS avg_bpm, count(*) AS n
                            FROM {TABLE} WHERE {SYNTHETIC} GROUP BY 1 ORDER BY 1""").fetchall()
    assert len(rows) == 20
    assert all(40 <= r["avg_bpm"] <= 200 and r["n"] > 100 for r in rows)
    assert rows[-1]["day"] == datetime(END.year, END.month, END.day, tzinfo=timezone.utc)


def test_loading_50_users_for_180_days_takes_under_two_minutes(conn):
    started = time.perf_counter()
    summary = generate(conn, users=50, days=180, seed=42, end_date=END)
    assert time.perf_counter() - started < 120
    assert summary["heart_rate_seconds"] < 120
    assert 300_000 < summary["heart_rate_rows"] < 450_000                          # about 360,000 (7,300 per user)
    assert one(conn, f"SELECT count(*) AS n FROM {TABLE} WHERE {SYNTHETIC}")["n"] == summary["heart_rate_rows"]


def test_no_heart_rate_option_writes_nothing(conn):
    summary = generate(conn, users=3, days=10, seed=35, end_date=END, heart_rate=False)
    assert summary["heart_rate_rows"] == 0 and summary["sessions"] >= 0
    assert one(conn, f"SELECT count(*) AS n FROM {TABLE} WHERE {SYNTHETIC}")["n"] == 0
    assert one(conn, "SELECT count(*) AS n FROM users WHERE is_synthetic")["n"] == 3


def test_reset_removes_the_readings_and_keeps_the_real_ones(conn):
    real = db.register_user(conn, "real_wearer_t33", "a password")
    conn.execute(f"INSERT INTO {TABLE} (user_id, ts, bpm, context) VALUES (%s, %s, 61, 'rest')",
                 (real, datetime(2026, 12, 1, 8, 0, tzinfo=timezone.utc)))
    conn.commit()
    before = one(conn, f"SELECT count(*) AS n FROM {TABLE}")["n"]
    generate(conn, users=4, days=15, seed=36, end_date=END)
    conn.commit()
    assert one(conn, f"SELECT count(*) AS n FROM {TABLE}")["n"] > before + 1000
    generate(conn, users=0, do_reset=True)
    conn.commit()
    assert one(conn, f"SELECT count(*) AS n FROM {TABLE}")["n"] == before
    assert one(conn, f"SELECT count(*) AS n FROM {TABLE} WHERE user_id = %s", (real,))["n"] == 1
    conn.execute("DELETE FROM users WHERE user_id = %s", (real,))
    conn.commit()


def test_the_same_seed_gives_the_same_totals_after_a_reset(conn):
    def totals():
        return one(conn, f"SELECT count(*) AS n, sum(bpm) AS bpm, sum(extract(epoch FROM ts)) AS t "
                         f"FROM {TABLE} WHERE {SYNTHETIC}")

    generate(conn, users=6, days=20, seed=37, end_date=END)
    first = totals()
    generate(conn, users=6, days=20, seed=37, end_date=END, do_reset=True)
    assert totals() == first
    generate(conn, users=6, days=20, seed=38, end_date=END, do_reset=True)
    assert totals() != first


def test_the_table_is_still_usable_for_normal_inserts_after_a_binary_copy(conn):
    generate(conn, users=2, days=5, seed=39, end_date=END)
    real = db.register_user(conn, "real_after_copy_t33", "a password")
    conn.execute(f"INSERT INTO {TABLE} (user_id, ts, bpm, context) VALUES (%s, %s, 70, 'rest')",
                 (real, datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)))
    assert one(conn, f"SELECT count(*) AS n FROM {TABLE} WHERE user_id = %s", (real,))["n"] == 1
    conn.rollback()


# ------------------------------------------------------------------ guards that normal data rarely reaches
def test_the_age_based_cap_holds_even_for_an_impossible_intensity(sim, monkeypatch):
    """With a normal intensity the cap is almost never needed, so force an intensity of 160% of the reserve."""
    monkeypatch.setattr("synthetic.heart_rate.intensity", lambda met: np.full(len(np.atleast_1d(met)), 1.6))
    checked = 0
    for user in range(30):
        _, bpm, ex = heart_rate_for_user(sim, user, MET, 42)
        if ex.any():
            checked += 1
            assert bpm.max() <= min(max_heart_rate(sim.users[user]["age"]) - 1, 200)
            assert bpm[ex].max() >= min(max_heart_rate(sim.users[user]["age"]) - 1, 200) - 3     # and it really reached the cap
    assert checked > 10


def test_the_hour_after_a_workout_is_a_little_higher_than_other_daytime_rest(sim, readings):
    s = sim.sessions
    after, other = [], []
    for user in range(150):
        seconds, bpm, ex = readings[user]
        mine = np.flatnonzero(s["user"] == user)
        ends = np.array([(sim.days[s["day"][i]] - date(1970, 1, 1)).days * 86400 + (int(s["minute"][i]) + int(s["duration_min"][i])) * 60
                         for i in mine], dtype=np.int64)
        rest_seconds, rest_bpm = seconds[~ex], bpm[~ex]
        if len(ends) == 0:
            continue
        since = rest_seconds[:, None] - ends[None, :]
        near = ((since > 0) & (since <= 45 * 60)).any(axis=1)
        recent = ((since > 0) & (since <= 3 * 3600)).any(axis=1)
        hour = local_hour(rest_seconds)
        after.append(rest_bpm[near])
        other.append(rest_bpm[~recent & (hour >= 9) & (hour <= 22)])
    assert np.concatenate(after).mean() > np.concatenate(other).mean() + 3


def test_the_readings_do_not_depend_on_how_many_users_are_written_at_once(conn, monkeypatch):
    import synthetic.generate as module

    def totals():
        return one(conn, f"SELECT count(*) AS n, sum(bpm) AS bpm, sum(extract(epoch FROM ts)) AS t "
                         f"FROM {TABLE} WHERE {SYNTHETIC}")

    generate(conn, users=10, days=12, seed=40, end_date=END)
    first = totals()
    monkeypatch.setattr(module, "HEART_RATE_BATCH_USERS", 3)                  # batches of 3, 3, 3 and 1
    generate(conn, users=10, days=12, seed=40, end_date=END, do_reset=True)
    assert totals() == first
