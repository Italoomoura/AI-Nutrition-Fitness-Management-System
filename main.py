"""Terminal application.

Flow: register -> log in -> profile -> goal -> describe a meal and/or an exercise (AI) -> confirm -> dashboard image -> log out.
Run with:  python main.py
"""
import getpass

from analytics import compare, dashboard, heart_rate, stats
from assistant import assistant, recommend, whatif
from database import db
from nutrition import targets

ACTIVITY = ["sedentary", "light", "moderate", "active", "very_active"]
GOALS = {"1": "lose_weight", "2": "gain_muscle", "3": "maintain"}
SEXES = {"male": "male", "m": "male", "female": "female", "f": "female"}

HELP = """Commands:
  /profile    view or update age, height, weight, target weight, sex and activity level (weight is needed for exercises)
  /weight 82.5  save today's weight (kg) in your weight history
  /goal       choose lose weight, gain muscle or maintain weight
  /history    list your latest meals and exercises
  /heartrate  heart-rate summary of the last 7 days (average, resting, highest, zones) and a chart
  /ask ...    a what-if question: /ask If I eat 1800 kcal a day, when will I reach my target?
  /compare    how you compare with similar users (same goal and age group) in calories, exercise and weight, last 8 weeks
  /recommend  short suggestions of foods and exercises for you, chosen from our lists (general suggestions, not medical advice)
  /dashboard  rewrite the dashboard image with the key facts: /dashboard 7 (default), /dashboard 30 or /dashboard all
  /logout     end the session
  /help       show this list
Anything else is a description of what you ate and/or did, for example:
  I ate 100g of rice and ran for 30 minutes"""


def say(text=""):
    print(text)


def ask(prompt):
    return input(prompt)


def _number(prompt, low, high, current=None, cast=float):
    """Ask for a number in [low, high]; Enter keeps the current value."""
    while True:
        shown = f" [{current}]" if current is not None else ""
        answer = ask(f"{prompt}{shown}: ").strip().replace(",", ".")
        if not answer:
            return current
        try:
            value = cast(answer)
        except ValueError:
            say("Please type a number.")
            continue
        if low <= value <= high:
            return value
        say(f"Please type a value between {low} and {high}.")


def _ask_sex(current):
    """male / female, or Enter to keep the current value (or skip when there is none)."""
    shown = f" [{current}]" if current else ""
    while True:
        answer = ask(f"Sex (male or female, Enter to skip){shown}: ").strip().lower()
        if not answer:
            return current
        if answer in SEXES:
            return SEXES[answer]
        say("Please type male or female, or press Enter to skip.")


def update_profile(conn, user_id):
    profile = db.get_profile(conn, user_id)
    say("Press Enter to keep the value in brackets.")
    age = _number("Age", 10, 120, profile["age"], int)
    height = _number("Height (cm)", 80, 250, profile["height_cm"])
    weight = _number("Weight (kg)", 20, 400, profile["weight_kg"])
    say("Activity level: " + ", ".join(f"{i}={a}" for i, a in enumerate(ACTIVITY, 1)))
    level = _number("Activity level number", 1, 5, None, int)
    sex = _ask_sex(profile.get("sex"))
    current_target = profile.get("target_weight_kg")
    target = _number("Target weight (kg)", 30, 300, float(current_target) if current_target is not None else None)
    db.update_profile(conn, user_id, age=age, height_cm=height, weight_kg=weight, sex=sex, target_weight_kg=target,
                      activity_level=ACTIVITY[level - 1] if level else profile["activity_level"])
    say("Profile saved.")
    line = targets.format_target(db.get_profile(conn, user_id))
    if line:
        say(line)


def log_weight(conn, user_id, argument):
    """/weight 82.5 saves today's weight; typing it again on the same day replaces it."""
    try:
        kg = db.log_weight(conn, user_id, argument.replace(",", "."))
    except ValueError as error:
        say(f"{error} Example: /weight 82.5")
        return
    say(f"Weight saved: {format(kg.normalize(), 'f')} kg.")


def set_goal(conn, user_id):
    say("Goal: 1 = lose weight, 2 = gain muscle, 3 = maintain weight")
    choice = ask("Choose 1, 2 or 3: ").strip()
    if choice in GOALS:
        db.update_profile(conn, user_id, goal=GOALS[choice])
        say("Goal saved.")
    else:
        say("Invalid or empty selection. Choose 1, 2 or 3. Your goal has not changed.")


def show_history(conn, user_id):
    """Latest meals and exercises together, newest first, each line labelled MEAL or EXERCISE."""
    lines = []
    for r in db.get_history(conn, user_id):
        lines.append((r["consumed_at"],
                      f"{r['consumed_at']:%Y-%m-%d %H:%M}  MEAL      {r['food_name'][:40]:40} "
                      f"{r['quantity_g']:>7} g    {r['calories_kcal']:>8} kcal"))
    for r in db.get_exercises(conn, user_id):
        lines.append((r["performed_at"],
                      f"{r['performed_at']:%Y-%m-%d %H:%M}  EXERCISE  {r['exercise_name'][:40]:40} "
                      f"{r['duration_min']:>7} min  {r['calories_burned_kcal']:>8} kcal burned"))
    if not lines:
        say("No entries yet.")
    for _, line in sorted(lines, key=lambda pair: pair[0], reverse=True)[:20]:
        say(line)


def refresh_dashboard(conn, user_id, username, days=stats.DEFAULT_DAYS, show_facts=False):
    """Write the dashboard image for the last `days` days (None = all time); optionally print the key facts."""
    try:
        entries = db.get_entries_for_dashboard(conn, user_id)
        profile = db.get_profile(conn, user_id)
        path = dashboard.write_dashboard(entries, username, days=days, profile=profile)
        say(f"Dashboard updated ({stats.period_label(days)}): {path}")
        if show_facts:
            for line in dashboard.summary_lines(entries, days):
                say(line)
            if targets.calorie_target(profile) is None:
                say(stats.TARGET_HINT)
    except Exception as error:  # the data is already saved; only warn
        say(f"Warning: the dashboard could not be written ({error.__class__.__name__}). Your data is safe.")


def record_entry(conn, user_id, username, foods, exercises, text, llm=None):
    """One sentence -> foods and/or exercises -> one preview -> one [y/n] -> save each part -> show the results.

    A MEAL row and an EXERCISE row are saved separately: if one fails, the other stays saved
    and the user is told which part failed.
    """
    llm = llm or assistant.call_gemini               # looked up now, so a test or a rehearsal can replace the AI
    try:
        food_items, exercise_items = assistant.extract_items(text, llm)
    except assistant.AssistantError as error:
        say(str(error))
        return
    if not food_items and not exercise_items:
        say("I did not find any food or exercise in that message. "
            "Describe what you ate or did, for example: I ate 100g of rice and ran for 30 minutes.")
        return

    if exercise_items and db.get_profile(conn, user_id)["weight_kg"] is None:
        say("I need your weight to estimate the calories burned. Run /profile to set it, then describe your entry again. "
            "Nothing was saved.")
        return

    resolved_foods = assistant.resolve_items(food_items, foods, ask, say) if food_items else []
    resolved_exercises = assistant.resolve_exercises(exercise_items, exercises, ask, say) if exercise_items else []
    if not resolved_foods and not resolved_exercises:
        say("Nothing to save.")
        return

    say("I understood:")
    if resolved_foods:
        say("  Meal")
        for item in resolved_foods:
            say(f"    {item['food_name'][:50]:50} {item['quantity_g']:g} g")
    if resolved_exercises:
        say("  Exercise")
        for item in resolved_exercises:
            say(f"    {item['exercise_name'][:50]:50} {item['duration_min']:g} min")
    if ask("Save this? [y/n]: ").strip().lower() not in ("y", "yes"):
        say("Cancelled. Nothing was saved.")
        return

    saved_something = False
    if resolved_foods:
        status, error_message, entries = db.save_meal(conn, user_id, text, resolved_foods)
        if status != "PROCESSED":
            say(f"The meal could not be saved ({error_message or status}). Please try again.")
        else:
            saved_something = True
            say("Meal saved. Calculated by the database:")
            for e in entries:
                say(f"  {e['food_name'][:50]:50} {e['calories_kcal']} kcal | P {e['protein_g']} g | C {e['carbohydrates_g']} g | F {e['fat_g']} g")
            say(f"Total: {sum(e['calories_kcal'] for e in entries)} kcal")
    if resolved_exercises:
        status, error_message, entries = db.save_exercise(conn, user_id, text, resolved_exercises)
        if status != "PROCESSED":
            say(f"The exercise could not be saved ({error_message or status}). Please try again.")
        else:
            saved_something = True
            say("Exercise saved. Calculated by the database:")
            for e in entries:
                say(f"  {e['exercise_name'][:50]:50} {float(e['duration_min']):g} min | MET {e['met_value']} | weight used {e['weight_kg_used']} kg")
            say(f"Calories burned (estimate): {sum(e['calories_burned_kcal'] for e in entries)} kcal")
    if saved_something:
        refresh_dashboard(conn, user_id, username)


def session(conn, user_id, username):
    foods = db.load_foods(conn)
    exercises = db.load_exercises(conn)
    say(f"Welcome, {username}. Type /help for commands.")
    while True:
        text = ask(f"\n{username}> ").strip()
        if not text:
            continue
        command = text.lower()
        if command == "/logout":
            say("Logged out.")
            return
        elif command == "/help":
            say(HELP)
        elif command == "/profile":
            update_profile(conn, user_id)
        elif command == "/weight" or command.startswith("/weight "):
            log_weight(conn, user_id, text[len("/weight"):].strip())
        elif command == "/goal":
            set_goal(conn, user_id)
        elif command == "/ask" or command.startswith("/ask "):
            whatif.answer(conn, user_id, text[len("/ask"):], say)
        elif command == "/recommend":
            recommend.recommend(conn, user_id, say)
        elif command == "/compare":
            compare.run_command(conn, user_id, say)
        elif command == "/heartrate":
            heart_rate.run_command(conn, user_id, username, say)
        elif command == "/history":
            show_history(conn, user_id)
        elif command == "/dashboard" or command.startswith("/dashboard "):
            try:
                days = stats.parse_period(text[len("/dashboard"):])
            except ValueError as error:
                say(str(error))
            else:
                refresh_dashboard(conn, user_id, username, days, show_facts=True)
        elif text.startswith("/"):
            say("Unknown command. Type /help.")
        else:
            record_entry(conn, user_id, username, foods, exercises, text)


def register(conn):
    username = ask("Choose a username: ").strip()
    if not 3 <= len(username) <= 50:
        say("The username must have 3 to 50 characters.")
        return
    password = getpass.getpass("Choose a password (min. 8 characters): ")
    if len(password) < 8:
        say("Password must contain at least 8 characters.")
        return
    if db.register_user(conn, username, password):
        say("Account created. You can log in now.")
    else:
        say("This username already exists. Please choose another username.")


def login(conn):
    username = ask("Username: ").strip()
    user_id = db.login_user(conn, username, getpass.getpass("Password: "))
    if user_id is None:
        say("Invalid username or password. Please try again.")
        return
    session(conn, user_id, username)


def main():
    try:
        conn = db.connect()
    except Exception:
        say(
            "Could not connect to the database. "
            "Check DATABASE_URL in your .env file "
            "and ensure PostgreSQL is running."
        )
        return

    say("AI-Powered Nutrition and Fitness Management System")

    try:
        while True:
            choice = ask(
                "\n[1] Register  [2] Log in  [3] Quit: "
            ).strip()

            if choice == "1":
                register(conn)

            elif choice == "2":
                login(conn)

            elif choice == "3":
                say("Goodbye!")
                break

            elif choice.startswith("/"):
                say("Please log in to access protected commands.")

            else:
                say("Invalid selection. Please enter 1, 2 or 3.")

    finally:
        conn.close()


if __name__ == "__main__":
    main()