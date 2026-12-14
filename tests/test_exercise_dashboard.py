import uuid
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pandas as pd
import pytest

from database import db

from analytics.dashboard import (
    build_frame,
    build_exercise_frame,
    build_daily_balance,
    build_exercise_by_type,
)

DAY = date(2026, 12, 10)


def make_meals():
    return pd.DataFrame([
        {
            "date": DAY,
            "calories_kcal": 500.0,
        },
        {
            "date": DAY,
            "calories_kcal": 300.0,
        },
    ])


def make_exercises():
    return build_exercise_frame([
        {
            "performed_at": "2026-12-10T10:00:00Z",
            "exercise_name": "Walking",
            "duration_min": 30,
            "calories_burned_kcal": 120,
        },
        {
            "performed_at": "2026-12-10T12:00:00Z",
            "exercise_name": "Running",
            "duration_min": 20,
            "calories_burned_kcal": 180,
        },
    ])


def test_food_and_exercise_balance():
    daily = build_daily_balance(
        make_meals(), make_exercises(), DAY, DAY
    )

    row = daily.iloc[0]

    assert row["calories_eaten"] == pytest.approx(800)
    assert row["calories_burned"] == pytest.approx(300)
    assert row["exercise_minutes"] == pytest.approx(50)
    assert row["net_calories"] == pytest.approx(500)


def test_food_only_day():
    daily = build_daily_balance(
        make_meals(), build_exercise_frame([]), DAY, DAY
    )

    row = daily.iloc[0]

    assert row["calories_eaten"] == 800
    assert row["calories_burned"] == 0
    assert row["exercise_minutes"] == 0
    assert row["net_calories"] == 800


def test_exercise_only_day():
    daily = build_daily_balance(
        pd.DataFrame(), make_exercises(), DAY, DAY
    )

    row = daily.iloc[0]

    assert row["calories_eaten"] == 0
    assert row["calories_burned"] == 300
    assert row["exercise_minutes"] == 50
    assert row["net_calories"] == -300


def test_empty_dashboard():
    daily = build_daily_balance(
        pd.DataFrame(),
        build_exercise_frame([]),
        DAY,
        DAY,
    )

    row = daily.iloc[0]

    assert row["calories_eaten"] == 0
    assert row["calories_burned"] == 0
    assert row["exercise_minutes"] == 0
    assert row["net_calories"] == 0


def test_exercise_by_type():
    result = build_exercise_by_type(make_exercises())

    totals = result.set_index(
        "exercise_name"
    )["duration_min"].to_dict()

    assert totals == {
        "Walking": 30,
        "Running": 20,
    }


def test_repeated_exercise_type():
    exercises = make_exercises()

    repeated = pd.concat(
        [exercises, exercises.iloc[[0]]],
        ignore_index=True,
    )

    result = build_exercise_by_type(repeated)

    totals = result.set_index(
        "exercise_name"
    )["duration_min"].to_dict()

    assert totals["Walking"] == 60
    assert totals["Running"] == 20


def test_missing_days_are_zero():
    daily = build_daily_balance(
        make_meals(),
        make_exercises(),
        date(2026, 12, 8),
        DAY,
    )

    assert len(daily) == 3
    assert daily["calories_eaten"].tolist() == [0, 0, 800]
    assert daily["calories_burned"].tolist() == [0, 0, 300]
    assert daily["net_calories"].tolist() == [0, 0, 500]


def test_date_range_excludes_other_days():
    daily = build_daily_balance(
        make_meals(),
        make_exercises(),
        date(2026, 12, 8),
        date(2026, 12, 9),
    )

    assert daily["calories_eaten"].sum() == 0
    assert daily["calories_burned"].sum() == 0
    assert daily["exercise_minutes"].sum() == 0


def test_berlin_timezone_conversion():
    exercises = build_exercise_frame([
        {
            "performed_at": "2026-12-09T23:30:00Z",
            "exercise_name": "Walking",
            "duration_min": 30,
            "calories_burned_kcal": 120,
        }
    ])

    assert exercises.iloc[0]["date"] == DAY


def test_empty_exercise_by_type():
    result = build_exercise_by_type(
        build_exercise_frame([])
    )

    assert result.empty
    assert list(result.columns) == [
        "exercise_name",
        "duration_min",
    ]

def test_balance_matches_the_database(pg):
    berlin = ZoneInfo("Europe/Berlin")

    uid = db.register_user(
        pg,
        f"bal_{uuid.uuid4().hex[:8]}",
        "password123",
    )

    db.update_profile(pg, uid, weight_kg=60)

    foods = {
        f["food_name"]: f["food_id"]
        for f in db.load_foods(pg)
    }

    exercises = {
        e["exercise_name"]: e["exercise_id"]
        for e in db.load_exercises(pg)
    }

    banana = foods["Banana"]
    bicycling = exercises["Bicycling, general"]
    yoga = exercises["Yoga, Hatha"]

    def stamp(table, column, day):
        pg.execute(
            f"UPDATE {table} SET {column} = %s "
            f"WHERE user_id = %s "
            f"AND {column} = ("
            f"SELECT max({column}) FROM {table} "
            f"WHERE user_id = %s)",
            (
                datetime(
                    2026, 12, day, 12, 0,
                    tzinfo=berlin,
                ),
                uid,
                uid,
            ),
        )
        pg.commit()

    db.save_meal(
        pg,
        uid,
        "banana",
        [{"food_id": banana, "quantity_g": 200}],
    )

    stamp("integration_meals", "consumed_at", 8)

    db.save_exercise(
        pg,
        uid,
        "bike",
        [{
            "exercise_id": bicycling,
            "duration_min": 30,
        }],
    )

    stamp("integration_exercises", "performed_at", 8)

    db.save_exercise(
        pg,
        uid,
        "yoga",
        [{
            "exercise_id": yoga,
            "duration_min": 60,
        }],
    )

    stamp("integration_exercises", "performed_at", 10)

    meals = build_frame(
        db.get_entries_for_dashboard(pg, uid)
    )

    exercise_frame = build_exercise_frame(
        db.get_exercises_for_dashboard(pg, uid)
    )

    daily = build_daily_balance(
        meals,
        exercise_frame,
        date(2026, 12, 8),
        date(2026, 12, 10),
    )

    totals = pg.execute(
        """
        SELECT
            (
                SELECT COALESCE(SUM(calories_kcal), 0)
                FROM integration_meals
                WHERE user_id = %(u)s
            ) AS eaten,
            COALESCE(
                SUM(calories_burned_kcal), 0
            ) AS burned,
            COALESCE(
                SUM(duration_min), 0
            ) AS minutes
        FROM integration_exercises
        WHERE user_id = %(u)s
        """,
        {"u": uid},
    ).fetchone()

    assert daily["calories_eaten"].sum() == pytest.approx(
        float(totals["eaten"])
    )

    assert daily["calories_burned"].sum() == pytest.approx(
        float(totals["burned"])
    )

    assert daily["exercise_minutes"].sum() == pytest.approx(
        float(totals["minutes"])
    )

    assert daily["calories_eaten"].tolist() == [178, 0, 0]

    assert daily["calories_burned"].tolist() == [210, 0, 138]

    assert daily["exercise_minutes"].tolist() == [30, 0, 60]

    assert daily["net_calories"].tolist() == [-32, 0, -138]