
from datetime import datetime
from getpass import getpass
from uuid import uuid4
from zoneinfo import ZoneInfo

from database import db
from analytics.dashboard import (
    build_frame,
    build_exercise_frame,
    build_daily_balance,
    build_exercise_by_type,
)

username = "ExerciseDemo_" + uuid4().hex[:8]
password = getpass("Choose demo password (min 8 characters): ")

if len(password) < 8:
    raise ValueError("Password must contain at least 8 characters.")

berlin = ZoneInfo("Europe/Berlin")


def timestamp(day):
    return datetime(2026, 12, day, 12, 0, tzinfo=berlin)


with db.connect() as conn:

    user_id = db.register_user(conn, username, password)

    if user_id is None:
        raise RuntimeError("Demo account creation failed.")

    print("Demo username:", username)

    db.update_profile(
        conn,
        user_id,
        weight_kg=60
    )

    # Day 1: Food and exercise
    status, error, entries = db.save_meal(
        conn,
        user_id,
        "Dashboard demo: banana and avocado",
        [
            {"food_id": 1, "quantity_g": 200},
            {"food_id": 4, "quantity_g": 100},
        ],
    )

    if status != "PROCESSED":
        raise RuntimeError(error)

    conn.execute(
        """
        UPDATE integration_meals
        SET consumed_at = %s
        WHERE user_id = %s
        """,
        (timestamp(8), user_id),
    )
    conn.commit()

    status, error, entries = db.save_exercise(
        conn,
        user_id,
        "Dashboard demo: bicycling",
        [
            {"exercise_id": 2, "duration_min": 30}
        ],
    )

    if status != "PROCESSED":
        raise RuntimeError(error)

    conn.execute(
        """
        UPDATE integration_exercises
        SET performed_at = %s
        WHERE user_id = %s
        """,
        (timestamp(8), user_id),
    )
    conn.commit()

    # Day 2: Food only
    status, error, entries = db.save_meal(
        conn,
        user_id,
        "Dashboard demo: apple",
        [
            {"food_id": 2, "quantity_g": 200}
        ],
    )

    if status != "PROCESSED":
        raise RuntimeError(error)

    conn.execute(
        """
        UPDATE integration_meals
        SET consumed_at = %s
        WHERE user_id = %s
          AND consumed_at <> %s
        """,
        (timestamp(9), user_id, timestamp(8)),
    )
    conn.commit()

    # Day 3: Exercise only
    status, error, entries = db.save_exercise(
        conn,
        user_id,
        "Dashboard demo: yoga",
        [
            {"exercise_id": 8, "duration_min": 60}
        ],
    )

    if status != "PROCESSED":
        raise RuntimeError(error)

    conn.execute(
        """
        UPDATE integration_exercises
        SET performed_at = %s
        WHERE user_id = %s
          AND performed_at <> %s
        """,
        (timestamp(10), user_id, timestamp(8)),
    )
    conn.commit()

    # Read actual database records
    meals = db.get_entries_for_dashboard(conn, user_id)
    exercises = db.get_exercises_for_dashboard(conn, user_id)

    print("\n--- FOOD DATABASE RECORDS ---")
    for row in meals:
        print(row)

    print("\n--- EXERCISE DATABASE RECORDS ---")
    for row in exercises:
        print(row)

    meal_frame = build_frame(meals)
    exercise_frame = build_exercise_frame(exercises)

    daily = build_daily_balance(
        meal_frame,
        exercise_frame,
        "2026-12-08",
        "2026-12-10",
    )

    print("\n--- DAILY BALANCE ---")
    print(daily.to_string(index=False))

    print("\n--- EXERCISE BY TYPE ---")
    print(
        build_exercise_by_type(exercise_frame)
        .to_string(index=False)
    )

    print("\n--- SQL TOTALS ---")

    food_total = conn.execute(
        """
        SELECT COALESCE(SUM(calories_kcal), 0) AS eaten
        FROM integration_meals
        WHERE user_id = %s
        """,
        (user_id,),
    ).fetchone()

    exercise_total = conn.execute(
        """
        SELECT
            COALESCE(SUM(calories_burned_kcal), 0) AS burned,
            COALESCE(SUM(duration_min), 0) AS minutes
        FROM integration_exercises
        WHERE user_id = %s
        """,
        (user_id,),
    ).fetchone()

    print(food_total)
    print(exercise_total)

    assert abs(
        daily["calories_eaten"].sum()
        - float(food_total["eaten"])
    ) < 0.01

    assert abs(
        daily["calories_burned"].sum()
        - float(exercise_total["burned"])
    ) < 0.01

    assert abs(
        daily["exercise_minutes"].sum()
        - float(exercise_total["minutes"])
    ) < 0.01

    assert daily["calories_eaten"].tolist() == [338, 104, 0]
    assert daily["calories_burned"].tolist() == [210, 0, 138]
    assert daily["exercise_minutes"].tolist() == [30, 0, 60]
    assert daily["net_calories"].tolist() == [128, 104, -138]

    print("\nPASS: Dashboard values match database values.")
    print("Demo username:", username)
    print("Login using the password you entered.")
