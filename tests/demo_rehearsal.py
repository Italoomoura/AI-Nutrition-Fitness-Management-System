"""The rehearsal of docs/demo_script.md (T44): the same steps, the same words, a FAKE AI and a scripted terminal.

    python -m tests.demo_rehearsal        runs the whole script on the database of DATABASE_URL and prints what the audience sees

The fake AI only turns the sentences of the script into the JSON that Gemini gives for them. Everything else is real: the database, the trigger and
the stored procedure, the calculations, the analytics, the terminal session of main.py and the pages of the Streamlit app (run with AppTest).
tests/test_demo_end_to_end.py runs the same steps and checks the numbers; it also checks that every command of the script is in docs/demo_script.md.
"""
import json
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

import config
import main
from assistant import assistant, recommend, whatif
from database import db
from synthetic import demo

SCRIPT_FILE = Path(__file__).resolve().parent.parent / "docs" / "demo_script.md"

# The exact words of the demo. docs/demo_script.md has them too (a test compares the two).
ASK_COMMAND = "/ask If I eat 1800 kcal a day and do 30 extra minutes of exercise a day, when will I reach my target weight?"
RECOMMEND_COMMAND = "/recommend"
MEAL_SENTENCE = demo.DEMO_MEAL_TEXT
HEARTRATE_COMMAND = "/heartrate"
TERMINAL_COMMANDS = [ASK_COMMAND, RECOMMEND_COMMAND, MEAL_SENTENCE, HEARTRATE_COMMAND]
LAYERS_COMMAND = "python -m synthetic.demo --layers"

# What Gemini answers for those sentences (the fake AI).
ASK_JSON = {"intent": "goal_eta", "daily_kcal": 1800, "extra_exercise_min_per_day": 30}
MEAL_JSON = demo.DEMO_MEAL_JSON


def fake_recommend_ai(payload):
    """Picks the first two candidate foods and the first candidate exercise of the payload (a real answer has the same shape)."""
    data = json.loads(payload)
    foods, exercises = data["candidate_foods"][:2], data["candidate_exercises"][:1]
    name = lambda item: item if isinstance(item, str) else item.get("food_name") or item.get("exercise_name") or item.get("name")
    return json.dumps({"foods": [{"food_name": name(f), "reason": "helps with the part of the diet that is low"} for f in foods],
                       "exercises": [{"exercise_name": name(e), "minutes_per_week": 90, "reason": "easy to repeat every week"}
                                     for e in exercises]})


@contextmanager
def fake_ai():
    """Gemini is replaced in the three places where the app calls it."""
    with mock.patch.object(assistant, "call_gemini", lambda text: json.dumps(MEAL_JSON)), \
         mock.patch.object(whatif, "call_gemini_params", lambda text: json.dumps(ASK_JSON)), \
         mock.patch.object(recommend, "call_gemini_recommend", fake_recommend_ai):
        yield


class Step:
    def __init__(self, command, lines, seconds):
        self.command, self.lines, self.seconds = command, lines, seconds

    @property
    def text(self):
        return "\n".join(self.lines)


def terminal_part(conn, user_id, username, commands=None, answers=None):
    """One terminal session with the commands of the script. Returns a list of Step. `answers` maps the start of a prompt to the answer."""
    commands = list(TERMINAL_COMMANDS if commands is None else commands)
    answers = {"Save this?": "y", "Type the number": "1", **(answers or {})}
    steps, current = [], {"lines": [], "started": None, "command": None}

    def say(text=""):
        current["lines"].append(str(text))

    def finish():
        if current["command"] is not None:
            steps.append(Step(current["command"], current["lines"], time.perf_counter() - current["started"]))

    def ask(prompt):
        if prompt.endswith("> "):                                       # the prompt of the session: the next command
            finish()
            command = commands.pop(0) if commands else "/logout"
            current.update(lines=[], started=time.perf_counter(), command=command)
            return command
        for start, answer in answers.items():
            if prompt.startswith(start):
                return answer
        raise AssertionError(f"the script has no answer for the question: {prompt!r}")

    with mock.patch.object(main, "say", say), mock.patch.object(main, "ask", ask):
        main.session(conn, user_id, username)
    return steps


def user_id(conn, username):
    row = conn.execute("SELECT user_id FROM users WHERE username = %s", (username,)).fetchone()
    return row["user_id"]


class PageView:
    """What one page showed when it was opened (the AppTest elements are read at that moment: the next page replaces them)."""
    def __init__(self, seconds, metrics, info, problems, captions, plotly_charts, buttons, at):
        self.seconds, self.metrics, self.info, self.problems = seconds, metrics, info, problems
        self.captions, self.plotly_charts, self.buttons, self.at = captions, plotly_charts, buttons, at


def streamlit_part(username, uid, app_file, pages=("🏠 Overview", "📈 Goal", "❤️ Heart Rate", "🧑‍🏫 Coach")):
    """Opens the pages of the web app for one user (AppTest, no browser). Returns {page: PageView}."""
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(str(app_file), default_timeout=120)
    at.session_state["user_id"], at.session_state["username"] = uid, username
    at.run()
    shown = {}
    for page in pages:
        started = time.perf_counter()
        at.sidebar.radio[0].set_value(page).run()
        seconds = time.perf_counter() - started
        shown[page] = PageView(seconds, [m.value for m in at.metric], [i.value for i in at.info], [e.value for e in list(at.exception) + list(at.error)],
                               [c.value for c in at.caption], len(at.get("plotly_chart")), [b.label for b in at.button], at)
    return shown


BACKUP_NOTE = ("Backup of a step of docs/demo_script.md, recorded by `python -m tests.demo_rehearsal --save-backup docs/demo_backup` on {date}.\n"
               "The numbers are the real calculations of the system; the AI answer was a stand-in. Show it only if the AI is down.\n\n")


def save_backup(folder, steps, layers):
    """Write what the audience would have seen (one text file per step) to `folder`."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    names = {ASK_COMMAND: "ask", RECOMMEND_COMMAND: "recommend", MEAL_SENTENCE: "meal", HEARTRATE_COMMAND: "heartrate"}
    from datetime import date
    note = BACKUP_NOTE.format(date=date.today().isoformat())
    for step in steps:
        (folder / f"{names[step.command]}.txt").write_text(note + f"> {step.command}\n{step.text}\n", encoding="utf-8")
    (folder / "layers.txt").write_text(note + f"$ {LAYERS_COMMAND}\n" + "\n".join(layers) + "\n", encoding="utf-8")


def main_rehearsal(argv=None):
    import streamlit as st
    argv = sys.argv[1:] if argv is None else argv
    backup_folder = argv[argv.index("--save-backup") + 1] if "--save-backup" in argv else None
    app_file = Path(__file__).resolve().parent.parent / "app.py"
    total = time.perf_counter()
    with db.connect() as conn:
        for name in demo.DEMO_USERS:
            assert db.login_user(conn, name, demo.PASSWORD) is not None, f"{name} cannot log in"
        uid = user_id(conn, demo.DEMO_USER)
        print("=== TERMINAL PART (user demo) ===")
        with fake_ai():
            steps = terminal_part(conn, uid, demo.DEMO_USER)
        for step in steps:
            print(f"\n> {step.command}\n{step.text}\n[{step.seconds:.1f} s]")
        layers = demo.layers_lines(conn, demo.DEMO_USER)
        print("\n=== THREE LAYERS ===")
        print(f"$ {LAYERS_COMMAND}")
        print("\n".join(layers))
        if backup_folder:
            save_backup(backup_folder, steps, layers)
        new_id = user_id(conn, demo.NEW_USER)
    print("\n=== STREAMLIT PART ===")
    st.cache_data.clear()
    for username, who in ((demo.DEMO_USER, uid), (demo.NEW_USER, new_id)):
        for page, view in streamlit_part(username, who, app_file).items():
            print(f"{username:9} {page:16} {view.seconds:4.1f} s  charts {view.plotly_charts}  metrics {view.metrics[:3]}  "
                  f"info {[i[:60] for i in view.info][:2]}  problems {view.problems}")
    print(f"\nTotal time of the rehearsal (the AI is fake, so no network): {time.perf_counter() - total:.1f} s")


if __name__ == "__main__":
    sys.exit(main_rehearsal() or 0)
