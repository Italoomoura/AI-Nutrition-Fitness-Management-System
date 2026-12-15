"""The end-to-end test of the demo (T44): the steps of docs/demo_script.md, with a fake AI, on a database with only the demo users.

THE DEMO USER (seed 11, 180 days): lose weight, 51 years, 87.9 kg now, target 85.2 kg. Worked out by hand:
  the meal 150 g chicken breast (120 kcal per 100 g) + 100 g broccoli (34 kcal per 100 g) = 180 + 34 = 214 kcal
  the exercise jogging, general (MET 7.5), 30 min, weight 87.9 kg = 7.5 x 87.9 x 30 / 60 = 329.625 -> 329.63 kcal (ROUND of the procedure)
  the day of the meal in presentation_daily_balance: in 214.00, out 329.63, net 214 - 329.63 = -115.63, exercise 30 min.
"""
import os
import re
import uuid
from datetime import timedelta

import pytest
import streamlit as st

import config
from analytics import stats
from database import db
from synthetic import demo, generate
from tests import demo_rehearsal as rehearsal

APP_FILE = rehearsal.Path(__file__).resolve().parent.parent / "app.py"


@pytest.fixture
def demo_db(pg, monkeypatch, tmp_path):
    """The demo users are made fresh and deleted afterwards. The app and the terminal talk to the test database."""
    monkeypatch.setattr(config, "DATABASE_URL", os.environ["TEST_DATABASE_URL"])
    monkeypatch.setattr(config, "OUTPUT_DIR", tmp_path)
    pg.rollback()
    demo.reset(pg)
    pg.commit()
    st.cache_data.clear()
    result = demo.create(pg, end_date=stats.today_berlin() - timedelta(days=1))
    pg.commit()
    yield result
    pg.rollback()
    demo.reset(pg)
    pg.commit()
    st.cache_data.clear()


def count(pg, table, uid):
    return pg.execute(f"SELECT count(*) AS n FROM {table} WHERE user_id = %s", (uid,)).fetchone()["n"]


# ---------------------------------------------------------------- the two users
def test_the_demo_user_has_a_known_password_a_goal_a_target_and_180_days(pg, demo_db):
    uid = demo_db["user_id"]
    assert db.login_user(pg, demo.DEMO_USER, demo.PASSWORD) == uid
    assert pg.execute("SELECT is_synthetic FROM users WHERE user_id = %s", (uid,)).fetchone()["is_synthetic"] is False
    profile = db.get_profile(pg, uid)
    assert (profile["goal"], profile["age"], float(profile["weight_kg"]), float(profile["target_weight_kg"])) == ("lose_weight", 51, 87.9, 85.2)
    weights = pg.execute("SELECT min(logged_on) AS first, max(logged_on) AS last, count(*) AS n FROM integration_weight_log WHERE user_id = %s",
                         (uid,)).fetchone()
    assert weights["n"] == 180 and weights["last"] == stats.today_berlin() - timedelta(days=1)
    assert weights["last"] - weights["first"] == timedelta(days=179)
    assert count(pg, "staging_records", uid) >= 180 and count(pg, "integration_meals", uid) > 180 * 3
    assert count(pg, "integration_exercises", uid) == demo_db["sessions"] == 90
    assert count(pg, "integration_heart_rate_readings", uid) > 180 * 24


def test_the_empty_user_can_log_in_and_has_nothing(pg, demo_db):
    uid = demo_db["new_user_id"]
    assert db.login_user(pg, demo.NEW_USER, demo.PASSWORD) == uid
    profile = db.get_profile(pg, uid)
    assert all(profile[k] is None for k in ("age", "height_cm", "weight_kg", "goal", "target_weight_kg", "sex"))
    for table in ("staging_records", "integration_meals", "integration_exercises", "integration_weight_log", "integration_heart_rate_readings"):
        assert count(pg, table, uid) == 0, table


def test_creating_twice_fails_and_changes_nothing_then_reset_recreates(pg, demo_db):
    before = count(pg, "integration_meals", demo_db["user_id"])
    with pytest.raises(demo.DemoError, match="already exist"):
        demo.create(pg)
    pg.rollback()
    assert count(pg, "integration_meals", demo_db["user_id"]) == before and demo.existing(pg) == ["demo", "demo_new"]
    assert demo.reset(pg) == 2
    again = demo.create(pg, end_date=stats.today_berlin() - timedelta(days=1))
    assert again["user_id"] != demo_db["user_id"] and demo.existing(pg) == ["demo", "demo_new"]
    pg.commit()


def test_the_generator_reset_does_not_delete_the_demo_users(pg, demo_db):
    """generate --reset deletes the synthetic users only: the demo user must survive it (and it is left out of the training data)."""
    other = db.register_user(pg, f"syn_{uuid.uuid4().hex[:8]}", "password123")
    pg.execute("UPDATE users SET is_synthetic = TRUE WHERE user_id = %s", (other,))
    pg.commit()
    assert generate.reset(pg) >= 1
    pg.commit()
    assert demo.existing(pg) == ["demo", "demo_new"]


def test_the_demo_seed_is_a_lose_weight_user_with_a_target_in_reach(pg, demo_db):
    """If the model of the simulation changes, the seed no longer gives this user and the script would be wrong: this test says so."""
    weights = [float(r["weight_kg"]) for r in pg.execute(
        "SELECT weight_kg FROM integration_weight_log WHERE user_id = %s ORDER BY logged_on", (demo_db["user_id"],)).fetchall()]
    assert weights[0] > weights[-1] > 85.2 and weights[-1] - 85.2 < 5


# ---------------------------------------------------------------- the terminal part, step by step
@pytest.fixture
def terminal(pg, demo_db):
    uid = demo_db["user_id"]
    with rehearsal.fake_ai():
        steps = rehearsal.terminal_part(pg, uid, demo.DEMO_USER)
    pg.commit()
    return {s.command: s for s in steps}, uid


def test_ask_gives_the_formula_estimate_with_the_assumptions_and_the_label(terminal):
    step = terminal[0][rehearsal.ASK_COMMAND]
    assert "Assumptions: weight 87.9 kg, target 85.2 kg, eating 1800 kcal a day (from your question), 30 extra minutes of exercise a day" in step.text
    assert "Estimate (formula): About 2 weeks to reach your target weight if you keep this intake. (general estimate, not medical advice)" in step.text
    assert "Estimate (model):" in step.text                                 # the model line is there (an estimate or "not available")


def test_recommend_prints_suggestions_from_our_lists_with_the_label(terminal, pg):
    text = terminal[0][rehearsal.RECOMMEND_COMMAND].text
    assert text.startswith("Suggestions for the last 14 days") and "Foods to consider:" in text and "Exercises to consider:" in text
    assert text.rstrip().endswith("(general suggestions, not medical advice)")
    names = {r["food_name"] for r in pg.execute("SELECT food_name FROM integration_food_items").fetchall()}
    assert any(line.strip()[2:].split(":")[0] in names for line in text.splitlines() if line.startswith("  - "))


def test_the_meal_with_exercise_is_saved_with_the_numbers_calculated_by_the_database(terminal, pg):
    step = terminal[0][rehearsal.MEAL_SENTENCE]
    assert '"jogging" matches several exercises:' in step.text                # the fallback of the script: answer 1
    assert "Jogging, general, self-selected pace               30 min | MET 7.50 | weight used 87.9 kg" in step.text
    assert "Total: 214.00 kcal" in step.text and "Calories burned (estimate): 329.63 kcal" in step.text
    assert "Dashboard updated (Last 7 days)" in step.text


def test_the_three_layers_show_one_real_example(terminal, pg):
    lines = demo.layers_lines(pg, demo.DEMO_USER)
    text = "\n".join(lines)
    staging = pg.execute("SELECT id, payload FROM staging_records WHERE user_id = %s AND raw_text = %s AND record_type = 'MEAL'",
                         (terminal[1], rehearsal.MEAL_SENTENCE)).fetchall()
    assert len(staging) == 1
    assert f"id {staging[0]['id']} | MEAL | status PROCESSED" in text and f"raw_text: {rehearsal.MEAL_SENTENCE}" in text
    assert '"food_id": 41' in text and '"food_id": 22' in text
    assert "150.00 g |   180.00 kcal" in text and "100.00 g |    34.00 kcal" in text and "total of the meal: 214.00 kcal" in text
    assert f"{stats.today_berlin()} | calories in 214.00 | calories out 329.63 | net -115.63 | exercise 30.00 min" in text
    assert text.index("LAYER 1") < text.index("LAYER 2") < text.index("LAYER 3")
    assert text.index("Chicken, broiler") < text.index("Broccoli, raw")                 # the rows of the meal in the order of the sentence


def test_the_layers_command_says_what_to_do_before_a_meal_was_logged(pg, demo_db):
    assert demo.layers_lines(pg, demo.DEMO_USER) == [demo.NO_MEAL_MESSAGE]         # the 180 days of history are 'synthetic' rows, not a live meal


def test_heartrate_lists_the_new_session_without_readings_and_does_not_fail(terminal):
    text = terminal[0][rehearsal.HEARTRATE_COMMAND].text
    assert text.startswith("Heart rate, last 7 days") and "Exercise sessions:" in text and "Time in heart-rate zones" in text
    assert "Jogging, general, self-selected pace (30 min): no heart-rate readings" in text
    assert text.rstrip().endswith("(general estimate, not medical advice)")


# ---------------------------------------------------------------- the Streamlit part
def test_the_streamlit_pages_of_the_demo_user_after_the_terminal_part(terminal, demo_db):
    """The new jogging session has no readings: the Heart Rate page must still work (it failed on this before T44)."""
    views = rehearsal.streamlit_part(demo.DEMO_USER, demo_db["user_id"], APP_FILE)
    assert all(not v.problems for v in views.values())
    assert all(v.seconds < 5 for v in views.values())
    overview, goal, heart, coach = (views[p] for p in ("🏠 Overview", "📈 Goal", "❤️ Heart Rate", "🧑‍🏫 Coach"))
    assert overview.metrics                                                                  # numbers on the page
    assert goal.plotly_charts == 1
    assert len(heart.metrics) == 3 and heart.metrics[2] == "132"
    assert any("similar users" in c for c in [m.value for m in coach.at.markdown])


def test_the_what_if_form_of_the_demo_page_needs_no_ai(terminal, demo_db, monkeypatch):
    from assistant import whatif
    monkeypatch.setattr(whatif, "call_gemini_params", lambda text: pytest.fail("the form must not call the AI"))
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(str(APP_FILE), default_timeout=120)
    at.session_state["user_id"], at.session_state["username"] = demo_db["user_id"], demo.DEMO_USER
    at.run()
    at.sidebar.radio[0].set_value("📈 Goal").run()
    at.number_input[1].set_value(1800)
    at.number_input[2].set_value(30)
    next(b for b in at.button if b.label == "Calculate").click().run()
    assert not at.exception and not at.error
    assert any("About 2 weeks" in m.value for m in at.markdown)


def test_the_empty_user_sees_friendly_messages_and_no_error_on_every_page(demo_db):
    views = rehearsal.streamlit_part(demo.NEW_USER, demo_db["new_user_id"], APP_FILE)
    assert all(not v.problems for v in views.values())
    assert any("No weight history yet" in i for i in views["📈 Goal"].info)
    assert any("no heart-rate data" in i for i in views["❤️ Heart Rate"].info)
    assert any("To find similar users" in i for i in views["🧑‍🏫 Coach"].info)


# ---------------------------------------------------------------- the script file
SCRIPT = rehearsal.SCRIPT_FILE


def script_text():
    return SCRIPT.read_text(encoding="utf-8")


def test_the_script_has_every_command_the_rehearsal_runs():
    text = script_text()
    for command in (*rehearsal.TERMINAL_COMMANDS, rehearsal.LAYERS_COMMAND,
                    "python -m synthetic.demo --reset", "python -m database.db", "python main.py", "python -m streamlit run app.py"):
        assert command in text, command
    for page in ("Overview", "Goal", "Heart Rate", "Coach"):
        assert page in text
    assert demo.DEMO_USER in text and demo.NEW_USER in text and demo.PASSWORD in text


def test_the_script_names_a_backup_for_every_step():
    text = script_text()
    steps = re.findall(r"^### Step (\d+)\b", text, flags=re.M)
    backups = re.findall(r"^\*\*Backup:\*\*", text, flags=re.M)
    assert len(steps) >= 10 and len(backups) == len(steps), (len(steps), len(backups))


def test_the_time_table_of_the_script_adds_up_to_less_than_ten_minutes():
    rows = re.findall(r"^\|\s*(\d+)\s*\|[^|]*\|\s*(\d+):(\d{2})\s*\|\s*$", script_text(), flags=re.M)
    assert len(rows) >= 10
    assert sum(int(m) * 60 + int(s) for _, m, s in rows) <= 9 * 60 + 30            # 30 seconds of margin


def test_the_script_has_no_placeholders_and_no_secrets():
    text = script_text()
    for bad in ("TODO", "TBD", "XXX", "HF_TOKEN=", "GEMINI_API_KEY=", "AIza"):
        assert bad not in text, bad


def test_the_offline_backup_of_the_meal_step_saves_the_same_rows_as_the_ai_step(pg, demo_db):
    lines = []
    demo.offline_entry(pg, lines.append)
    pg.commit()
    text = "\n".join(lines)
    assert text.startswith("(offline entry, no AI)") and "Total: 214.00 kcal" in text and "Calories burned (estimate): 329.63 kcal" in text
    layers = "\n".join(demo.layers_lines(pg, demo.DEMO_USER))
    assert "total of the meal: 214.00 kcal" in layers and "calories out 329.63 | net -115.63" in layers


def test_the_offline_backup_without_the_demo_user_says_so(pg, demo_db):
    demo.reset(pg)
    with pytest.raises(demo.DemoError, match="does not exist"):
        demo.offline_entry(pg, lambda text="": None)
    pg.rollback()


def test_the_overview_of_today_shows_the_meal_of_the_demo(terminal, demo_db):
    """Step 8 of the script says: choose Today and you see 214 kcal in and 329.6 kcal burned."""
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(str(APP_FILE), default_timeout=120)
    at.session_state["user_id"], at.session_state["username"] = demo_db["user_id"], demo.DEMO_USER
    at.run()
    at.selectbox[0].set_value("Today").run()
    metrics = {m.label: m.value for m in at.metric}
    assert not at.exception and not at.error
    assert metrics["Total calories (kcal)"] == "214.0" and metrics["Calories burned (estimated)"] == "329.6 kcal"
    assert metrics["Total exercise minutes"] == "30 min" and metrics["Total entries"] == "2"


def test_the_layers_show_the_latest_meal_when_two_were_logged(pg, demo_db):
    demo.offline_entry(pg, lambda text="": None)
    demo.offline_entry(pg, lambda text="": None)
    pg.commit()
    ids = [r["id"] for r in pg.execute("SELECT id FROM staging_records WHERE user_id = %s AND raw_text = %s AND record_type = 'MEAL' ORDER BY id",
                                       (demo_db["user_id"], demo.DEMO_MEAL_TEXT)).fetchall()]
    text = "\n".join(demo.layers_lines(pg, demo.DEMO_USER))
    assert len(ids) == 2 and f"id {ids[1]} |" in text and f"id {ids[0]} |" not in text
    assert text.count(" kcal | P ") == 2                                         # only the two rows of that meal
    assert "calories in 428.00 | calories out 659.26" in text                   # the day has both meals (2 x 214, 2 x 329.63)


def test_a_failure_while_creating_the_demo_leaves_nothing_behind(pg, demo_db, monkeypatch):
    demo.reset(pg)
    pg.commit()
    users_before = pg.execute("SELECT count(*) AS n FROM users").fetchone()["n"]
    meals_before = pg.execute("SELECT count(*) AS n FROM integration_meals").fetchone()["n"]

    def broken(password):
        raise RuntimeError("disk full")
    monkeypatch.setattr(demo.db, "hash_password", broken)
    import psycopg
    from psycopg.rows import dict_row
    with psycopg.connect(os.environ["TEST_DATABASE_URL"], autocommit=True, row_factory=dict_row) as auto:   # nobody rolls back for create()
        with pytest.raises(RuntimeError, match="disk full"):
            demo.create(auto, end_date=stats.today_berlin() - timedelta(days=1))
    pg.rollback()
    assert demo.existing(pg) == []
    assert pg.execute("SELECT count(*) AS n FROM users").fetchone()["n"] == users_before
    assert pg.execute("SELECT count(*) AS n FROM integration_meals").fetchone()["n"] == meals_before      # the 180 days were rolled back too
