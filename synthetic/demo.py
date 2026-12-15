"""The demo users (T44): one user with 180 days of history and one empty user, plus the "three layers" example.

    python -m synthetic.demo                create the users (fails if they exist)
    python -m synthetic.demo --reset        delete both users and create them again
    python -m synthetic.demo --layers       print the three layers for the latest meal that the demo user logged (live)
    python -m synthetic.demo --offline-entry  the BACKUP of the meal step: saves the demo meal and exercise without the AI

THE DEMO USER ``demo`` (password ``demo-pass-123``): goal lose weight, 180 days of meals, weight, exercise sessions and heart rate, made by the
simulation of synthetic/model.py for ONE user (seed 11: a 51-year-old man, 87.9 kg now, target 85.2 kg). Unlike the generated users it is NOT
``is_synthetic``: ``python -m synthetic.generate --reset`` deletes only synthetic users, so the demo user survives it, and it can log in.
It is left out of the training data of the forecast model (the model uses only ``is_synthetic`` users).

THE EMPTY USER ``demo_new`` (same password): an account with an empty profile and no data, for the "new user" part of the demo.

The history ends yesterday, so "today" is empty and the meal logged live in the demo is the only entry of today.
"""
import argparse
import json
import sys
from datetime import date, timedelta

import psycopg

import config
from database import db
from synthetic import generate
from synthetic.model import simulate

DEMO_USER = "demo"
NEW_USER = "demo_new"
PASSWORD = "demo-pass-123"
DEMO_SEED = 11                    # a lose-weight user with a clear story (checked by the tests)
DEMO_DAYS = 180
DEMO_USERS = (DEMO_USER, NEW_USER)

# The meal of the demo, and the JSON that Gemini gives for it (the tests and the backup use this answer instead of the AI).
DEMO_MEAL_TEXT = "I ate 150g of chicken breast and 100g of broccoli and then went jogging for 30 minutes"
DEMO_MEAL_JSON = {"foods": [{"food_name": "chicken breast", "quantity_g": 150}, {"food_name": "broccoli", "quantity_g": 100}],
                  "exercises": [{"exercise_name": "jogging", "duration_min": 30}]}


class DemoError(Exception):
    pass


def existing(conn):
    """The demo usernames that exist."""
    rows = generate._fetch(conn, "SELECT username FROM users WHERE username = ANY(%s) ORDER BY username", (list(DEMO_USERS),))
    return [r[0] for r in rows]


def reset(conn):
    """Delete the demo users and everything that belongs to them (the foreign keys cascade). Returns how many users were deleted."""
    return conn.execute("DELETE FROM users WHERE username = ANY(%s)", (list(DEMO_USERS),)).rowcount


def create(conn, end_date=None, seed=DEMO_SEED, days=DEMO_DAYS, heart_rate=True):
    """Create both users in ONE transaction (complete or nothing). Returns {"user_id", "new_user_id", "first_day", "last_day", ...}."""
    end_date = end_date or date.today() - timedelta(days=1)
    found = existing(conn)
    if found:
        raise DemoError(f"The demo users already exist ({', '.join(found)}). Add --reset to delete and create them again.")
    foods = generate.load_foods(conn)
    exercise_ids = generate.load_exercise_ids(conn)
    with conn.transaction():
        sim = simulate(foods, 1, days, seed, end_date, exercise_ids)
        sim.users[0]["username"] = DEMO_USER                      # the generator writes it as a synthetic user: fixed right below
        readings = generate._write(conn, sim, seed, heart_rate)
        user_id = generate._fetch(conn, "UPDATE users SET is_synthetic = FALSE, password_hash = %s WHERE username = %s RETURNING user_id",
                                  (db.hash_password(PASSWORD), DEMO_USER))[0][0]
        new_id = generate._fetch(conn, "INSERT INTO users (username, password_hash) VALUES (%s, %s) RETURNING user_id",
                                 (NEW_USER, db.hash_password(PASSWORD)))[0][0]
        conn.execute("INSERT INTO user_profiles (user_id) VALUES (%s)", (new_id,))
    user = sim.users[0]
    return {"user_id": user_id, "new_user_id": new_id, "first_day": sim.days[0], "last_day": sim.days[-1], "goal": user["goal"],
            "age": user["age"], "weight_kg": user["weight_kg"], "target_weight_kg": user["target_weight_kg"],
            "sessions": int(len(sim.sessions["user"])), **readings}


# ---------------------------------------------------------------- the three layers
LAYER_SQL_STAGING = """
SELECT s.id, s.record_type, s.status, s.raw_text, s.payload::text AS payload, s.created_at AT TIME ZONE 'Europe/Berlin' AS created_at
FROM staging_records s JOIN users u USING (user_id)
WHERE u.username = %(user)s AND s.record_type = 'MEAL' AND s.raw_text <> 'synthetic'
ORDER BY s.id DESC LIMIT 1"""

LAYER_SQL_MEALS = """
SELECT m.entry_id, f.food_name, m.quantity_g, m.calories_kcal, m.protein_g, m.carbohydrates_g, m.fat_g, m.consumed_at
FROM integration_meals m JOIN integration_food_items f USING (food_id)
WHERE m.staging_id = %(staging)s ORDER BY m.entry_id"""

LAYER_SQL_DAY = """
SELECT day, calories_in, calories_out, net_calories, exercise_min
FROM presentation_daily_balance b JOIN users u USING (user_id)
WHERE u.username = %(user)s AND b.day = (SELECT (min(m.consumed_at) AT TIME ZONE 'Europe/Berlin')::date
                                         FROM integration_meals m WHERE m.staging_id = %(staging)s)"""

NO_MEAL_MESSAGE = ("The demo user has not logged a meal yet. Log one in the terminal app first "
                   "(for example: I ate 100g of rice and 150g of beef), then run this command again.")


def layers_lines(conn, username=DEMO_USER):
    """The three layers of the latest meal the user logged by hand, as lines of text (the staging row, the rows the procedure made,
    the same day in the presentation view)."""
    staging = conn.execute(LAYER_SQL_STAGING, {"user": username}).fetchone()
    if staging is None:
        return [NO_MEAL_MESSAGE]
    meals = conn.execute(LAYER_SQL_MEALS, {"staging": staging["id"]}).fetchall()
    day = conn.execute(LAYER_SQL_DAY, {"user": username, "staging": staging["id"]}).fetchone()
    lines = ["LAYER 1 - staging_records (what the AI step approved, one row per saved meal)",
             f"  id {staging['id']} | {staging['record_type']} | status {staging['status']} | saved {staging['created_at']:%Y-%m-%d %H:%M} (Berlin time)",
             f"  raw_text: {staging['raw_text']}",
             f"  payload:  {staging['payload']}",
             "",
             "LAYER 2 - integration_meals (rows made by the trigger and the stored procedure from that staging row)"]
    for m in meals:
        lines.append(f"  {m['food_name'][:34]:34} {m['quantity_g']:>7} g | {m['calories_kcal']:>8} kcal | P {m['protein_g']} g"
                     f" | C {m['carbohydrates_g']} g | F {m['fat_g']} g")
    lines.append(f"  total of the meal: {sum(m['calories_kcal'] for m in meals)} kcal")
    lines += ["", "LAYER 3 - presentation_daily_balance (a read-only view, what the dashboard and the web page read)"]
    if day is None:
        lines.append("  (no row for this day)")
    else:
        lines.append(f"  {day['day']} | calories in {day['calories_in']} | calories out {day['calories_out']} | "
                     f"net {day['net_calories']} | exercise {day['exercise_min']} min")
    return lines


def offline_entry(conn, say=print):
    """The backup of the meal step when the AI is down: the SAME code as the terminal (main.record_entry: preview, confirmation, trigger,
    stored procedure, results), with the JSON of DEMO_MEAL_JSON instead of the answer of Gemini and the two questions answered for you."""
    import main
    row = conn.execute("SELECT user_id FROM users WHERE username = %s", (DEMO_USER,)).fetchone()
    if row is None:
        raise DemoError("The demo user does not exist. Run python -m synthetic.demo first.")
    answers = {"Save this?": "y", "Type the number": "1"}
    original = (main.say, main.ask)
    main.say = say
    main.ask = lambda prompt: next(a for start, a in answers.items() if prompt.startswith(start))
    try:
        say(f"(offline entry, no AI) {DEMO_MEAL_TEXT}")
        main.record_entry(conn, row["user_id"], DEMO_USER, db.load_foods(conn), db.load_exercises(conn), DEMO_MEAL_TEXT,
                          llm=lambda text: json.dumps(DEMO_MEAL_JSON))
    finally:
        main.say, main.ask = original


def main(argv=None):
    parser = argparse.ArgumentParser(description="Create the demo users (a full one and an empty one) or show the three layers.")
    parser.add_argument("--reset", action="store_true", help="delete the demo users first")
    parser.add_argument("--layers", action="store_true", help="print the three layers of the latest meal of the demo user")
    parser.add_argument("--offline-entry", action="store_true", help="save the demo meal and exercise without the AI (backup of the meal step)")
    parser.add_argument("--no-heart-rate", action="store_true", help="skip the heart-rate readings")
    args = parser.parse_args(argv)

    if args.offline_entry:
        with db.connect() as conn:
            try:
                offline_entry(conn)
            except DemoError as error:
                print(error)
                return 1
        return 0
    if args.layers:
        with db.connect() as conn:
            for line in layers_lines(conn):
                print(line)
        return 0
    with psycopg.connect(config.DATABASE_URL) as conn:
        if args.reset:
            deleted = reset(conn)
            conn.commit()
            if deleted:
                print(f"Deleted {deleted} demo user(s) and their data.")
        try:
            result = create(conn, heart_rate=not args.no_heart_rate)
        except DemoError as error:
            print(error)
            return 1
    print(f"Demo users ready (history {result['first_day']} to {result['last_day']}).")
    print(f"  {DEMO_USER} / {PASSWORD}: goal {result['goal']}, age {result['age']}, weight {result['weight_kg']} kg, "
          f"target {result['target_weight_kg']} kg, {result['sessions']} exercise sessions")
    print(f"  {NEW_USER} / {PASSWORD}: empty account (no profile, no data)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
