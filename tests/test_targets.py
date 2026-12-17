from decimal import Decimal

import pytest

import main
from nutrition import targets
from nutrition.targets import TARGET_LABEL, calorie_target, format_target

# Worked by hand (Mifflin-St Jeor x activity factor + goal adjustment, rounded to the nearest 10):
MALE = {"age": 30, "height_cm": 180, "weight_kg": 80, "sex": "male", "activity_level": "moderate", "goal": "maintain"}
# BMR = 800 + 1125 - 150 + 5 = 1780; x 1.55 = 2759; + 0 -> 2760
FEMALE = {"age": 25, "height_cm": 165, "weight_kg": 60, "sex": "female", "activity_level": "light", "goal": "lose_weight"}
# BMR = 600 + 1031.25 - 125 - 161 = 1345.25; x 1.375 = 1849.72; - 500 = 1349.72 -> 1350
BULK = {"age": 40, "height_cm": 175, "weight_kg": 90, "sex": "male", "activity_level": "active", "goal": "gain_muscle"}
# BMR = 900 + 1093.75 - 200 + 5 = 1798.75; x 1.725 = 3102.84; + 300 = 3402.84 -> 3400


@pytest.mark.parametrize("profile, expected", [(MALE, 2760), (FEMALE, 1350), (BULK, 3400)])
def test_known_profiles(profile, expected):
    assert calorie_target(profile) == expected


def test_database_values_decimal_are_accepted():
    row = {**MALE, "height_cm": Decimal("180.0"), "weight_kg": Decimal("80.0")}   # NUMERIC columns come as Decimal
    assert calorie_target(row) == 2760


def test_rounding_is_half_up_to_the_nearest_ten():
    # BMR = 1307.5 + 1125 - 150 + 5 = 2287.5; x 1.2 = 2745 exactly -> 2750 (Python round() would give 2740)
    row = {"age": 30, "height_cm": 180, "weight_kg": 130.75, "sex": "male", "activity_level": "sedentary", "goal": "maintain"}
    assert calorie_target(row) == 2750


@pytest.mark.parametrize("missing", ["age", "height_cm", "weight_kg", "sex", "activity_level", "goal"])
def test_any_missing_value_gives_none(missing):
    assert calorie_target({**MALE, missing: None}) is None
    assert calorie_target({k: v for k, v in MALE.items() if k != missing}) is None


@pytest.mark.parametrize("bad", [
    {"age": 0}, {"age": -5}, {"weight_kg": 0}, {"height_cm": "tall"}, {"weight_kg": True},
    {"sex": "other"}, {"activity_level": "extreme"}, {"goal": "bulk"}, {"age": float("nan")},
])
def test_invalid_values_give_none_and_never_crash(bad):
    assert calorie_target({**MALE, **bad}) is None


@pytest.mark.parametrize("profile", [None, {}, [], "profile", 42])
def test_missing_profile_gives_none(profile):
    assert calorie_target(profile) is None


def test_target_is_never_shown_without_the_label():
    line = format_target(MALE)
    assert "2760 kcal" in line and TARGET_LABEL in line
    assert format_target({**MALE, "age": None}) is None


# ---- /profile asks for sex (the last answer is the target weight of T29: Enter skips it)
def run_profile(monkeypatch, answers, profile, saved):
    out, it = [], iter(answers)
    monkeypatch.setattr(main, "ask", lambda p: next(it))
    monkeypatch.setattr(main, "say", lambda t="": out.append(str(t)))
    monkeypatch.setattr(main.db, "get_profile", lambda conn, uid: {**profile, **saved})
    monkeypatch.setattr(main.db, "update_profile", lambda conn, uid, **fields: saved.update(fields))
    main.update_profile(None, 1)
    return out


def empty_profile(**extra):
    return {"age": None, "height_cm": None, "weight_kg": None, "activity_level": None, "goal": None, "sex": None, **extra}


def test_profile_asks_for_sex_and_saves_it(monkeypatch):
    saved = {}
    out = run_profile(monkeypatch, ["30", "180", "80", "3", "Male", ""], empty_profile(goal="maintain"), saved)
    assert saved["sex"] == "male"
    assert out[-1] == f"Daily calorie target: 2760 kcal ({TARGET_LABEL})"


def test_enter_skips_sex_and_shows_no_target(monkeypatch):
    saved = {}
    out = run_profile(monkeypatch, ["30", "180", "80", "3", "", ""], empty_profile(goal="maintain"), saved)
    assert saved["sex"] is None
    assert not any("target" in line.lower() for line in out)


def test_invalid_sex_is_asked_again_and_enter_keeps_the_current_value(monkeypatch):
    saved = {}
    out = run_profile(monkeypatch, ["", "", "", "", "x", "f", ""], empty_profile(), saved)
    assert saved["sex"] == "female" and any("male or female" in line for line in out)
    saved = {}
    run_profile(monkeypatch, ["", "", "", "", "", ""], empty_profile(sex="female"), saved)
    assert saved["sex"] == "female"
