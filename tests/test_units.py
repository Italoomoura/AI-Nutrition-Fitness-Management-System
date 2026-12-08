import json
from decimal import Decimal

import pytest

import main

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


# ---- AI output validation

def test_extract_with_fake_llm_and_empty_list():
    assert assistant.extract_foods("hello", llm=lambda t: "[]") == []


def test_extract_multiple_foods_with_quantities():
    fake_response = (
        '[{"food_name": "rice", "quantity_g": 100},'
        '{"food_name": "beef", "quantity_g": 150}]'
    )

    result = assistant.extract_foods(
        "I ate 100 g of rice and 150 g of beef.",
        llm=lambda text: fake_response
    )

    assert result == [
        {"food_name": "rice", "quantity_g": 100},
        {"food_name": "beef", "quantity_g": 150}
    ]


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
        {"food_name": "rice", "quantity_g": 100}
    ]

    messages = []
    prompts = []

    def fake_ask(prompt):
        prompts.append(prompt)
        return next(answers)

    answers = iter(["250", "2"])

    out = assistant.resolve_items(
        items,
        FOODS,
        fake_ask,
        lambda text: messages.append(text)
    )

    assert [(i["food_id"], i["quantity_g"]) for i in out] == [
        ("1", 150),
        ("6", 250.0),
        ("4", 100)
    ]

    assert any("matches several foods" in m for m in messages)
    assert any("1." in m for m in messages)
    assert any("2." in m for m in messages)
    assert any("Type the number" in p for p in prompts)


def test_flow_not_found_then_skip_and_retry():
    items = [
        {"food_name": "pizza", "quantity_g": 100},
        {"food_name": "pizza", "quantity_g": 50}
    ]

    messages = []
    prompts = []
    answers = iter(["", "banana"])

    def fake_ask(prompt):
        prompts.append(prompt)
        return next(answers)

    out = assistant.resolve_items(
        items,
        FOODS,
        fake_ask,
        lambda text: messages.append(text)
    )

    assert [i["food_name"] for i in out] == ["Banana"]
    assert any("could not find" in m for m in messages)
    assert any("another name" in p for p in prompts)


def test_flow_invalid_number_is_asked_again():
    items = [{"food_name": "banana", "quantity_g": None}]
    out = assistant.resolve_items(items, FOODS, scripted(["abc", "-3", "80"]), lambda t: None)
    assert out[0]["quantity_g"] == 80


def test_missing_quantity_prompts_user():
    items = [{"food_name": "banana", "quantity_g": None}]

    answers = iter(["150"])
    prompts = []

    def fake_ask(prompt):
        prompts.append(prompt)
        return next(answers)

    result = assistant.resolve_items(
        items,
        FOODS,
        fake_ask,
        lambda text: None
    )

    assert len(prompts) > 0
    assert result[0]["food_name"] == "Banana"
    assert result[0]["quantity_g"] == 150

def test_cereal_without_quantity_asks_for_grams():
    fake_response = '[{"food_name": "cereal", "quantity_g": null}]'

    extracted = assistant.extract_foods(
        "I had a bowl of cereal.",
        llm=lambda text: fake_response
    )

    # The AI must not invent a quantity.
    assert extracted == [
        {"food_name": "cereal", "quantity_g": None}
    ]

    # Use a temporary food record because cereal is absent
    # from the sample dataset.
    cereal = dict(FOODS[0])
    cereal["food_id"] = "999"
    cereal["food_name"] = "Cereal"

    temporary_foods = FOODS + [cereal]

    answers = iter(["100"])
    prompts = []

    def fake_ask(prompt):
        prompts.append(prompt)
        return next(answers)

    resolved = assistant.resolve_items(
        extracted,
        temporary_foods,
        fake_ask,
        lambda text: None
    )

    assert len(prompts) > 0
    assert resolved[0]["food_name"] == "Cereal"
    assert resolved[0]["quantity_g"] == 100


# ---- passwords
def test_password_hash():
    stored = hash_password("secret-pass")
    assert "secret-pass" not in stored and verify_password("secret-pass", stored)
    assert not verify_password("other", stored) and not verify_password("x", "broken")


def test_command_before_login_does_not_show_user_data(monkeypatch):
    output = []

    class FakeConnection:
        def close(self):
            pass

    answers = iter(["/history", "3"])

    monkeypatch.setattr(main.db, "connect", lambda: FakeConnection())
    monkeypatch.setattr(main, "ask", lambda prompt: next(answers))
    monkeypatch.setattr(main, "say", lambda text="": output.append(str(text)))

    main.main()

    assert not any("meal entries" in message.lower() for message in output)
    assert not any("calories" in message.lower() for message in output)
    assert any("Please choose 1, 2 or 3." in message for message in output)


def test_dashboard_failure_warns_without_affecting_saved_data(monkeypatch):
    messages = []

    class FakeDB:
        def get_entries_for_dashboard(self, conn, user_id):
            return [{"food_name": "Banana", "calories_kcal": 133.5}]

    def fail_dashboard(entries, username):
        raise OSError("Disk unavailable")

    monkeypatch.setattr(main.db, "get_entries_for_dashboard",
                        FakeDB().get_entries_for_dashboard)
    monkeypatch.setattr(main.dashboard, "write_dashboard", fail_dashboard)
    monkeypatch.setattr(main, "say", lambda text="": messages.append(str(text)))

    main.refresh_dashboard(None, 1, "tester")

    assert any("Warning" in message for message in messages)
    assert any("Your data is safe" in message for message in messages)


def test_unrelated_message_does_not_save_anything(monkeypatch):
    messages = []
    save_calls = []

    def fake_save_meal(*args, **kwargs):
        save_calls.append(args)
        return "PROCESSED", None, []

    monkeypatch.setattr(main.db, "save_meal", fake_save_meal)
    monkeypatch.setattr(
        main,
        "say",
        lambda text="": messages.append(str(text))
    )

    main.record_meal(
        None,
        1,
        "tester",
        FOODS,
        "What is the weather today?",
        llm=lambda text: "[]"
    )

    assert save_calls == []
    assert any("food" in message.lower() for message in messages)

def test_record_meal_save_failure_does_not_refresh_dashboard(monkeypatch):
    messages = []
    dashboard_calls = []

    monkeypatch.setattr(
        main.assistant,
        "extract_foods",
        lambda text, llm: [{"food_name": "rice", "quantity_g": 100}]
    )

    monkeypatch.setattr(
        main.assistant,
        "resolve_items",
        lambda items, foods, ask, say: [
            {"food_name": "Rice", "quantity_g": 100}
        ]
    )

    monkeypatch.setattr(main, "ask", lambda prompt: "y")
    monkeypatch.setattr(main, "say", lambda text="": messages.append(text))

    monkeypatch.setattr(
        main.db,
        "save_meal",
        lambda *args: ("FAILED", "Database unavailable", [])
    )

    monkeypatch.setattr(
        main,
        "refresh_dashboard",
        lambda *args: dashboard_calls.append(args)
    )

    main.record_meal(
        None, 1, "tester", FOODS, "I ate 100g of rice"
    )

    assert any("could not be saved" in message for message in messages)
    assert dashboard_calls == []


def test_record_meal_assistant_error_does_not_save_or_refresh_dashboard(monkeypatch):
    messages = []
    save_calls = []
    dashboard_calls = []

    def raise_assistant_error(text, llm):
        raise assistant.AssistantError("AI service unavailable")

    monkeypatch.setattr(
        main.assistant, "extract_foods", raise_assistant_error
    )
    monkeypatch.setattr(
        main.db, "save_meal", lambda *args: save_calls.append(args)
    )
    monkeypatch.setattr(
        main, "refresh_dashboard",
        lambda *args: dashboard_calls.append(args)
    )
    monkeypatch.setattr(
        main, "say", lambda text="": messages.append(text)
    )

    main.record_meal(
        None, 1, "tester", FOODS, "I ate 100g of rice"
    )

    assert any("AI service unavailable" in message for message in messages)
    assert save_calls == []
    assert dashboard_calls == []
