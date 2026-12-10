
import pandas as pd
from getpass import getpass

from database import db
from analytics.dashboard import (
    build_exercise_frame,
    build_daily_balance,
    build_exercise_by_type,
)

username = "ExerciseDemo_92b963a1"
password = getpass("Enter your existing demo password: ")

with db.connect() as conn:

    user_id = db.login_user(conn, username, password)

    if user_id is None:
        raise RuntimeError("Demo login failed.")

    meals = db.get_entries_for_dashboard(conn, user_id)
    exercises = db.get_exercises_for_dashboard(conn, user_id)

    # Prepare food records
    meal_frame = pd.DataFrame(meals)

    meal_frame["calories_kcal"] = pd.to_numeric(
        meal_frame["calories_kcal"]
    )

    meal_frame["date"] = (
        pd.to_datetime(
            meal_frame["consumed_at"], utc=True
        )
        .dt.tz_convert("Europe/Berlin")
        .dt.date
    )

    # Prepare exercise records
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

    print("\n--- SQL TOTALS ---")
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
    print("PASS: Combined food and exercise day.")
    print("PASS: Food-only day.")
    print("PASS: Exercise-only day.")
    print("PASS: Total exercise minutes.")
    print("\nDemo username:", username)
