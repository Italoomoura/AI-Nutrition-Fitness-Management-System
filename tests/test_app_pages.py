"""Tests of the three pages of T43 (Goal, Heart Rate, Coach) and of analytics/goal_chart.py.

The first group needs no database. The second runs the real app with AppTest against the test database (TEST_DATABASE_URL).

THE FIXED DATASET (T is today in Europe/Berlin). Profile: man, 30 years, 180 cm, 80 kg, moderate, lose weight, target 75 kg.
  weights   T-6 82.0, T-3 81.0, T-1 80.5 kg
  meals     2200 kcal on T-1, T-2 and T-3 (average of the logged days: 2200)
  daily use = 2759 kcal. Formula (see tests/test_whatif.py):  eat 2200 -> 9.8 weeks;  eat 1800 -> 5.7 weeks;  eat 1800 + 30 min -> 4.7 weeks.
  A forecast line ends at T + round(weeks x 7) days: 9.8 -> 69 days, 5.7 -> 40 days, 4.7 -> 33 days (always at the target weight, 75 kg).
  heart     T-1: rest 60 and 70 bpm, one 'exercise' reading of 150 bpm  -> average 93.3, resting 65, highest 150, 3 readings.
"""
import json
import config
from datetime import date, datetime, timedelta, timezone

import pytest
import streamlit as st

import app
from analytics import compare, goal_chart, heart_rate, stats
from assistant import recommend, whatif
from database import db
from tests.test_app import APP_FILE, berlin, charts, make_user, meal, metrics, open_app, web, workout  # noqa: F401  (web is a fixture)

TODAY = date(2026, 12, 15)


# ---------------------------------------------------------------- goal_chart, no database
def test_straight_forecast_goes_from_the_current_weight_to_the_target_after_the_weeks():
    assert goal_chart.straight_forecast(TODAY, 80, 75, 5.7) == [(TODAY, 80.0), (TODAY + timedelta(days=40), 75.0)]     # 5.7 x 7 = 39.9
    assert goal_chart.straight_forecast(TODAY, 80, 75, 4.7)[1][0] == TODAY + timedelta(days=33)                       # 32.9
    assert goal_chart.straight_forecast(TODAY, 80, 75, 9.8)[1][0] == TODAY + timedelta(days=69)                       # 68.6


@pytest.mark.parametrize("weeks", [None, 0, -1])
def test_no_forecast_line_without_a_result_or_when_the_target_is_reached(weeks):
    assert goal_chart.straight_forecast(TODAY, 80, 75, weeks) == []


def test_model_forecast_points_start_today_and_follow_the_steps():
    assert goal_chart.model_forecast_points(TODAY, 80, [(4, 78.0), (8, 76.5)]) == [
        (TODAY, 80.0), (TODAY + timedelta(days=28), 78.0), (TODAY + timedelta(days=56), 76.5)]
    assert goal_chart.model_forecast_points(TODAY, 80, []) == []


def test_the_weight_figure_has_a_solid_target_line_and_dashed_forecasts():
    weights = [(TODAY - timedelta(days=6), 82.0), (TODAY, 80.0)]
    forecast = goal_chart.straight_forecast(TODAY, 80, 75, 5.7)
    fig = goal_chart.weight_figure(weights, 75, [("Formula", forecast, goal_chart.BLUE)])
    by_name = {t.name: t for t in fig.data}
    assert list(by_name) == ["Weight", "Target weight", "Formula"]
    assert list(by_name["Weight"].y) == [82.0, 80.0]
    assert list(by_name["Target weight"].y) == [75.0, 75.0] and by_name["Target weight"].line.dash is None
    assert list(by_name["Target weight"].x) == [TODAY - timedelta(days=6), TODAY + timedelta(days=40)]       # over the whole chart
    assert by_name["Formula"].line.dash == "dash" and list(by_name["Formula"].y) == [80.0, 75.0]
    assert by_name["Weight"].line.dash is None


def test_the_weight_figure_leaves_out_what_is_missing():
    assert [t.name for t in goal_chart.weight_figure([], None, []).data] == []
    assert [t.name for t in goal_chart.weight_figure([(TODAY, 80.0)], None, [("x", [], "#000")]).data] == ["Weight"]
    assert [t.name for t in goal_chart.weight_figure([], 75, []).data] == []                    # a target line needs dates to span
    assert [t.name for t in goal_chart.weight_figure([], 75, [("x", [(TODAY, 80.0), (TODAY, 75.0)], "#000")]).data] == ["Target weight", "x"]


def test_the_pages_are_listed_in_the_menu_before_the_old_ones():
    assert list(app.PAGES)[:4] == ["🏠 Overview", "📈 Goal", "❤️ Heart Rate", "🧑‍🏫 Coach"]


def test_web_text_has_no_terminal_commands():
    assert "/profile" not in app.web_text(whatif.NO_TARGET_MESSAGE) and "/profile" not in app.web_text(whatif.INCOMPLETE_MESSAGE)
    assert "My Profile" in app.web_text(whatif.NO_TARGET_MESSAGE)


def test_no_page_query_runs_without_a_user_filter_or_limit():
    """The cached queries all take the user id; the weights are limited."""
    for function in (app.cached_weights, app.cached_heart_report, app.cached_comparison):
        assert function.__wrapped__.__code__.co_varnames[0] == "user_id"
    assert app.MAX_WEIGHTS == 730


# ---------------------------------------------------------------- with a database
@pytest.fixture(autouse=True)
def fresh_cache():
    st.cache_data.clear()
    yield
    st.cache_data.clear()


def complete(pg, made, target=75):
    uid, name = make_user(pg, made)
    db.update_profile(pg, uid, target_weight_kg=target)
    return uid, name


def fixed(pg, made):
    uid, name = complete(pg, made)
    t = stats.today_berlin()
    for back, kg in [(6, 82.0), (3, 81.0), (1, 80.5)]:
        db.log_weight(pg, uid, kg, t - timedelta(days=back))
    for back in (1, 2, 3):
        meal(pg, uid, berlin(t - timedelta(days=back), 12), 2200)
    pg.commit()
    return uid, name


def forecast_lines(at):
    """{name: (x, y)} of every trace of the weight chart."""
    spec = json.loads(at.get("plotly_chart")[0].proto.spec)
    return {t["name"]: (list(t["x"]), charts_values(t["y"])) for t in spec["data"]}


def charts_values(axis):
    from tests.test_app import values
    return values(axis)


def texts(at):
    return [e.value for e in list(at.markdown) + list(at.caption) + list(at.info) + list(at.warning) + list(at.success)]


def click(at, label):
    next(b for b in at.button if b.label == label).click().run()


def test_goal_page_shows_history_target_and_the_forecast_of_the_habits(pg, web):
    uid, name = fixed(pg, web)
    at = open_app(uid, name, "📈 Goal")
    assert not at.exception and not at.error
    t = stats.today_berlin()
    lines = forecast_lines(at)
    assert list(lines) == ["Weight", "Target weight", "Forecast at your average intake (formula)"]
    assert lines["Weight"][1] == [82.0, 81.0, 80.5]
    assert lines["Weight"][0] == [str(t - timedelta(days=d)) for d in (6, 3, 1)]
    assert lines["Target weight"][1] == [75.0, 75.0]
    assert lines["Forecast at your average intake (formula)"] == ([str(t), str(t + timedelta(days=69))], [80.0, 75.0])
    assert any("About 9.8 weeks to reach your target weight" in x for x in texts(at))


def test_what_if_form_calls_the_same_functions_as_ask_without_the_ai(pg, web, monkeypatch):
    def no_ai(*args, **kwargs):
        raise AssertionError("the AI must not be called by the form")
    monkeypatch.setattr(whatif, "call_gemini_params", no_ai)
    uid, name = fixed(pg, web)
    at = open_app(uid, name, "📈 Goal")
    kcal, minutes = at.number_input[1], at.number_input[2]
    assert (kcal.label, minutes.label) == ("Calories per day", "Extra exercise (minutes per day)") and kcal.value == 2200
    kcal.set_value(1800)
    click(at, "Calculate")
    assert not at.exception and not at.error
    t = stats.today_berlin()
    assert forecast_lines(at)["What-if (formula)"] == ([str(t), str(t + timedelta(days=40))], [80.0, 75.0])
    assert any("eating 1800 kcal a day (from the form), no extra exercise" in x and "About 5.7 weeks" in x for x in texts(at))
    at.number_input[2].set_value(30)
    click(at, "Calculate")
    assert forecast_lines(at)["What-if (formula)"][0][1] == str(t + timedelta(days=33))
    assert any("30 extra minutes of exercise a day (about 200 kcal" in x and "About 4.7 weeks" in x for x in texts(at))
    # the same numbers as the terminal answer
    lines = []
    whatif.answer(pg, uid, "x", lines.append, llm=lambda q: json.dumps(
        {"intent": "goal_eta", "daily_kcal": 1800, "extra_exercise_min_per_day": 30}))
    assert any("About 4.7 weeks" in l for l in lines)


def test_what_if_form_with_the_model_uses_the_loader_and_draws_the_steps(pg, web, monkeypatch):
    uid, name = fixed(pg, web)
    result = whatif.forecast.ForecastResult(weeks=8.0, reason=None, trajectory=((4, 78.0), (8, 75.0)))
    monkeypatch.setattr(whatif, "model_forecast", lambda conn, profile, scenario, say, model_loader=None: result)
    at = open_app(uid, name, "📈 Goal")
    at.checkbox[0].check()
    click(at, "Calculate")
    assert not at.exception and not at.error
    t = stats.today_berlin()
    assert forecast_lines(at)["What-if (model)"] == ([str(t), str(t + timedelta(days=28)), str(t + timedelta(days=56))], [80.0, 78.0, 75.0])


def test_what_if_form_says_so_when_the_model_is_not_available(pg, web, monkeypatch):
    def broken(conn, profile, scenario, say, model_loader=None):
        raise whatif.ModelUnavailable("no key")
    monkeypatch.setattr(whatif, "model_forecast", broken)
    uid, name = fixed(pg, web)
    at = open_app(uid, name, "📈 Goal")
    at.checkbox[0].check()
    click(at, "Calculate")
    assert not at.exception and not at.error
    assert any("Estimate (model): not available (no key)." in x for x in texts(at))
    assert "What-if (model)" not in forecast_lines(at) and "What-if (formula)" in forecast_lines(at)


def test_save_weight_adds_a_point_to_the_chart(pg, web):
    uid, name = fixed(pg, web)
    at = open_app(uid, name, "📈 Goal")
    at.number_input[0].set_value(79.5)
    click(at, "Save weight")
    assert not at.exception and not at.error
    assert forecast_lines(at)["Weight"][1] == [82.0, 81.0, 80.5, 79.5]
    assert pg.execute("SELECT logged_on FROM integration_weight_log WHERE user_id = %s ORDER BY logged_on DESC LIMIT 1",
                      (uid,)).fetchone()["logged_on"] == stats.today_berlin()


def test_ask_on_the_goal_page_uses_the_same_code_as_ask(pg, web, monkeypatch):
    questions = []

    def fake_ai(text):
        questions.append(text)
        return json.dumps({"intent": "goal_eta", "daily_kcal": 1800, "extra_exercise_min_per_day": None})
    monkeypatch.setattr(whatif, "call_gemini_params", fake_ai)
    uid, name = fixed(pg, web)
    at = open_app(uid, name, "📈 Goal")
    at.text_input[0].set_value("If I eat 1800 kcal a day, when do I get there?")
    click(at, "Ask")
    assert not at.exception and not at.error
    assert questions == ["If I eat 1800 kcal a day, when do I get there?"]
    assert any("About 5.7 weeks" in x for x in texts(at))


def test_ask_with_an_empty_question_does_not_call_the_ai(pg, web, monkeypatch):
    monkeypatch.setattr(whatif, "call_gemini_params", lambda q: pytest.fail("no question, no AI"))
    uid, name = fixed(pg, web)
    at = open_app(uid, name, "📈 Goal")
    click(at, "Ask")
    assert [w.value for w in at.warning] == ["Type a question first."]


def test_goal_page_for_a_user_with_no_data_is_friendly(pg, web):
    uid, name = complete(pg, web)
    pg.commit()
    at = open_app(uid, name, "📈 Goal")
    assert not at.exception and not at.error
    assert any("No weight history yet" in i.value for i in at.info)
    assert any(i.value == app.NO_HABITS_WEB and "/ask" not in i.value for i in at.info)


def test_goal_page_without_a_target_or_a_profile_is_friendly(pg, web):
    uid, name = make_user(pg, web)                                                     # complete profile, no target weight
    pg.commit()
    at = open_app(uid, name, "📈 Goal")
    assert not at.exception and not at.error
    assert any("no target weight" in i.value for i in at.info)
    assert any("My Profile" in i.value and "/profile" not in i.value for i in at.info)
    assert not at.get("plotly_chart")
    empty, empty_name = make_user(pg, web, complete=False)
    pg.commit()
    at = open_app(empty, empty_name, "📈 Goal")
    assert not at.exception and not at.error and at.info


def test_goal_page_when_the_target_is_already_reached(pg, web):
    uid, name = complete(pg, web, target=80)
    t = stats.today_berlin()
    db.log_weight(pg, uid, 80.0, t - timedelta(days=1))
    for back in (1, 2, 3):
        meal(pg, uid, berlin(t - timedelta(days=back), 12), 2200)
    pg.commit()
    at = open_app(uid, name, "📈 Goal")
    assert not at.exception and not at.error
    assert list(forecast_lines(at)) == ["Weight", "Target weight"]                       # no forecast line: nothing to forecast
    assert any("already at your target weight" in x or "already at your target" in x for x in texts(at))


def put_heart(pg, uid, ts, bpm, context):
    pg.execute("INSERT INTO integration_heart_rate_readings (user_id, ts, bpm, context) VALUES (%s, %s, %s, %s)", (uid, ts, bpm, context))


def test_heart_rate_page_shows_the_numbers_of_the_user_only(pg, web):
    uid, name = fixed(pg, web)
    other, _ = complete(pg, web)
    t = stats.today_berlin() - timedelta(days=1)
    for hour, bpm, context in [(7, 60, "rest"), (8, 70, "rest"), (9, 150, "exercise")]:
        put_heart(pg, uid, berlin(t, hour), bpm, context)
    put_heart(pg, other, berlin(t, 10), 200, "rest")
    put_heart(pg, uid, berlin(t - timedelta(days=1), 9), 120, "exercise")                 # a second day, lower than the first
    pg.commit()
    at = open_app(uid, name, "❤️ Heart Rate")
    assert not at.exception and not at.error
    assert metrics(at) == {"Average BPM": "100.0", "Resting BPM (average of the days)": "65.0", "Highest BPM": "150"}
    daily = at.dataframe[0].value
    assert daily["Readings"].tolist() == [1, 3] and daily["Highest"].tolist() == [120, 150]       # the average counts every reading once
    assert any(heart_rate.LABEL in c.value for c in at.caption)
    at.selectbox[0].set_value("Last 30 days").run()
    assert metrics(at)["Highest BPM"] == "150" and not at.exception


def test_heart_rate_page_without_data_or_age_is_friendly(pg, web):
    uid, name = complete(pg, web)
    pg.commit()
    at = open_app(uid, name, "❤️ Heart Rate")
    assert not at.exception and not at.error
    assert [i.value for i in at.info] == [heart_rate.NO_DATA_MESSAGE] and not at.metric
    no_age, no_age_name = make_user(pg, web, complete=False)
    put_heart(pg, no_age, berlin(stats.today_berlin(), 7), 60, "rest")
    pg.commit()
    at = open_app(no_age, no_age_name, "❤️ Heart Rate")
    assert not at.exception and not at.error
    assert any("zones need your age" in i.value for i in at.info)


def test_coach_page_without_data_is_friendly_and_the_button_calls_recommend(pg, web, monkeypatch):
    uid, name = complete(pg, web)
    pg.commit()
    said = []
    monkeypatch.setattr(recommend, "recommend", lambda conn, user_id, say, llm=None, today=None: (said.append(user_id), say("Suggestions: X"))[1])
    at = open_app(uid, name, "🧑‍🏫 Coach")
    assert not at.exception and not at.error
    assert any(compare.NO_DATA_MESSAGE.replace(" and try /compare again", "") in i.value for i in at.info)
    assert said == []                                                                 # nothing is sent until the button is pressed
    click(at, "Get suggestions")
    assert said == [uid] and any("Suggestions: X" in x for x in texts(at))
    at.sidebar.radio[0].set_value("📈 Goal").run()                                     # the lines stay in the session
    at.sidebar.radio[0].set_value("🧑‍🏫 Coach").run()
    assert any("Suggestions: X" in x for x in texts(at))


def test_coach_page_with_data_shows_the_comparison_or_why_it_is_not_shown(pg, web):
    uid, name = fixed(pg, web)
    at = open_app(uid, name, "🧑‍🏫 Coach")
    assert not at.exception and not at.error
    assert any("not shown, only" in c.value or "similar users" in c.value for c in list(at.caption) + list(at.info))


def test_coach_page_shows_percentiles_with_a_progress_bar(pg, web, monkeypatch):
    uid, name = fixed(pg, web)
    shown = compare.Measure("calories", 2200.0, percent=75, others=40, group_mean=2000.0)
    fake = compare.CompareReport(goal="lose_weight", band=30, first_day=TODAY - timedelta(days=55), last_day=TODAY, similar_users=40,
                                 has_data=True, measures=[shown])
    monkeypatch.setattr(compare, "compare", lambda conn, user_id, profile, today=None: fake)
    at = open_app(uid, name, "🧑‍🏫 Coach")
    assert not at.exception and not at.error
    assert [p.proto.value for p in at.get("progress")] == [75]
    assert any(compare.sentence(shown, "lose_weight") in x for x in texts(at))


def test_with_a_missing_goal_the_coach_asks_for_the_profile(pg, web):
    uid, name = make_user(pg, web, complete=False)
    pg.commit()
    at = open_app(uid, name, "🧑‍🏫 Coach")
    assert not at.exception and not at.error
    assert any("Fitness Expectation" in i.value and "/compare" not in i.value for i in at.info)


def test_get_weights_with_a_limit_returns_the_latest_ones_oldest_first(pg, web):
    uid, _ = complete(pg, web)
    for back in range(5, 0, -1):
        db.log_weight(pg, uid, 80 + back, TODAY - timedelta(days=back))
    pg.commit()
    assert [float(r["weight_kg"]) for r in db.get_weights(pg, uid, limit=2)] == [82.0, 81.0]          # T-2 and T-1
    assert [float(r["weight_kg"]) for r in db.get_weights(pg, uid)] == [85.0, 84.0, 83.0, 82.0, 81.0]


def test_build_scenario_fills_the_calories_from_the_habits_and_takes_the_form_numbers_as_they_are(pg, web):
    uid, _ = fixed(pg, web)
    profile = db.get_profile(pg, uid)
    habit, problem = whatif.build_scenario(pg, uid, profile, today=stats.today_berlin())
    assert problem is None and habit.kcal == 2200 and not habit.from_input and habit.minutes == 0 and habit.formula.weeks == 9.8
    form, problem = whatif.build_scenario(pg, uid, profile, 1800.0, 30.0, today=stats.today_berlin())
    assert problem is None and form.from_input and form.kcal == 1800 and form.extra_kcal == 200 and form.formula.weeks == 4.7
    assert "eating 1800 kcal a day (from the form), 30 extra minutes" in whatif.assumptions_line(profile, form, source="the form")


def test_build_scenario_gives_a_message_and_never_an_error(pg, web):
    no_meals, _ = complete(pg, web)
    no_target, _ = make_user(pg, web)
    pg.commit()
    assert whatif.build_scenario(pg, no_meals, db.get_profile(pg, no_meals)) == (None, whatif.NO_HABITS_MESSAGE)
    assert whatif.build_scenario(pg, no_target, db.get_profile(pg, no_target)) == (None, whatif.NO_TARGET_MESSAGE)
    assert whatif.build_scenario(pg, no_meals, db.get_profile(pg, no_meals), 1800.0)[1] is None            # given calories: no habits needed


def test_the_weights_of_the_chart_are_limited_to_the_latest_ones(pg, web, monkeypatch):
    uid, _ = fixed(pg, web)
    t = stats.today_berlin()
    assert app.cached_weights(uid) == [(t - timedelta(days=6), 82.0), (t - timedelta(days=3), 81.0), (t - timedelta(days=1), 80.5)]
    st.cache_data.clear()
    monkeypatch.setattr(app, "MAX_WEIGHTS", 2)
    assert app.cached_weights(uid) == [(t - timedelta(days=3), 81.0), (t - timedelta(days=1), 80.5)]


def test_the_saved_weight_gets_the_day_of_the_time_zone_of_the_app(pg, web, monkeypatch):
    """date.today() of the server is not the day of the user: pick the zone whose date differs from the date of the server."""
    zone = next(z for z in ("Pacific/Kiritimati", "Pacific/Pago_Pago")
                if (datetime.now(timezone.utc) + timedelta(hours={"Pacific/Kiritimati": 14, "Pacific/Pago_Pago": -11}[z])).date()
                != date.today())
    monkeypatch.setattr(config, "TIMEZONE", zone)
    uid, name = fixed(pg, web)
    at = open_app(uid, name, "📈 Goal")
    at.number_input[0].set_value(79.5)
    click(at, "Save weight")
    assert not at.exception and not at.error
    assert pg.execute("SELECT logged_on FROM integration_weight_log WHERE user_id = %s AND weight_kg = 79.5",
                      (uid,)).fetchone()["logged_on"] == stats.today_berlin() != date.today()


def test_the_forecast_lines_have_their_own_colours(pg, web):
    uid, name = fixed(pg, web)
    at = open_app(uid, name, "📈 Goal")
    at.number_input[1].set_value(1800)
    click(at, "Calculate")
    colours = {t["name"]: t["line"]["color"] for t in json.loads(at.get("plotly_chart")[0].proto.spec)["data"]}
    assert colours["Forecast at your average intake (formula)"] == goal_chart.ORANGE and colours["What-if (formula)"] == goal_chart.BLUE
    assert colours["Weight"] == goal_chart.TEAL


def test_the_last_ten_sessions_are_listed_newest_first(pg, web):
    uid, name = fixed(pg, web)
    t = stats.today_berlin()
    for back in range(1, 13):
        workout(pg, uid, berlin(t - timedelta(days=back % 6), 6 + back), 10 + back, 50)
        put_heart(pg, uid, berlin(t - timedelta(days=back % 6), 6 + back, 1), 100 + back, "exercise")
    pg.commit()
    at = open_app(uid, name, "❤️ Heart Rate")
    assert not at.exception and not at.error
    sessions = next(d.value for d in at.dataframe if "Exercise" in d.value.columns)
    assert len(sessions) == 10
    starts = sessions["Start"].tolist()
    assert starts[0] != starts[-1] and sessions["Minutes"].tolist()[0] == 22        # the newest session is the first row


def test_a_session_without_heart_rate_readings_does_not_break_the_heart_rate_page(pg, web):
    """An exercise saved by hand has no readings (found in the demo of T44): the page lists it and shows nothing for its average."""
    uid, name = fixed(pg, web)
    t = stats.today_berlin()
    put_heart(pg, uid, berlin(t - timedelta(days=1), 9), 70, "rest")
    workout(pg, uid, berlin(t, 8), 30, 300)                                    # a session, no readings at all
    pg.commit()
    at = open_app(uid, name, "❤️ Heart Rate")
    assert not at.exception and not at.error
    sessions = next(d.value for d in at.dataframe if "Exercise" in d.value.columns)
    assert len(sessions) == 1 and sessions["Minutes"].tolist() == [30] and sessions["Average BPM"].isna().all()
