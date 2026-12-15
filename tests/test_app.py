"""Tests of the Streamlit app (app.py), T42.

The first group needs nothing (import, page functions, error texts, the login page). The second group needs TEST_DATABASE_URL: it runs the real
app with streamlit.testing.v1.AppTest against the test database and compares the Overview page with the terminal command /dashboard.

THE FIXED DATASET of the comparison (T is today in Europe/Berlin; every time is Berlin time):
  meals     T   09:00  250 kcal
            T-1 00:30  500 kcal   <- in UTC this is the day before (T-2): the Berlin day is the day of the user
            T-1 12:00  700 kcal
            T-3 12:00 1000 kcal
            T-6 12:00  800 kcal
            T-7 12:00 9000 kcal   <- outside "Last 7 days" (T-6 to T), inside "Last 30 days"
  exercise  T-2 12:00 30 min, 100 kcal      T-8 12:00 999 min, 55 kcal
  profile   male, 30 years, 180 cm, 80 kg, moderate, lose weight:
            BMR = 10 x 80 + 6.25 x 180 - 5 x 30 + 5 = 1780, x 1.55 = 2759, - 500 = 2259 -> target 2260 kcal.

  Last 7 days: T-1 = 1200, T = 250, T-3 = 1000, T-6 = 800 -> total 3250, 4 days, average 812.5, 5 entries (with UTC days it would be 5 days).
  Today:       total 250, 1 day, 5 entries -> 1, share of the target 250 / 2260 = 11%.
  Last 30 days: total 12250, 5 days, average 2450.0, 6 entries.
"""
import base64
import json
import logging
import os
import subprocess
import sys
import uuid
from datetime import datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import psycopg
import pytest
from streamlit.testing.v1 import AppTest

import app
import config
import main
from analytics import dashboard, stats
from database import db

APP_FILE = str(Path(__file__).resolve().parent.parent / "app.py")
BERLIN = ZoneInfo("Europe/Berlin")


# ---------------------------------------------------------------- without a database
def test_importing_app_does_not_start_the_page_and_the_pages_exist():
    assert callable(app.main) and callable(app.setup) and callable(app.run_page)
    assert list(app.PAGES) == ["🏠 Overview", "📈 Goal", "❤️ Heart Rate", "🧑‍🏫 Coach", "✨ Log Meal and Activity", "📋 Meal History", "🏃 Exercise History", "🥑 Food Basket",
                               "💪 Fitness Activity", "👤 My Profile", "🎯 Fitness Expectation"]
    assert all(callable(page) for page in app.PAGES.values())
    for name in ("overview", "ai_meal", "meal_history", "exercise_history", "food_database", "fitness_activity", "my_profile", "my_goals"):
        assert getattr(app, name) is app.PAGES[next(k for k, v in app.PAGES.items() if v is getattr(app, name))]


def test_the_login_page_opens_without_a_database_and_without_errors():
    at = AppTest.from_file(APP_FILE, default_timeout=30).run()
    assert not at.exception and not at.error
    assert [t.label for t in at.tabs] == ["Login", "Create Account"]


def test_the_overview_does_not_calculate_its_own_numbers():
    """Every number comes from stats.compute_stats: the old calculations of app.py are gone."""
    source = Path(APP_FILE).read_text(encoding="utf-8")
    assert "stats.compute_stats(" in source
    for old in ('.groupby("date")', 'filtered["calories_kcal"].sum()', 'nunique()', '"Europe/Berlin"', 'tz_convert', 'build_daily_balance('):
        assert old not in source, old


@pytest.mark.parametrize("error, context, expected", [
    (psycopg.OperationalError("connection to server at 'db.example' failed: password=hunter2"), "Unable to load this page",
     "Unable to connect to the database. Check that PostgreSQL is running and that DATABASE_URL is correct. The details are in the server log."),
    (ValueError("secret text"), "Unable to load this page", "Unable to load this page (ValueError). The details are in the server log."),
    (KeyError("x"), "Login failed", "Login failed (KeyError). The details are in the server log."),
])
def test_the_error_text_is_short_and_never_contains_the_exception_text(error, context, expected):
    assert app.error_message(error, context) == expected


def test_the_time_zone_setting():
    assert config.TIMEZONE == "Europe/Berlin"
    run = lambda value: subprocess.run([sys.executable, "-c", "import config; print(config.TIMEZONE)"], capture_output=True, text=True,
                                       env={**os.environ, "TIMEZONE": value}, cwd=Path(APP_FILE).parent)
    assert run("America/New_York").stdout.strip() == "America/New_York"
    bad = run("Mars/Olympus")
    assert bad.returncode != 0 and "not a valid time zone name" in bad.stderr


def test_the_days_follow_config_timezone(monkeypatch):
    entries = [{"consumed_at": datetime(2026, 12, 14, 23, 30, tzinfo=ZoneInfo("UTC")), "food_name": "x", "quantity_g": 1,
                "calories_kcal": 1, "protein_g": 0, "carbohydrates_g": 0, "fat_g": 0, "fibre_g": 0}]
    assert str(dashboard.build_frame(entries)["day"][0]) == "2026-12-15"                  # 00:30 in Berlin
    monkeypatch.setattr(config, "TIMEZONE", "America/New_York")
    assert str(dashboard.build_frame(entries)["day"][0]) == "2026-12-14"                  # 18:30 in New York
    assert stats.today_berlin() == pd.Timestamp.now(tz="America/New_York").date()
    monkeypatch.setattr(config, "TIMEZONE", "Pacific/Kiritimati")                         # UTC+14 and UTC-11 are never on the same date
    far_east = stats.today_berlin()
    monkeypatch.setattr(config, "TIMEZONE", "Pacific/Pago_Pago")
    assert far_east > stats.today_berlin()


# ---------------------------------------------------------------- with a database
@pytest.fixture
def web(pg, monkeypatch, tmp_path):
    """The app (and the terminal) talk to the test database. Users made by a test are deleted afterwards."""
    monkeypatch.setattr(config, "DATABASE_URL", os.environ["TEST_DATABASE_URL"])
    monkeypatch.setattr(config, "OUTPUT_DIR", tmp_path)
    made = []
    yield made
    pg.rollback()
    for uid in made:
        for table in ("integration_meals", "integration_exercises", "integration_weight_log", "staging_records"):
            pg.execute(f"DELETE FROM {table} WHERE user_id = %s", (uid,))
        pg.execute("DELETE FROM users WHERE user_id = %s", (uid,))
    pg.commit()


def make_user(pg, made, complete=True):
    name = f"web_{uuid.uuid4().hex[:8]}"
    uid = db.register_user(pg, name, "password123")
    made.append(uid)
    if complete:
        db.update_profile(pg, uid, age=30, sex="male", height_cm=180, weight_kg=80, activity_level="moderate", goal="lose_weight")
    return uid, name


def berlin(day, hour, minute=0):
    return datetime.combine(day, time(hour, minute), tzinfo=BERLIN)


def staging(pg, uid, kind):
    return pg.execute("INSERT INTO staging_records (user_id, record_type, raw_text, payload, status) VALUES (%s, %s, 't', '[]', 'PROCESSED') "
                      "RETURNING id", (uid, kind)).fetchone()["id"]


def meal(pg, uid, ts, kcal, protein=10):
    pg.execute("""INSERT INTO integration_meals (user_id, staging_id, food_id, quantity_g, calories_kcal, protein_g, carbohydrates_g, fat_g,
                                                 fibre_g, consumed_at)
                  VALUES (%s, %s, (SELECT min(food_id) FROM integration_food_items), 100, %s, %s, 20, 5, 3, %s)""",
               (uid, staging(pg, uid, "MEAL"), kcal, protein, ts))


def workout(pg, uid, ts, minutes, kcal):
    pg.execute("""INSERT INTO integration_exercises (user_id, staging_id, exercise_id, duration_min, weight_kg_used, calories_burned_kcal,
                                                     performed_at)
                  VALUES (%s, %s, (SELECT min(exercise_id) FROM integration_exercise_items), %s, 80, %s, %s)""",
               (uid, staging(pg, uid, "EXERCISE"), minutes, kcal, ts))


def fixed_dataset(pg, made):
    uid, name = make_user(pg, made)
    t = stats.today_berlin()
    meal(pg, uid, berlin(t, 9), 250)
    meal(pg, uid, berlin(t - timedelta(days=1), 0, 30), 500)
    meal(pg, uid, berlin(t - timedelta(days=1), 12), 700)
    meal(pg, uid, berlin(t - timedelta(days=3), 12), 1000)
    meal(pg, uid, berlin(t - timedelta(days=6), 12), 800)
    meal(pg, uid, berlin(t - timedelta(days=7), 12), 9000)
    workout(pg, uid, berlin(t - timedelta(days=2), 12), 30, 100)
    workout(pg, uid, berlin(t - timedelta(days=8), 12), 999, 55)
    pg.commit()
    return uid, name


def open_app(uid, name, page=None):
    at = AppTest.from_file(APP_FILE, default_timeout=60)
    at.session_state["user_id"] = uid
    at.session_state["username"] = name
    at.run()
    if page:
        at.sidebar.radio[0].set_value(page).run()
    return at


def metrics(at):
    return {m.label: m.value for m in at.metric}


def values(trace_axis):
    """The numbers or labels of a Plotly axis (Plotly 6 may send a numpy array as base64)."""
    if isinstance(trace_axis, dict) and "bdata" in trace_axis:
        return np.frombuffer(base64.b64decode(trace_axis["bdata"]), dtype=np.dtype(trace_axis["dtype"])).tolist()
    return list(trace_axis)


def charts(at):
    """{title: [(x, y), ...] of every trace} for the Plotly charts of the page."""
    found = {}
    for element in at.get("plotly_chart"):
        spec = json.loads(element.proto.spec)
        title = (spec["layout"].get("title") or {}).get("text")
        found[title] = [(values(t["x"]), values(t["y"])) for t in spec["data"]]
    return found


def terminal(pg, uid, name, command, monkeypatch):
    """Run one terminal command in a real session and return everything printed."""
    out, it = [], iter([command, "/logout"])
    monkeypatch.setattr(main, "say", lambda t="": out.append(str(t)))
    monkeypatch.setattr(main, "ask", lambda p: next(it))
    main.session(pg, uid, name)
    return out


def fact(lines, start):
    """The text of a key fact line of /dashboard: '  - Average: 812.5 kcal per logged day' -> '812.5 kcal per logged day'."""
    line = next(l for l in lines if l.strip().startswith(f"- {start}"))
    return line.strip()[2 + len(start):].strip()


@pytest.mark.parametrize("period, command, total, days, entries", [
    ("Last 7 days", "/dashboard 7", "3,250.0", 4, 5),
    ("Last 30 days", "/dashboard 30", "12,250.0", 5, 6),
])
def test_the_overview_shows_the_same_numbers_as_the_terminal_dashboard(pg, web, monkeypatch, period, command, total, days, entries):
    uid, name = fixed_dataset(pg, web)
    lines = terminal(pg, uid, name, command, monkeypatch)
    at = open_app(uid, name)
    at.selectbox[0].set_value(period).run()
    assert not at.exception and not at.error
    shown = metrics(at)
    average = f"{12250 / 5:,.1f}" if days == 5 else f"{3250 / 4:,.1f}"
    # the terminal says "Average: 812.5 kcal per logged day" and "Days logged: 4 of 7"
    assert fact(lines, "Average:") == f"{average} kcal per logged day"
    assert shown["Average per day (kcal)"] == average
    assert fact(lines, "Days logged:").split(" of ")[0] == str(days) == shown["Days logged"]
    assert shown["Total calories (kcal)"] == total and shown["Total entries"] == str(entries)


def test_the_overview_numbers_are_the_numbers_of_compute_stats(pg, web):
    uid, name = fixed_dataset(pg, web)
    with db.connect() as conn:
        meals = dashboard.build_frame(db.get_entries_for_dashboard(conn, uid))
        exercises = dashboard.build_exercise_frame(db.get_exercises_for_dashboard(conn, uid))
        result = stats.compute_stats(meals, exercises, db.get_profile(conn, uid), 30)
    shown = metrics(open_app(uid, name).selectbox[0].set_value("Last 30 days").run())
    assert shown["Total calories (kcal)"] == f"{result.total_calories:,.1f}" == "12,250.0"
    assert shown["Days logged"] == str(result.days_logged) == "5"
    assert shown["Eaten today (kcal)"] == f"{result.eaten_today:,.1f}" == "250.0"
    assert result.calories_burned == 155 and result.net_calories == 12250 - 155               # both exercises are inside the 30 days


def test_the_charts_show_the_numbers_of_compute_stats(pg, web):
    """Calories per day, nutrient totals and top foods of the last 7 days (the dataset: 10 g protein, 20 g carbohydrates, 5 g fat, 3 g fibre per meal)."""
    uid, name = fixed_dataset(pg, web)
    at = open_app(uid, name)
    at.selectbox[0].set_value("Last 7 days").run()
    shown = charts(at)
    t = stats.today_berlin()
    per_day = dict(zip(shown["Calories per day"][0][0], shown["Calories per day"][0][1]))
    assert len(per_day) == 7 and per_day[f"{(t - timedelta(days=1)):%a %d %b %Y}"] == 1200 and per_day[f"{t:%a %d %b %Y}"] == 250
    assert per_day[f"{(t - timedelta(days=2)):%a %d %b %Y}"] == 0                       # with UTC days the 00:30 meal would be here
    assert sum(per_day.values()) == 3250
    totals = shown["Nutrient totals"][0]
    assert totals[1] == ["Protein", "Carbohydrates", "Fat", "Fibre"] and totals[0] == [50, 100, 25, 15]
    top = shown["Top foods by calories"][0]
    assert top[0] == [3250] and len(top[1]) == 1                                        # the same food in every meal
    balance = shown["Daily calorie balance"]
    assert [sum(trace[1]) for trace in balance] == [3250, 100, 3150]                    # eaten, burned, net


def test_the_30_day_period_has_30_days_and_ends_today(pg, web):
    uid, name = make_user(pg, web)
    t = stats.today_berlin()
    meal(pg, uid, berlin(t - timedelta(days=29), 12), 100)                              # the first of the 30 days
    meal(pg, uid, berlin(t - timedelta(days=30), 12), 900)                              # one day too old
    pg.commit()
    shown = metrics(open_app(uid, name).selectbox[0].set_value("Last 30 days").run())
    assert shown["Total calories (kcal)"] == "100.0" and shown["Days logged"] == "1"


def test_the_overview_uses_berlin_days(pg, web):
    """The meal at 00:30 in Berlin is a meal of that Berlin day: 4 days logged in the last 7 days, not 5."""
    uid, name = fixed_dataset(pg, web)
    at = open_app(uid, name)
    at.selectbox[0].set_value("Last 7 days").run()
    assert metrics(at)["Days logged"] == "4"


def test_the_today_period_and_the_target(pg, web):
    uid, name = fixed_dataset(pg, web)
    at = open_app(uid, name)
    at.selectbox[0].set_value("Today").run()
    shown = metrics(at)
    assert shown["Total calories (kcal)"] == "250.0" and shown["Total entries"] == "1"
    assert shown["Daily calorie target (kcal)"] == "2,260" and shown["Today's share of the target"] == "11%"
    assert "Daily calorie target: 2260 kcal (general estimate, not medical advice)" in [i.value for i in at.info]


def test_the_balance_and_the_exercise_numbers_of_the_overview(pg, web):
    uid, name = fixed_dataset(pg, web)
    at = open_app(uid, name)
    at.selectbox[0].set_value("Last 7 days").run()
    shown = metrics(at)
    assert shown["Calories burned (estimated)"] == "100.0 kcal" and shown["Total exercise minutes"] == "30 min"   # the 999 minutes are outside


def test_the_daily_balance_from_the_views_equals_the_one_built_from_the_records(pg, web):
    uid, _ = fixed_dataset(pg, web)
    t = stats.today_berlin()
    first = t - timedelta(days=29)
    meal(pg, uid, berlin(first, 12), 100)                                                 # the first and the last day of the range have data
    workout(pg, uid, berlin(first, 13), 10, 40)
    pg.commit()
    entries = db.get_entries_for_dashboard(pg, uid)
    meals = dashboard.build_frame(entries)
    exercises = dashboard.build_exercise_frame(db.get_exercises_for_dashboard(pg, uid))
    from_records = dashboard.build_daily_balance(meals, exercises, first, t)
    from_view = dashboard.daily_balance_from_view(db.get_daily_balance(pg, uid, first, t), first, t)
    pd.testing.assert_frame_equal(from_view, from_records, check_dtype=False)
    assert from_view["calories_eaten"].sum() == 12350 and from_view["calories_burned"].sum() == 195
    assert from_view.loc[0, "calories_eaten"] == 100 and from_view.loc[0, "exercise_minutes"] == 10


def test_the_views_group_days_in_berlin_time(pg, web):
    uid, _ = make_user(pg, web)
    meal(pg, uid, datetime(2026, 12, 14, 23, 30, tzinfo=ZoneInfo("UTC")), 100)           # 00:30 on 15 Dec in Berlin
    meal(pg, uid, datetime(2026, 7, 14, 22, 30, tzinfo=ZoneInfo("UTC")), 50)             # 00:30 on 15 Jul (summer time)
    workout(pg, uid, datetime(2026, 12, 14, 23, 30, tzinfo=ZoneInfo("UTC")), 20, 70)
    pg.commit()
    rows = pg.execute("SELECT day, calories_in, calories_out, exercise_min FROM presentation_daily_balance WHERE user_id = %s ORDER BY day",
                      (uid,)).fetchall()
    assert [(str(r["day"]), float(r["calories_in"]), float(r["calories_out"]), float(r["exercise_min"])) for r in rows] == [
        ("2026-07-15", 50.0, 0.0, 0.0), ("2026-12-15", 100.0, 70.0, 20.0)]


def test_the_empty_balance_has_zero_rows(pg, web):
    uid, _ = make_user(pg, web)
    first, last = stats.today_berlin() - timedelta(days=2), stats.today_berlin()
    frame = dashboard.daily_balance_from_view(db.get_daily_balance(pg, uid, first, last), first, last)
    assert len(frame) == 3 and frame[["calories_eaten", "calories_burned", "exercise_minutes", "net_calories"]].sum().sum() == 0


def test_a_new_user_sees_every_page_without_errors(pg, web):
    uid, name = make_user(pg, web, complete=False)
    at = open_app(uid, name)
    assert not at.exception and not at.error
    assert metrics(at)["Total calories (kcal)"] == "0.0" and metrics(at)["Daily calorie target (kcal)"] == "-"
    assert any("Complete your profile" in c.value for c in at.caption)
    for page in app.PAGES:
        at.sidebar.radio[0].set_value(page).run()
        assert not at.exception and not at.error, page


def test_my_profile_saves_sex_and_target_weight_and_shows_the_target_with_its_label(pg, web):
    uid, name = make_user(pg, web, complete=False)
    at = open_app(uid, name, "👤 My Profile")
    assert [n.label for n in at.number_input] == ["Age", "Height (cm)", "Weight (kg)", "Target weight (kg)"]
    assert at.selectbox[0].label.startswith("Sex")
    at.number_input[0].set_value(30)
    at.selectbox[0].set_value("male")
    at.number_input[1].set_value(180.0)
    at.number_input[2].set_value(80.0)
    at.number_input[3].set_value(72.5)
    at.selectbox[1].set_value("moderate")
    next(b for b in at.button if b.label == "Save Profile").click().run()
    assert not at.exception and not at.error
    profile = db.get_profile(pg, uid)
    assert (profile["age"], profile["sex"], float(profile["height_cm"]), float(profile["weight_kg"]), float(profile["target_weight_kg"]),
            profile["activity_level"]) == (30, "male", 180, 80, 72.5, "moderate")
    assert "Profile saved." in [s.value for s in at.success]
    assert not [i for i in at.info if "calorie target" in i.value]                  # no goal yet: no target, only the hint
    db.update_profile(pg, uid, goal="maintain")
    at = open_app(uid, name, "👤 My Profile")
    assert "Daily calorie target: 2760 kcal (general estimate, not medical advice)" in [i.value for i in at.info]


def test_my_goals_saves_the_goal_and_shows_the_target(pg, web):
    uid, name = make_user(pg, web)
    at = open_app(uid, name, "🎯 Fitness Expectation")
    at.session_state["goal_choice"] = "gain_muscle"                 # (AppTest cannot pick an option of a radio that has a format_func)
    at.run()
    next(b for b in at.button if b.label == "Save Goal").click().run()
    assert db.get_profile(pg, uid)["goal"] == "gain_muscle"
    assert "Daily calorie target: 3060 kcal (general estimate, not medical advice)" in [i.value for i in at.info]          # 2759 + 300


def test_a_database_error_is_logged_and_the_page_shows_a_short_message(pg, web, monkeypatch, caplog):
    uid, name = make_user(pg, web)
    monkeypatch.setattr(db, "connect", lambda *a, **k: (_ for _ in ()).throw(psycopg.OperationalError("password=hunter2 refused")))
    with caplog.at_level(logging.ERROR, logger="nutrifit.app"):
        at = open_app(uid, name)
    assert [e.value for e in at.error] == [
        "Unable to connect to the database. Check that PostgreSQL is running and that DATABASE_URL is correct. The details are in the server log."]
    assert not at.exception and "hunter2" not in " ".join(e.value for e in at.error)
    assert any(r.exc_info and "password=hunter2 refused" in str(r.exc_info[1]) for r in caplog.records)          # the real error is in the log


def test_another_error_names_its_type_and_is_logged(pg, web, monkeypatch, caplog):
    uid, name = make_user(pg, web)
    monkeypatch.setattr(db, "get_profile", lambda *a, **k: 1 / 0)
    with caplog.at_level(logging.ERROR, logger="nutrifit.app"):
        at = open_app(uid, name)
    assert [e.value for e in at.error] == ["Unable to load this page (ZeroDivisionError). The details are in the server log."]
    assert any(r.exc_info and r.exc_info[0] is ZeroDivisionError for r in caplog.records)


def test_in_debug_mode_the_real_exception_is_shown(pg, web, monkeypatch):
    uid, name = make_user(pg, web)
    monkeypatch.setattr(config, "DEBUG", True)
    monkeypatch.setattr(db, "get_profile", lambda *a, **k: 1 / 0)
    at = open_app(uid, name)
    assert len(at.exception) == 1 and at.exception[0].message == "division by zero" and not at.error


def test_the_log_meal_page_reviews_the_foods_and_the_exercises_of_one_sentence(pg, web, monkeypatch):
    uid, name = make_user(pg, web)
    monkeypatch.setattr(app.assistant, "extract_items", lambda text, *a, **k: ([{"food_name": "banana", "quantity_g": 100}],
                                                                                [{"exercise_name": "running", "duration_min": 30}]))
    at = open_app(uid, name, "✨ Log Meal and Activity")
    at.text_area[0].set_value("I ate a banana and ran 30 minutes")
    next(b for b in at.button if b.label == "Analyse Meal").click().run()
    assert not at.exception and not at.error
    assert not any("saves meals only" in w.value for w in at.warning)
    assert [s.value for s in at.subheader if s.value.startswith("Review")] == ["Review detected foods", "Review detected exercises"]


def test_the_log_meal_page_with_nothing_found_says_so(pg, web, monkeypatch):
    uid, name = make_user(pg, web)
    monkeypatch.setattr(app.assistant, "extract_items", lambda text, *a, **k: ([], []))
    at = open_app(uid, name, "✨ Log Meal and Activity")
    at.text_area[0].set_value("hello")
    next(b for b in at.button if b.label == "Analyse Meal").click().run()
    assert "No foods or exercises detected. Try another description." in [i.value for i in at.info] and not at.warning


def test_a_sentence_with_only_exercise_shows_only_the_exercise_review(pg, web, monkeypatch):
    uid, name = make_user(pg, web)
    monkeypatch.setattr(app.assistant, "extract_items", lambda text, *a, **k: ([], [{"exercise_name": "running", "duration_min": 30}]))
    at = open_app(uid, name, "✨ Log Meal and Activity")
    at.text_area[0].set_value("I ran 30 minutes")
    next(b for b in at.button if b.label == "Analyse Meal").click().run()
    assert [s.value for s in at.subheader if s.value.startswith("Review")] == ["Review detected exercises"]
    assert not any("No foods" in i.value for i in at.info)