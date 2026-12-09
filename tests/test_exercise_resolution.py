import csv

import pytest

from assistant import assistant
from database.db import EXERCISE_CSV
from nutrition.etl import match_exercise

with open(EXERCISE_CSV, newline="", encoding="utf-8-sig") as _file:
    EXERCISES = [{**row, "exercise_id": int(row["exercise_id"])} for row in csv.DictReader(_file)]

ONE_SWIM = [
    {"exercise_id": 1, "exercise_name": "Swimming, freestyle, moderate effort"},
    {"exercise_id": 2, "exercise_name": "Yoga, Hatha"},
]


class Script:
    """Fake ask/say: answers in order, remembers every prompt and message."""

    def __init__(self, answers=()):
        self.answers, self.prompts, self.messages = iter(answers), [], []

    def ask(self, prompt):
        self.prompts.append(prompt)
        return next(self.answers)

    def say(self, text):
        self.messages.append(text)


def run(items, exercises, answers=()):
    script = Script(answers)
    return assistant.resolve_exercises(items, exercises, script.ask, script.say), script


# ---- matching
def test_match_exercise_one_several_and_none():
    assert [r["exercise_id"] for r in match_exercise("swimming", ONE_SWIM)] == [1]
    assert len(match_exercise("running", EXERCISES)) > 1
    assert match_exercise("rock climbing", EXERCISES) == []
    assert match_exercise("", EXERCISES) == []


def test_every_exercise_can_be_found_by_its_own_name():
    for row in EXERCISES:
        assert row in match_exercise(row["exercise_name"], EXERCISES)


# ---- the four outcomes
def test_single_match_resolves_without_questions():
    out, script = run([{"exercise_name": "swimming", "duration_min": 30}], ONE_SWIM)
    assert out == [{"exercise_id": 1, "exercise_name": "Swimming, freestyle, moderate effort", "duration_min": 30}]
    assert script.prompts == [] and script.messages == []


def test_ambiguous_name_shows_a_numbered_list_and_the_choice_is_used():
    out, script = run([{"exercise_name": "running", "duration_min": 20}], EXERCISES, ["2"])
    shown = [m for m in script.messages if m.startswith("  ")]
    assert any("matches several exercises" in m for m in script.messages)
    assert shown[0].startswith("  1. ") and shown[1].startswith("  2. ")
    assert len(out) == 1 and out[0]["exercise_name"] == shown[1][5:]
    assert "Type the number" in script.prompts[0]


def test_invalid_choice_is_asked_again_and_enter_skips_the_item():
    out, script = run([{"exercise_name": "running", "duration_min": 20}], EXERCISES, ["9999", "abc", ""])
    assert out == [] and script.messages.count("Invalid choice.") == 2


def test_not_found_can_be_retyped_or_skipped():
    items = [{"exercise_name": "rock climbing", "duration_min": 10}, {"exercise_name": "curling", "duration_min": 5}]
    out, script = run(items, EXERCISES, ["yoga hatha", ""])
    assert [o["exercise_name"] for o in out] == ["Yoga, Hatha"]
    assert any('could not find "rock climbing" in the exercise table' in m for m in script.messages)
    assert any("skip this exercise" in p for p in script.prompts)


def test_missing_duration_is_asked_and_the_answer_is_used():
    out, script = run([{"exercise_name": "yoga hatha", "duration_min": None}], EXERCISES, ["45"])
    assert out[0]["duration_min"] == 45.0 and "How many minutes" in script.prompts[0]


@pytest.mark.parametrize("bad", ["abc", "-3", "0", "1441", "9999"])
def test_invalid_duration_is_asked_again(bad):
    out, script = run([{"exercise_name": "yoga hatha", "duration_min": None}], EXERCISES, [bad, "30"])
    assert out[0]["duration_min"] == 30.0 and len(script.prompts) == 2
    assert any("minutes" in m for m in script.messages)


def test_enter_skips_the_item_when_the_duration_is_missing():
    items = [{"exercise_name": "yoga hatha", "duration_min": None}, {"exercise_name": "yoga power", "duration_min": 20}]
    out, _ = run(items, EXERCISES, [""])
    assert [o["exercise_name"] for o in out] == ["Yoga, Power"]


def test_comma_decimal_and_skip_word_work():
    out, _ = run([{"exercise_name": "yoga hatha", "duration_min": None}], EXERCISES, ["7,5"])
    assert out[0]["duration_min"] == 7.5
    out, _ = run([{"exercise_name": "yoga hatha", "duration_min": None}], EXERCISES, ["skip"])
    assert out == []


def test_empty_list_needs_no_questions():
    assert run([], EXERCISES)[0] == []