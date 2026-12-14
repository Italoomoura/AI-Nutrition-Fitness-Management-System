"""Tests of prediction/goal_eta.py (T35) and of maintenance_kcal in nutrition/targets.py. No database needed.

The five worked cases (every number is calculated by hand, 7700 kcal per kg, 7 days per week):

 1. lose 80 -> 75 kg, eat 1900, burn 0, use 2400:    balance = 1900 - 2400 - 0 = -500 per day
        kcal to lose = 5 x 7700 = 38500;  per week = 500 x 7 = 3500;  weeks = 38500 / 3500 = 11.0
 2. lose 90 -> 80 kg, eat 2000, burn 300, use 2600:  balance = 2000 - 2600 - 300 = -900 per day
        kcal = 10 x 7700 = 77000;  per week = 900 x 7 = 6300;  weeks = 77000 / 6300 = 12.2222 -> 12.2
 3. gain 70 -> 73 kg, eat 2900, burn 0, use 2500:    balance = +400 per day
        kcal = 3 x 7700 = 23100;  per week = 2800;  weeks = 8.25 -> 8.3 (rounded half up; Python's round() would give 8.2)
 4. lose 90.4 -> 80 kg, eat 2390, burn 0, use 2500:  balance = -110 per day
        kcal = 10.4 x 7700 = 80080;  per week = 770;  weeks = 104.0 exactly = the maximum (still allowed)
        and 90.4 -> 79.9 kg: 10.5 x 7700 = 80850 / 770 = 105.0 weeks -> too long, no number
 5. lose 70 -> 68 kg, eat 1100, burn 0, use 2000:    balance = -900 per day
        kcal = 2 x 7700 = 15400;  per week = 6300;  weeks = 2.4444 -> 2.4, with the "very low" warning (1100 < 1200)
"""
from decimal import Decimal, ROUND_HALF_UP

import pytest

from nutrition import targets
from nutrition.targets import calorie_target, maintenance_kcal
from prediction import goal_eta
from prediction.goal_eta import (LABEL, LOW_INTAKE_WARNING, MAX_WEEKS, format_goal_eta, goal_eta_for_profile,
                                 weeks_to_goal)

# Same profiles as tests/test_targets.py (maintenance worked by hand: BMR x activity factor)
MALE = {"age": 30, "height_cm": 180, "weight_kg": 80, "sex": "male", "activity_level": "moderate", "goal": "maintain"}
# BMR = 800 + 1125 - 150 + 5 = 1780; x 1.55 = 2759.00
FEMALE = {"age": 25, "height_cm": 165, "weight_kg": 60, "sex": "female", "activity_level": "light", "goal": "lose_weight"}
# BMR = 600 + 1031.25 - 125 - 161 = 1345.25; x 1.375 = 1849.71875
BULK = {"age": 40, "height_cm": 175, "weight_kg": 90, "sex": "male", "activity_level": "active", "goal": "gain_muscle"}
# BMR = 900 + 1093.75 - 200 + 5 = 1798.75; x 1.725 = 3102.84375


# ---- the five worked cases
@pytest.mark.parametrize("current, target, intake, burned, use, expected, balance", [
    (80, 75, 1900, 0, 2400, 11.0, -500),         # case 1
    (90, 80, 2000, 300, 2600, 12.2, -900),       # case 2
    (70, 73, 2900, 0, 2500, 8.3, 400),           # case 3 (half up)
    (90.4, 80, 2390, 0, 2500, 104.0, -110),      # case 4: exactly the maximum
    (70, 68, 1100, 0, 2000, 2.4, -900),          # case 5
])
def test_worked_cases(current, target, intake, burned, use, expected, balance):
    result = weeks_to_goal(current, target, intake, burned, use)
    assert result.weeks == expected
    assert result.reason is None
    assert result.daily_balance_kcal == balance
    assert result.label == "general estimate, not medical advice"


def test_one_hundred_five_weeks_is_too_long():
    result = weeks_to_goal(90.4, 79.9, 2390, 0, 2500)      # 105.0 weeks by hand
    assert result.weeks is None
    assert str(MAX_WEEKS) in result.reason and "more than" in result.reason


def test_the_maximum_is_two_years():
    assert MAX_WEEKS == 104


def test_database_decimals_are_accepted():
    result = weeks_to_goal(Decimal("80.0"), Decimal("75.00"), 1900, Decimal("0"), Decimal("2400.00"))   # NUMERIC columns
    assert result.weeks == 11.0


def test_a_tiny_difference_is_never_shown_as_zero_weeks():
    # 0.01 kg x 7700 = 77 kcal; deficit 1000 per day -> 0.011 weeks -> shown as 0.1, never 0.0 (0.0 means "already there")
    assert weeks_to_goal(70.01, 70, 1500, 0, 2500).weeks == 0.1


# ---- goals that cannot be reached
@pytest.mark.parametrize("current, target, intake, burned, use, words", [
    (80, 75, 2600, 0, 2400, "eat less"),             # losing weight while eating above the daily use
    (80, 75, 2400, 0, 2400, "does not change"),      # balance exactly 0
    (70, 73, 2300, 0, 2500, "eat more"),             # gaining weight while eating below the daily use
])
def test_impossible_goals_have_no_number_and_a_clear_reason(current, target, intake, burned, use, words):
    result = weeks_to_goal(current, target, intake, burned, use)
    assert result.weeks is None
    assert words in result.reason


def test_exercise_can_turn_a_surplus_into_a_deficit():
    # 2500 - 2400 - 200 = -100 per day; 5 kg = 38500 kcal; 700 per week -> 55.0 weeks
    assert weeks_to_goal(80, 75, 2500, 200, 2400).weeks == 55.0


def test_already_at_the_target_is_zero_weeks():
    result = weeks_to_goal(75, 75, 1900, 0, 2400)
    assert result.weeks == 0.0 and result.reason is None
    assert "already" in format_goal_eta(result)


# ---- warning below 1200 kcal
@pytest.mark.parametrize("intake, warned", [(1199, True), (1100, True), (1200, False), (1201, False), (2400, False)])
def test_low_intake_warning(intake, warned):
    result = weeks_to_goal(80, 75, intake, 0, 2400)
    assert (result.warning == LOW_INTAKE_WARNING) is warned
    assert (result.warning is None) is (not warned)


def test_low_intake_warning_text_and_it_stays_when_there_is_no_number():
    result = weeks_to_goal(60, 80, 1000, 0, 2400)        # also an impossible goal (gain while eating 1000)
    assert result.weeks is None
    assert "very low, talk to a professional" in result.warning
    assert "very low, talk to a professional" in format_goal_eta(result)


# ---- the label is always there
@pytest.mark.parametrize("args", [
    (80, 75, 1900, 0, 2400),        # a number
    (75, 75, 1900, 0, 2400),        # already there
    (80, 75, 2600, 0, 2400),        # impossible
    (None, 75, 1900, 0, 2400),      # missing data
    (80, 75, 1000, 0, 2400),        # low intake
])
def test_every_result_carries_the_label(args):
    result = weeks_to_goal(*args)
    assert result.label == LABEL == targets.TARGET_LABEL
    assert format_goal_eta(result).endswith("(general estimate, not medical advice)")


def test_text_with_a_number():
    text = format_goal_eta(weeks_to_goal(80, 75, 1900, 0, 2400))
    assert text == "About 11 weeks to reach your target weight if you keep this intake. (general estimate, not medical advice)"


# ---- missing or invalid data never crashes
@pytest.mark.parametrize("index", range(5))
def test_any_missing_input_gives_none_and_a_reason(index):
    args = [80, 75, 1900, 0, 2400]
    args[index] = None
    result = weeks_to_goal(*args)
    if index == 3:                      # no logged exercise = 0 burned: this is allowed
        assert result.weeks == 11.0
    else:
        assert result.weeks is None
        assert result.reason.startswith("Missing or not valid")


@pytest.mark.parametrize("bad", [0, -5, "heavy", True, float("nan"), float("inf"), [], {}])
@pytest.mark.parametrize("index", [0, 1, 2, 4])
def test_invalid_numbers_give_none_and_never_crash(index, bad):
    args = [80, 75, 1900, 0, 2400]
    args[index] = bad
    result = weeks_to_goal(*args)
    assert result.weeks is None and result.reason


@pytest.mark.parametrize("bad", [-1, "x", True, float("nan")])
def test_invalid_burned_calories_give_none(bad):
    assert weeks_to_goal(80, 75, 1900, bad, 2400).weeks is None


# ---- with a profile (the daily use comes from maintenance_kcal)
def test_profile_case_by_hand():
    # MALE maintenance 2759.00; eat 2259 -> balance -500; 80 -> 75 kg: 38500 / 3500 = 11.0
    result = goal_eta_for_profile({**MALE, "target_weight_kg": 75}, 2259)
    assert result.weeks == 11.0 and result.daily_balance_kcal == -500


def test_profile_with_exercise_by_hand():
    # MALE maintenance 2759.00; eat 2259, burn 250 -> balance -750; 38500 / 5250 = 7.3333 -> 7.3
    assert goal_eta_for_profile({**MALE, "target_weight_kg": 75}, 2259, 250).weeks == 7.3


@pytest.mark.parametrize("profile", [None, {}, [], "profile", 42, {**MALE, "age": None}, {**MALE, "sex": "other"},
                                     {**MALE, "weight_kg": "x"}, {**MALE, "target_weight_kg": None}, MALE])
def test_missing_profile_data_gives_none_and_a_reason(profile):
    # MALE has no target_weight_kg either, so it is in this list too
    result = goal_eta_for_profile(profile, 2000)
    assert result.weeks is None and result.reason
    assert result.label == LABEL


def test_the_goal_is_not_needed_for_the_estimate():
    result = goal_eta_for_profile({**MALE, "goal": None, "target_weight_kg": 75}, 2259)
    assert result.weeks == 11.0


# ---- maintenance_kcal (split out of calorie_target)
def test_maintenance_by_hand():
    assert maintenance_kcal(MALE) == Decimal("2759.00")
    assert maintenance_kcal(FEMALE) == Decimal("1849.71875")
    assert maintenance_kcal(BULK) == Decimal("3102.84375")


@pytest.mark.parametrize("profile, adjustment", [(MALE, 0), (FEMALE, -500), (BULK, 300)])
def test_calorie_target_is_maintenance_plus_the_goal_adjustment(profile, adjustment):
    expected = int(((maintenance_kcal(profile) + adjustment) / 10).quantize(Decimal("1"), rounding=ROUND_HALF_UP)) * 10
    assert calorie_target(profile) == expected


@pytest.mark.parametrize("missing", ["age", "height_cm", "weight_kg", "sex", "activity_level"])
def test_maintenance_needs_the_profile_values_but_not_the_goal(missing):
    assert maintenance_kcal({**MALE, missing: None}) is None
    assert maintenance_kcal({**MALE, "goal": None}) == Decimal("2759.00")


@pytest.mark.parametrize("profile", [None, {}, [], "profile", 42, {**MALE, "age": 0}, {**MALE, "weight_kg": True},
                                     {**MALE, "activity_level": "extreme"}, {**MALE, "age": float("nan")}])
def test_maintenance_never_crashes(profile):
    assert maintenance_kcal(profile) is None


def test_calorie_target_still_needs_the_goal():
    assert calorie_target({**MALE, "goal": None}) is None
    assert calorie_target({**MALE, "goal": ["x"]}) is None      # unhashable value


def test_maintenance_is_none_when_it_is_not_above_zero():
    # BMR = 100 + 62.5 - 300 + 5 = -132.5; x 1.2 = -159: not a usable daily use
    odd = {"age": 60, "height_cm": 10, "weight_kg": 10, "sex": "male", "activity_level": "sedentary", "goal": "gain_muscle"}
    assert maintenance_kcal(odd) is None
    assert goal_eta_for_profile({**odd, "target_weight_kg": 12}, 2000).weeks is None
    # calorie_target keeps its T25 behaviour: -159 + 300 = 141 -> 140 (the sign is checked on the target, not on the maintenance)
    assert calorie_target(odd) == 140
