"""Tests of the exercise part of the Log Meal and Activity page (T45).

THE EXAMPLE of the acceptance criteria, worked out by hand. User: 80 kg. Sentence "I ran for 30 minutes and ate 100 g of rice".
The AI (a fake) gives the food "rice" (100 g) and the exercise "running" (30 min). Both names match several rows, so the user chooses:
  rice, white, medium-grain, raw (food_id 61): 360 kcal per 100 g  -> 100 g = 360.00 kcal
  Jogging, general, self-selected pace (exercise_id 23, MET 7.5): 7.5 x 80 kg x 30 / 60 = 300.00 kcal burned (an estimate)
The page never calculates these numbers: db.save_meal and db.save_exercise do (trigger and stored procedure).
"""
import pytest
import streamlit as st

import app
from database import db
from tests.test_app import make_user, open_app, web, berlin  # noqa: F401  (web is a fixture)

RICE, JOGGING = 61, 23
SENTENCE = "I ran for 30 minutes and ate 100 g of rice"
BOTH = ([{"food_name": "rice", "quantity_g": 100}], [{"exercise_name": "running", "duration_min": 30}])
EXACT = ([{"food_name": "Broccoli, raw", "quantity_g": 100}], [{"exercise_name": "Jogging, general, self-selected pace", "duration_min": 30}])


@pytest.fixture(autouse=True)
def fresh_cache():
    st.cache_data.clear()
    yield
    st.cache_data.clear()


def analyse(pg, web, monkeypatch, output=BOTH, weight=True, sentence=SENTENCE):
    uid, name = make_user(pg, web)
    if not weight:
        pg.execute("UPDATE user_profiles SET weight_kg = NULL WHERE user_id = %s", (uid,))
        pg.commit()
    monkeypatch.setattr(app.assistant, "extract_items", lambda text, *a, **k: output)
    at = open_app(uid, name, "✨ Log Meal and Activity")
    at.text_area[0].set_value(sentence)
    click(at, "Analyse Meal")
    return at, uid, name


def click(at, label):
    next(b for b in at.button if b.label == label).click().run()


def choose_both(at):
    at.session_state["meal_1_0_food"] = RICE
    at.session_state["exercise_1_0_exercise"] = JOGGING
    at.run()


def counts(pg, uid):
    one = lambda t: pg.execute(f"SELECT count(*) AS n FROM {t} WHERE user_id = %s", (uid,)).fetchone()["n"]
    return {"meals": one("integration_meals"), "exercises": one("integration_exercises"), "staging": one("staging_records")}


def texts(at):
    return [e.value for e in list(at.success) + list(at.error) + list(at.warning) + list(at.info)]


def test_the_review_has_a_section_for_the_foods_and_one_for_the_exercises(pg, web, monkeypatch):
    at, uid, _ = analyse(pg, web, monkeypatch)
    assert not at.exception and not at.error
    assert [s.value for s in at.subheader if s.value.startswith("Review")] == ["Review detected foods", "Review detected exercises"]
    assert [c.label for c in at.checkbox] == ["Skip this item", "Skip this exercise"]
    minutes = next(n for n in at.number_input if n.label == "Duration (minutes)")
    assert minutes.value == 30.0 and minutes.max == 1440.0                      # a number input in minutes, filled from the AI
    assert "Choose the correct exercise from the database." in texts(at)        # "running" matches several exercises: nothing is guessed
    assert counts(pg, uid) == {"meals": 0, "exercises": 0, "staging": 0}        # nothing is saved before the confirmation


def test_i_ran_for_30_minutes_and_ate_100_g_of_rice_saves_both_and_says_estimate(pg, web, monkeypatch):
    at, uid, _ = analyse(pg, web, monkeypatch)
    choose_both(at)
    click(at, "Confirm & Save")
    assert not at.exception
    assert any(m.startswith("Meal saved: 360.00 kcal") for m in texts(at))
    assert any(m.startswith("Exercise saved: 300.00 kcal burned (estimate, calculated by the database)") for m in texts(at))
    assert counts(pg, uid) == {"meals": 1, "exercises": 1, "staging": 2}
    row = pg.execute("SELECT exercise_id, duration_min, weight_kg_used, calories_burned_kcal FROM integration_exercises WHERE user_id = %s", (uid,)).fetchone()
    assert (row["exercise_id"], float(row["duration_min"]), float(row["weight_kg_used"]), float(row["calories_burned_kcal"])) == (JOGGING, 30.0, 80.0, 300.0)
    assert float(pg.execute("SELECT calories_kcal FROM integration_meals WHERE user_id = %s", (uid,)).fetchone()["calories_kcal"]) == 360.0
    assert "meal_draft" not in at.session_state                                 # the review is closed: a rerun cannot save twice


def test_the_exercise_preview_shows_no_calories_before_saving(pg, web, monkeypatch):
    at, _, _ = analyse(pg, web, monkeypatch)
    choose_both(at)
    exercise_table = [d.value for d in at.dataframe if "Exercise" in d.value.columns][0]
    assert list(exercise_table.columns) == ["Exercise", "Minutes", "MET"]
    assert exercise_table.iloc[0].tolist() == ["Jogging, general, self-selected pace", 30.0, 7.5]
    assert any("estimate" in c.value and "calculated by PostgreSQL" in c.value for c in at.caption)


def test_cancelling_saves_nothing(pg, web, monkeypatch):
    at, uid, _ = analyse(pg, web, monkeypatch)
    choose_both(at)
    click(at, "Cancel")
    assert not at.exception and "meal_draft" not in at.session_state
    assert not [s for s in at.subheader if s.value.startswith("Review")]
    assert counts(pg, uid) == {"meals": 0, "exercises": 0, "staging": 0}


def test_a_failed_exercise_does_not_remove_the_saved_meal_and_can_be_tried_again(pg, web, monkeypatch):
    at, uid, _ = analyse(pg, web, monkeypatch)
    choose_both(at)
    with monkeypatch.context() as patch:
        patch.setattr(db, "save_exercise", lambda *a, **k: ("FAILED", "boom", []))
        click(at, "Confirm & Save")
    assert counts(pg, uid) == {"meals": 1, "exercises": 0, "staging": 1}
    assert any(m.startswith("Meal saved: 360.00 kcal") for m in [s.value for s in at.success])
    assert any(m.startswith("The exercise was not saved") for m in [e.value for e in at.error])
    assert [s.value for s in at.subheader if s.value.startswith("Review")] == ["Review detected exercises"]     # only the failed part stays
    assert at.session_state["exercise_1_0_exercise"] == JOGGING                                                 # the choice is still there
    click(at, "Confirm & Save")
    assert counts(pg, uid) == {"meals": 1, "exercises": 1, "staging": 2}                                       # the meal was not saved twice
    assert any(m.startswith("Exercise saved: 300.00 kcal burned (estimate") for m in [s.value for s in at.success])


def test_an_exception_while_saving_the_exercise_keeps_the_meal_and_says_it_could_not_be_verified(pg, web, monkeypatch):
    at, uid, _ = analyse(pg, web, monkeypatch)
    choose_both(at)
    monkeypatch.setattr(db, "save_exercise", lambda *a, **k: 1 / 0)
    click(at, "Confirm & Save")
    assert not at.exception
    assert counts(pg, uid)["meals"] == 1 and counts(pg, uid)["exercises"] == 0
    assert any("could not be verified" in e.value and "Exercise History" in e.value for e in at.error)
    assert not [s for s in at.subheader if s.value.startswith("Review")]                                      # unknown: no blind retry


def test_a_failed_meal_does_not_remove_the_saved_exercise(pg, web, monkeypatch):
    at, uid, _ = analyse(pg, web, monkeypatch)
    choose_both(at)
    monkeypatch.setattr(db, "save_meal", lambda *a, **k: ("FAILED", "boom", []))
    click(at, "Confirm & Save")
    assert counts(pg, uid) == {"meals": 0, "exercises": 1, "staging": 1}
    assert any(e.value.startswith("The meal was not saved") for e in at.error)
    assert any(s.value.startswith("Exercise saved: 300.00") for s in at.success)
    assert [s.value for s in at.subheader if s.value.startswith("Review")] == ["Review detected foods"]


def test_without_a_weight_the_page_warns_links_to_my_profile_and_saves_nothing(pg, web, monkeypatch):
    at, uid, _ = analyse(pg, web, monkeypatch, weight=False)
    choose_both(at)
    assert any("profile has no weight" in w.value for w in at.warning)
    assert next(b for b in at.button if b.label == "Confirm & Save").disabled
    assert counts(pg, uid) == {"meals": 0, "exercises": 0, "staging": 0}
    click(at, "Open My Profile")
    assert at.sidebar.radio[0].value == "👤 My Profile" and at.title[0].value == "👤 My Profile" and not at.exception


def test_without_a_weight_the_exercise_can_be_skipped_and_the_meal_saved(pg, web, monkeypatch):
    at, uid, _ = analyse(pg, web, monkeypatch, weight=False)
    choose_both(at)
    at.checkbox[1].check().run()                                                  # "Skip this exercise"
    assert not any("profile has no weight" in w.value for w in at.warning)
    click(at, "Confirm & Save")
    assert counts(pg, uid) == {"meals": 1, "exercises": 0, "staging": 1}


def test_an_exercise_without_a_foods_part_is_saved_alone(pg, web, monkeypatch):
    at, uid, _ = analyse(pg, web, monkeypatch, output=([], EXACT[1]), sentence="I jogged 30 minutes")
    assert [s.value for s in at.subheader if s.value.startswith("Review")] == ["Review detected exercises"]
    click(at, "Confirm & Save")
    assert counts(pg, uid) == {"meals": 0, "exercises": 1, "staging": 1}
    assert any(s.value.startswith("Exercise saved: 300.00 kcal burned (estimate") for s in at.success) and not at.error


def test_an_unfinished_exercise_blocks_the_save(pg, web, monkeypatch):
    at, uid, _ = analyse(pg, web, monkeypatch, output=([], [{"exercise_name": "running", "duration_min": 30}]))
    assert next(b for b in at.button if b.label == "Confirm & Save").disabled                                    # no exercise chosen yet
    at.session_state["exercise_1_0_exercise"] = JOGGING
    at.session_state["exercise_1_0_minutes"] = 0.0
    at.run()
    assert next(b for b in at.button if b.label == "Confirm & Save").disabled
    assert any("positive duration" in w.value for w in at.warning)
    at.session_state["exercise_1_0_minutes"] = 45.0
    at.run()
    click(at, "Confirm & Save")
    assert float(pg.execute("SELECT calories_burned_kcal FROM integration_exercises WHERE user_id = %s", (uid,)).fetchone()["calories_burned_kcal"]) == 450.0   # 7.5 x 80 x 0.75


def test_the_saved_exercise_is_in_exercise_history_and_on_the_heart_rate_page(pg, web, monkeypatch):
    """The Heart Rate page remembers its data for 5 minutes: saving an exercise must clear that memory."""
    at, uid, _ = analyse(pg, web, monkeypatch, output=([], EXACT[1]), sentence="I jogged 30 minutes")
    pg.execute("INSERT INTO integration_heart_rate_readings (user_id, ts, bpm, context) VALUES (%s, now(), 70, 'rest')", (uid,))
    pg.commit()
    at.sidebar.radio[0].set_value("❤️ Heart Rate").run()                           # the page is cached now (no sessions yet)
    assert not [d for d in at.dataframe if "Exercise" in d.value.columns]
    at.sidebar.radio[0].set_value("✨ Log Meal and Activity").run()
    at.text_area[0].set_value("I jogged 30 minutes")
    click(at, "Analyse Meal")
    click(at, "Confirm & Save")
    at.sidebar.radio[0].set_value("❤️ Heart Rate").run()
    sessions = [d.value for d in at.dataframe if "Exercise" in d.value.columns]
    assert sessions and sessions[0]["Exercise"].tolist() == ["Jogging, general, self-selected pace"]
    at.sidebar.radio[0].set_value("🏃 Exercise History").run()
    table = at.dataframe[0].value
    assert table["Exercise name"].tolist() == ["Jogging, general, self-selected pace"] and table["Estimated calories burned (kcal)"].tolist() == [300.0]


def test_an_exception_while_saving_the_meal_keeps_the_exercise_and_does_not_retry_blindly(pg, web, monkeypatch):
    at, uid, _ = analyse(pg, web, monkeypatch)
    choose_both(at)
    monkeypatch.setattr(db, "save_meal", lambda *a, **k: 1 / 0)
    click(at, "Confirm & Save")
    assert not at.exception
    assert counts(pg, uid)["meals"] == 0 and counts(pg, uid)["exercises"] == 1
    assert any("could not be verified" in e.value and "Meal History" in e.value for e in at.error)
    assert not [s for s in at.subheader if s.value.startswith("Review")]


def test_the_save_waits_until_both_sections_are_finished(pg, web, monkeypatch):
    """A finished meal must not be saved while an exercise is still unfinished (it would be dropped without a word), and the other way round."""
    at, uid, _ = analyse(pg, web, monkeypatch, output=([{"food_name": "Broccoli, raw", "quantity_g": 100}],
                                                      [{"exercise_name": "running", "duration_min": 30}]))
    assert next(b for b in at.button if b.label == "Confirm & Save").disabled                  # the exercise is not chosen yet
    at.session_state["exercise_1_0_exercise"] = JOGGING
    at.run()
    assert not next(b for b in at.button if b.label == "Confirm & Save").disabled
    at.session_state["meal_1_0_grams"] = 0.0                                                   # now the food is unfinished
    at.run()
    assert next(b for b in at.button if b.label == "Confirm & Save").disabled
    assert counts(pg, uid) == {"meals": 0, "exercises": 0, "staging": 0}


def test_a_duration_with_a_decimal_is_saved_as_typed(pg, web, monkeypatch):
    at, uid, _ = analyse(pg, web, monkeypatch, output=([], EXACT[1]), sentence="I jogged")
    at.session_state["exercise_1_0_minutes"] = 30.5
    at.run()
    click(at, "Confirm & Save")
    row = pg.execute("SELECT duration_min, calories_burned_kcal FROM integration_exercises WHERE user_id = %s", (uid,)).fetchone()
    assert (float(row["duration_min"]), float(row["calories_burned_kcal"])) == (30.5, 305.0)    # 7.5 x 80 x 30.5 / 60


def test_saving_an_exercise_also_clears_the_remembered_comparison(pg, web, monkeypatch):
    """The Coach page remembers the comparison for 5 minutes, and it counts exercise minutes: a new exercise must not leave it stale."""
    from analytics import compare
    calls = []
    monkeypatch.setattr(compare, "compare", lambda conn, user_id, profile, today=None: (calls.append(user_id), compare.CompareReport(
        goal="lose_weight", band=30, first_day=today, last_day=today))[1])
    at, uid, _ = analyse(pg, web, monkeypatch, output=([], EXACT[1]), sentence="I jogged 30 minutes")
    at.sidebar.radio[0].set_value("🧑‍🏫 Coach").run()
    at.sidebar.radio[0].set_value("🧑‍🏫 Coach").run()
    assert calls == [uid]                                                                       # remembered: one call
    at.sidebar.radio[0].set_value("✨ Log Meal and Activity").run()
    at.text_area[0].set_value("I jogged 30 minutes")
    click(at, "Analyse Meal")
    click(at, "Confirm & Save")
    at.sidebar.radio[0].set_value("🧑‍🏫 Coach").run()
    assert calls == [uid, uid]
