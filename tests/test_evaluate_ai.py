"""The evaluator itself is tested offline (no Gemini): it must follow the current AI contract."""
import json

import pytest

from assistant import assistant
from tests import evaluate_ai as ev

FOOD = {"foods": [{"food_name": "rice", "quantity_g": 100}], "exercises": []}


def test_schema_accepts_the_current_contract_and_rejects_the_old_list():
    assert ev.schema_is_valid(json.dumps(FOOD))
    assert ev.schema_is_valid(json.dumps({"foods": [], "exercises": [{"exercise_name": "yoga", "duration_min": None}]}))
    assert not ev.schema_is_valid(json.dumps(FOOD["foods"]))                    # old format: a bare list
    assert not ev.schema_is_valid("[]")


@pytest.mark.parametrize("bad", [
    {"foods": []},                                                              # missing list
    {"foods": [], "exercises": [], "calories": 5},                              # extra key
    {"foods": [{"food_name": "rice", "quantity_g": "100"}], "exercises": []},   # text instead of number
    {"foods": [{"food_name": "rice", "quantity_g": True}], "exercises": []},
    {"foods": [{"food_name": "rice"}], "exercises": []},
    {"foods": [], "exercises": [{"exercise_name": "yoga", "duration_min": 30, "met": 3}]},
])
def test_schema_rejects_wrong_structures(bad):
    assert not ev.schema_is_valid(json.dumps(bad))
    assert not ev.schema_is_valid("not json")


def run_match(case, raw):
    foods, exercises = assistant.parse_items(json.dumps(raw))      # same parser as the application
    return ev.case_matches(case, foods, exercises)


def test_matching_works_with_the_tuple_returned_by_parse_items():
    assert run_match({"expected_output": FOOD["foods"]}, FOOD)
    assert run_match({"expected_output": []}, {"foods": [], "exercises": []})


def test_names_plurals_order_and_tolerance():
    case = {"expected_output": [{"food_name": "egg", "quantity_g": None}, {"food_name": "chicken", "quantity_g": 226.796}]}
    answer = {"foods": [{"food_name": "Chicken", "quantity_g": 227}, {"food_name": "eggs", "quantity_g": None}], "exercises": []}
    assert run_match(case, answer)                                  # 227 is within 1 % of 226.796
    answer["foods"][0]["quantity_g"] = 240
    assert not run_match(case, answer)


def test_null_and_number_are_different():
    case = {"expected_output": [{"food_name": "rice", "quantity_g": None}]}
    assert not run_match(case, FOOD)


def test_unexpected_exercises_fail_a_food_only_case_and_expected_ones_must_match():
    with_exercise = {"foods": [], "exercises": [{"exercise_name": "running", "duration_min": 30}]}
    assert not run_match({"expected_output": []}, with_exercise)
    case = {"expected_output": [], "expected_exercises": [{"exercise_name": "running", "duration_min": 30}]}
    assert run_match(case, with_exercise)
    assert not run_match(case, {"foods": [], "exercises": []})


def test_dataset_files_are_consistent():
    base, edge = ev.load_cases(ev.CASES_FILE), ev.load_cases(ev.EDGE_CASES_FILE)

    ids = [c["test_id"] for c in base + edge]
    user_inputs = [c["user_input"] for c in base + edge]

    assert len(base) == 208 and len(edge) == 10
    assert len(set(ids)) == 218
    assert len(set(user_inputs)) == 218

    vague = [c["user_input"] for c in base if c["category"] == "VAGUE_QUANTITY"]
    assert len({v.split(" of ")[0] if " of " in v else v for v in vague}) > 10

def test_prompt_never_asks_for_a_bare_list():
    assert "return []" not in assistant.SYSTEM_PROMPT
    assert '{"foods": [], "exercises": []}' in assistant.SYSTEM_PROMPT

def test_food_and_exercise_matching_are_independent():
    case = {
        "expected_output": [{"food_name": "rice", "quantity_g": 100}],
        "expected_exercises": [
            {"exercise_name": "running", "duration_min": 30}
        ],
    }

    foods = [{"food_name": "rice", "quantity_g": 100}]
    exercises = [{"exercise_name": "running", "duration_min": 30}]

    assert ev._same_items(case["expected_output"], foods, "food_name", "quantity_g")
    assert ev._same_items(case["expected_exercises"], exercises, "exercise_name", "duration_min")


def test_food_only_case_has_no_expected_exercises():
    case = {"expected_output": [{"food_name": "rice", "quantity_g": 100}]}

    assert ev._same_items(case.get("expected_exercises", []), [], "exercise_name", "duration_min")