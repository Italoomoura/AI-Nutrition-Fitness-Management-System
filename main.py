"""Terminal application.

Flow: register -> log in -> profile -> goal -> describe a meal (AI) -> confirm -> dashboard image -> log out.
Run with:  python main.py
"""
import getpass

from analytics import dashboard
from assistant import assistant
from database import db

ACTIVITY = ["sedentary", "light", "moderate", "active", "very_active"]
GOALS = {"1": "lose_weight", "2": "gain_muscle", "3": "maintain"}

HELP = """Commands:
  /profile    view or update age, height, weight and activity level
  /goal       choose lose weight, gain muscle or maintain weight
  /history    list your latest meal entries
  /dashboard  rewrite the dashboard image now
  /logout     end the session
  /help       show this list
Anything else is a meal description, for example: I ate 100g of rice and 150g of beef"""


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


def update_profile(conn, user_id):
    profile = db.get_profile(conn, user_id)
    say("Press Enter to keep the value in brackets.")
    age = _number("Age", 10, 120, profile["age"], int)
    height = _number("Height (cm)", 80, 250, profile["height_cm"])
    weight = _number("Weight (kg)", 20, 400, profile["weight_kg"])
    say("Activity level: " + ", ".join(f"{i}={a}" for i, a in enumerate(ACTIVITY, 1)))
    level = _number("Activity level number", 1, 5, None, int)
    db.update_profile(conn, user_id, age=age, height_cm=height, weight_kg=weight,
                      activity_level=ACTIVITY[level - 1] if level else profile["activity_level"])
    say("Profile saved.")


def set_goal(conn, user_id):
    say("Goal: 1 = lose weight, 2 = gain muscle, 3 = maintain weight")
    choice = ask("Choose 1, 2 or 3: ").strip()
    if choice in GOALS:
        db.update_profile(conn, user_id, goal=GOALS[choice])
        say("Goal saved.")
    else:
        say("Invalid or empty selection. Choose 1, 2 or 3. Your goal has not changed.")


def show_history(conn, user_id):
    rows = db.get_history(conn, user_id)
    if not rows:
        say("No meal entries yet.")
    for r in rows:
        say(f"{r['consumed_at']:%Y-%m-%d %H:%M}  {r['food_name'][:40]:40} {r['quantity_g']:>7} g  {r['calories_kcal']:>8} kcal")


def refresh_dashboard(conn, user_id, username):
    try:
        path = dashboard.write_dashboard(db.get_entries_for_dashboard(conn, user_id), username)
        say(f"Dashboard updated: {path}")
    except Exception as error:  # the meal is already saved; only warn
        say(f"Warning: the dashboard could not be written ({error.__class__.__name__}). Your data is safe.")


def record_meal(conn, user_id, username, foods, text, llm=assistant.call_gemini):
    try:
        items = assistant.extract_foods(text, llm)
    except assistant.AssistantError as error:
        say(str(error))
        return
    if not items:
        say("I did not find any food in that message. Describe what you ate, for example: I ate 100g of rice.")
        return

    resolved = assistant.resolve_items(items, foods, ask, say)
    if not resolved:
        say("Nothing to save.")
        return

    say("I understood:")
    for item in resolved:
        say(f"  {item['food_name'][:50]:50} {item['quantity_g']:g} g")
    if ask("Save this? [y/n]: ").strip().lower() not in ("y", "yes"):
        say("Cancelled. Nothing was saved.")
        return

    status, error_message, entries = db.save_meal(conn, user_id, text, resolved)
    if status != "PROCESSED":
        say(f"The meal could not be saved ({error_message or status}). Please try again.")
        return
    say("Saved. Calculated by the database:")
    for e in entries:
        say(f"  {e['food_name'][:50]:50} {e['calories_kcal']} kcal | P {e['protein_g']} g | C {e['carbohydrates_g']} g | F {e['fat_g']} g")
    say(f"Total: {sum(e['calories_kcal'] for e in entries)} kcal")
    refresh_dashboard(conn, user_id, username)


def session(conn, user_id, username):
    foods = db.load_foods(conn)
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
        elif command == "/goal":
            set_goal(conn, user_id)
        elif command == "/history":
            show_history(conn, user_id)
        elif command == "/dashboard":
            refresh_dashboard(conn, user_id, username)
        elif text.startswith("/"):
            say("Unknown command. Type /help.")
        else:
            record_meal(conn, user_id, username, foods, text)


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
