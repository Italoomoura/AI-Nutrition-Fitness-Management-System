import json
from decimal import Decimal

import pytest

from assistant import assistant
from database.db import hash_password, verify_password
from nutrition.etl import calculate_nutrients, load_food_dataset, match_food
from tests.conftest import SAMPLE

FOODS = load_food_dataset(SAMPLE)


# ---- food matching (the four outcomes of the prototype)
def test_match_single_by_tokens():
    matches = match_food("chicken drumstick meat", FOODS)
    assert [r["food_id"] for r in matches] == ["54"]


def test_match_exact_and_plural():
    assert [r["food_name"] for r in match_food("banana", FOODS)] == ["Banana"]
    assert len(match_food("apples", FOODS)) == 1


def test_match_ambiguous():
    assert len(match_food("rice", FOODS)) == 2

    matches = match_food("chicken drumstick", FOODS)
    assert {r["food_id"] for r in matches} == {"53", "54"}


def test_match_not_found_and_empty():
    assert match_food("pizza", FOODS) == []
    assert match_food("   ", FOODS) == []


def test_every_dataset_food_can_be_found_by_its_own_name():
    for row in FOODS:
        assert row in match_food(row["food_name"], FOODS)


def test_reference_calculation():
    banana = FOODS[0]
    result = calculate_nutrients(banana, 150)
    assert result["calories_kcal"] == Decimal("133.50")
    with pytest.raises(ValueError):
        calculate_nutrients(banana, -1)


# ---- AI output validation
def test_parse_valid_and_fenced_json():
    raw = '```json\n[{"food_name": "rice", "quantity_g": 100}, {"food_name": "beef", "quantity_g": null}]\n```'
    assert assistant.parse_items(raw) == [{"food_name": "rice", "quantity_g": 100}, {"food_name": "beef", "quantity_g": None}]


@pytest.mark.parametrize("raw", ["not json", '{"food_name": "x"}', '[{"quantity_g": 5}]', '[{"food_name": "x", "quantity_g": "5"}]'])
def test_parse_rejects_bad_output(raw):
    with pytest.raises(assistant.AssistantError):
        assistant.parse_items(raw)


def test_parse_impossible_quantity_becomes_null():
    assert assistant.parse_items('[{"food_name": "x", "quantity_g": -5}]')[0]["quantity_g"] is None


def test_extract_with_fake_llm_and_empty_list():
    assert assistant.extract_foods("hello", llm=lambda t: "[]") == []


def test_missing_api_key(monkeypatch):
    monkeypatch.setattr(assistant.config, "GEMINI_API_KEY", "")
    with pytest.raises(assistant.AssistantError):
        assistant.call_gemini("x")


# ---- clarification loop (ambiguous / not found / missing grams)
def scripted(answers):
    it = iter(answers)
    return lambda prompt: next(it)


def test_flow_ready_quantity_and_ambiguous():
    items = [
        {"food_name": "banana", "quantity_g": 150},
        {"food_name": "chicken drumstick", "quantity_g": None},
        {"food_name": "rice", "quantity_g": 100},
    ]

    out = assistant.resolve_items(
        items,
        FOODS,
        scripted(["2", "250", "2"]),
        lambda t: None,
    )

    assert [
        (i["food_id"], i["quantity_g"]) for i in out
    ] == [
        ("1", 150),
        ("54", 250.0),
        ("62", 100),
    ]


def test_flow_not_found_then_skip_and_retry():
    items = [{"food_name": "pizza", "quantity_g": 100}, {"food_name": "pizza", "quantity_g": 50}]
    out = assistant.resolve_items(items, FOODS, scripted(["", "banana"]), lambda t: None)
    assert [i["food_name"] for i in out] == ["Banana"]


def test_flow_invalid_number_is_asked_again():
    items = [{"food_name": "banana", "quantity_g": None}]
    out = assistant.resolve_items(items, FOODS, scripted(["abc", "-3", "80"]), lambda t: None)
    assert out[0]["quantity_g"] == 80


# ---- passwords
def test_password_hash():
    stored = hash_password("secret-pass")
    assert "secret-pass" not in stored and verify_password("secret-pass", stored)
    assert not verify_password("other", stored) and not verify_password("x", "broken")
