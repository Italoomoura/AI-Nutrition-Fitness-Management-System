import json
import uuid
from decimal import Decimal

import main
from analytics import dashboard
from database import db
from nutrition.etl import calculate_burned

BOTH = json.dumps({
    "foods": [{"food_name": "banana", "quantity_g": 150}],
    "exercises": [{"exercise_name": "yoga hatha", "duration_min": 30}],
})
EXERCISE_ONLY = json.dumps({"foods": [], "exercises": [{"exercise_name": "yoga hatha", "duration_min": 30}]})
SENTENCE = "I ate a banana and did yoga for 30 minutes"


def new_user(pg, weight=70):
    name = f"entry_{uuid.uuid4().hex[:8]}"
    uid = db.register_user(pg, name, "password123")
    if weight is not None:
        db.update_profile(pg, uid, weight_kg=weight)
    return uid, name


def record(pg, monkeypatch, tmp_path, uid, name, answers, llm_output=BOTH, sentence=SENTENCE):
    monkeypatch.setattr(dashboard.config, "OUTPUT_DIR", tmp_path)
    out, it, asked = [], iter(answers), []
    monkeypatch.setattr(main, "say", lambda t="": out.append(str(t)))
    monkeypatch.setattr(main, "ask", lambda p: (asked.append(p), next(it))[1])
    refreshed = []
    original = main.refresh_dashboard
    monkeypatch.setattr(main, "refresh_dashboard", lambda *a: (refreshed.append(a), original(*a))[1])
    main.record_entry(pg, uid, name, db.load_foods(pg), db.load_exercises(pg), sentence, llm=lambda t: llm_output)
    return "\n".join(out), asked, refreshed


def staging_count(pg, uid):
    return pg.execute("SELECT count(*) AS n FROM staging_records WHERE user_id = %s", (uid,)).fetchone()["n"]


def test_food_and_exercise_in_one_sentence_save_both_and_refresh_the_dashboard(pg, monkeypatch, tmp_path):
    uid, name = new_user(pg)
    text, asked, refreshed = record(pg, monkeypatch, tmp_path, uid, name, ["y"])
    assert asked == ["Save this? [y/n]: "]                       # one question only
    assert text.index("Meal\n") < text.index("Exercise\n")         # one preview with both parts
    assert "Meal saved." in text and "Exercise saved." in text
    assert "Calories burned (estimate):" in text
    assert len(refreshed) == 1 and (tmp_path / f"dashboard_{name}.png").exists()
    assert len(db.get_history(pg, uid)) == 1 and len(db.get_exercises(pg, uid)) == 1
    met = pg.execute("SELECT met_value FROM integration_exercise_items WHERE exercise_name = 'Yoga, Hatha'").fetchone()["met_value"]
    assert db.get_exercises(pg, uid)[0]["calories_burned_kcal"] == calculate_burned(met, 70, 30)
    assert f"{calculate_burned(met, 70, 30)} kcal" in text


def test_30_min_running_and_100g_rice_save_together(pg, monkeypatch, tmp_path):
    uid, name = new_user(pg, weight=70)

    mixed_output = json.dumps({
        "foods": [
            {
                "food_name": "Rice, white, medium-grain, raw, unenriched",
                "quantity_g": 100
            }
        ],
        "exercises": [
            {
                "exercise_name": "Running, curved treadmill, 3.0-3.9 mph",
                "duration_min": 30
            }
        ]
    })

    text, asked, refreshed = record(
        pg, monkeypatch, tmp_path, uid, name, ["y"],
        llm_output=mixed_output
    )

    meals = db.get_history(pg, uid)
    exercises = db.get_exercises(pg, uid)

    assert asked == ["Save this? [y/n]: "]
    assert "Meal saved." in text
    assert "Exercise saved." in text

    assert len(meals) == 1
    assert len(exercises) == 1

    assert meals[0]["food_name"] == "Rice, white, medium-grain, raw, unenriched"
    assert float(meals[0]["quantity_g"]) == 100

    assert exercises[0]["exercise_name"] == "Running, curved treadmill, 3.0-3.9 mph"
    assert float(exercises[0]["duration_min"]) == 30

    assert len(refreshed) == 1
    assert (tmp_path / f"dashboard_{name}.png").exists()

    met = pg.execute(
        "SELECT met_value FROM integration_exercise_items WHERE exercise_name = %s",
        ("Running, curved treadmill, 3.0-3.9 mph",)
    ).fetchone()["met_value"]

    assert exercises[0]["calories_burned_kcal"] == calculate_burned(met, 70, 30)


def test_answering_n_saves_nothing(pg, monkeypatch, tmp_path):
    uid, name = new_user(pg)
    text, _, refreshed = record(pg, monkeypatch, tmp_path, uid, name, ["n"])
    assert "Nothing was saved" in text and staging_count(pg, uid) == 0 and refreshed == []


def test_cancelling_exercise_and_meal_saves_nothing(pg, monkeypatch, tmp_path):
    uid, name = new_user(pg)

    text, asked, refreshed = record(
        pg, monkeypatch, tmp_path, uid, name, ["cancel"]
    )

    assert "Cancelled. Nothing was saved." in text
    assert asked == ["Save this? [y/n]: "]
    assert staging_count(pg, uid) == 0
    assert db.get_history(pg, uid) == []
    assert db.get_exercises(pg, uid) == []
    assert refreshed == []


def test_exercise_without_profile_weight_asks_for_profile_before_anything(pg, monkeypatch, tmp_path):
    uid, name = new_user(pg, weight=None)
    text, asked, refreshed = record(pg, monkeypatch, tmp_path, uid, name, [])
    assert "/profile" in text and "Nothing was saved" in text
    assert asked == [] and staging_count(pg, uid) == 0 and refreshed == []


def test_meal_only_does_not_need_weight(pg, monkeypatch, tmp_path):
    uid, name = new_user(pg, weight=None)
    food_only = json.dumps({"foods": [{"food_name": "banana", "quantity_g": 100}], "exercises": []})
    text, _, _ = record(pg, monkeypatch, tmp_path, uid, name, ["y"], llm_output=food_only)
    assert "Meal saved." in text and "Exercise" not in text


def test_exercise_only_is_saved(pg, monkeypatch, tmp_path):
    uid, name = new_user(pg)
    text, _, refreshed = record(pg, monkeypatch, tmp_path, uid, name, ["y"], llm_output=EXERCISE_ONLY)
    assert "Exercise saved." in text and "Meal" not in text
    assert len(db.get_exercises(pg, uid)) == 1 and len(refreshed) == 1


def test_failed_exercise_keeps_the_meal_and_says_which_part_failed(pg, monkeypatch, tmp_path):
    uid, name = new_user(pg)
    monkeypatch.setattr(main.assistant, "resolve_exercises", lambda items, exercises, ask, say: [
        {"exercise_id": 999999, "exercise_name": "Unknown", "duration_min": 30}])
    text, _, refreshed = record(pg, monkeypatch, tmp_path, uid, name, ["y"])
    assert "Meal saved." in text and "The exercise could not be saved" in text
    assert "Exercise saved." not in text and "The meal could not be saved" not in text
    assert len(db.get_history(pg, uid)) == 1 and db.get_exercises(pg, uid) == []
    assert len(refreshed) == 1                                      # the meal part was saved


def test_failed_meal_keeps_the_exercise_and_says_which_part_failed(pg, monkeypatch, tmp_path):
    uid, name = new_user(pg)
    monkeypatch.setattr(main.assistant, "resolve_items", lambda items, foods, ask, say: [
        {"food_id": 999999, "food_name": "Unknown", "quantity_g": 100}])
    text, _, _ = record(pg, monkeypatch, tmp_path, uid, name, ["y"])
    assert "The meal could not be saved" in text and "Exercise saved." in text
    assert db.get_history(pg, uid) == [] and len(db.get_exercises(pg, uid)) == 1


def test_history_shows_meals_and_exercises_newest_first_with_labels(pg, monkeypatch, tmp_path):
    uid, name = new_user(pg)
    record(pg, monkeypatch, tmp_path, uid, name, ["y"])               # meal first, exercise right after
    out = []
    monkeypatch.setattr(main, "say", lambda t="": out.append(str(t)))
    main.show_history(pg, uid)
    assert len(out) == 2
    assert "EXERCISE" in out[0] and "kcal burned" in out[0]           # saved last, shown first
    assert "MEAL" in out[1] and "Banana" in out[1].title()


def test_history_is_empty_message(pg, monkeypatch):
    uid, _ = new_user(pg)
    out = []
    monkeypatch.setattr(main, "say", lambda t="": out.append(str(t)))
    main.show_history(pg, uid)
    assert out == ["No entries yet."]