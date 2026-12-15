"""Tests of prediction/forecast.py (T37). Everything uses a fake or a simple regressor: no TabPFN, no weights, no internet.
Only the last section needs a database (TEST_DATABASE_URL).

Worked example of the table (build_table), calculated by hand:
  one man, 30 years, 180 cm, moderate, goal lose weight, target 75 kg. 50 days from 2026-01-01 (day 0 to day 49).
  weight on day d = 80 - 0.02 d (no noise); 2000 kcal eaten every day; 300 kcal burned on day 2 and on day 9.
  First row: last day t = 13 (2026-01-14).
    weight now    = mean of days 7..13 = 80 - 0.02 x 10 = 79.8
    weight later  = mean of days 35..41 = 80 - 0.02 x 38 = 79.24      -> change = -0.56
    avg_kcal = 2000;  avg_burned = (300 + 300) / 14 = 42.857
    maintenance = (10 x 79.8 + 6.25 x 180 - 5 x 30 + 5) x 1.55 = 1778 x 1.55 = 2755.9
  Second row: t = 20 (2026-01-21): weight now 79.66 (day 17), later 79.1 (day 45), change -0.56, avg_burned = 300 / 14 = 21.43.
  There is no third row: t = 27 would need weights up to day 55, and the log ends on day 49.
"""
import contextlib
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from prediction import forecast
from prediction.forecast import (FEATURES, HORIZON_DAYS, MAX_TRAIN_ROWS, LinearRegressor, MeanRegressor, build_table,
                                 evaluate, features_matrix, format_forecast, formula_change_kg, predict_weeks_to_goal,
                                 render_report, sample_rows, split_users, verdict, write_report)

ROOT = Path(__file__).resolve().parent.parent
D0 = date(2026, 1, 1)
PROFILE = {"age": 30, "height_cm": 180, "weight_kg": 80, "sex": "male", "activity_level": "moderate", "goal": "lose_weight",
           "target_weight_kg": 75}                         # maintenance 1780 x 1.55 = 2759 (same as tests/test_goal_eta.py)


def inputs(days=50, eaten_days=None, weight_days=None, profile=None):
    prof = {"user_id": 1, "sex": "male", "age": 30, "height_cm": 180.0, "activity_level": "moderate", "goal": "lose_weight",
            "target_weight_kg": 75.0, **(profile or {})}
    profiles = pd.DataFrame([prof])
    eaten_days = range(days) if eaten_days is None else eaten_days
    weight_days = range(days) if weight_days is None else weight_days
    eaten = pd.DataFrame({"user_id": 1, "day": [D0 + timedelta(days=d) for d in eaten_days], "kcal": 2000.0})
    burned = pd.DataFrame({"user_id": 1, "day": [D0 + timedelta(days=2), D0 + timedelta(days=9)], "kcal": 300.0})
    weights = pd.DataFrame({"user_id": 1, "day": [D0 + timedelta(days=d) for d in weight_days],
                            "kcal": [80 - 0.02 * d for d in weight_days]})
    return profiles, eaten, burned, weights


# ---------------------------------------------------------------- the table
def test_the_table_by_hand():
    table = build_table(*inputs())
    assert len(table) == 2
    first, second = table.iloc[0], table.iloc[1]
    assert first["as_of"] == date(2026, 1, 14) and second["as_of"] == date(2026, 1, 21)
    assert first["weight_kg"] == pytest.approx(79.8) and second["weight_kg"] == pytest.approx(79.66)
    assert first["change_kg"] == pytest.approx(-0.56) and second["change_kg"] == pytest.approx(-0.56)
    assert first["avg_kcal"] == 2000 and second["avg_kcal"] == 2000
    assert first["avg_burned"] == pytest.approx(600 / 14) and second["avg_burned"] == pytest.approx(300 / 14)
    assert first["maintenance_kcal"] == pytest.approx(2755.9)
    assert (first["sex"], first["age"], first["height_cm"], first["target_weight_kg"], first["goal"]) == \
           ("male", 30, 180.0, 75.0, "lose_weight")


def test_the_table_has_the_columns_of_the_card():
    assert FEATURES == ("sex", "age", "height_cm", "weight_kg", "target_weight_kg", "goal", "avg_kcal", "avg_burned")
    table = build_table(*inputs())
    assert all(column in table.columns for column in FEATURES) and "change_kg" in table.columns


def test_a_row_needs_meals_on_at_least_7_of_the_last_14_days():
    assert len(build_table(*inputs(eaten_days=range(7, 14)))) == 2          # exactly 7 days: both windows have them
    assert build_table(*inputs(eaten_days=range(8, 14))).empty              # 6 days: no row


def test_the_average_calories_only_use_the_days_with_meals():
    table = build_table(*inputs(eaten_days=range(7, 14)))                   # 7 days with 2000: the average is 2000, not 1000
    assert table.iloc[0]["avg_kcal"] == 2000


def test_a_row_needs_3_weights_before_and_3_weights_after():
    few_now = [d for d in range(50) if not (7 <= d <= 13) or d in (12, 13)]                 # only 2 weights in days 7..13
    table = build_table(*inputs(weight_days=few_now))
    assert list(table["as_of"]) == [date(2026, 1, 21)]                                      # row 1 is gone, row 2 stays
    few_later = [d for d in range(50) if not (35 <= d <= 41) or d in (36, 37)]              # only 2 weights in days 35..41
    assert list(build_table(*inputs(weight_days=few_later))["as_of"]) == [date(2026, 1, 21)]


def test_no_row_when_the_history_is_too_short():
    assert build_table(*inputs(days=40)).empty          # t = 13 needs weights up to day 41


@pytest.mark.parametrize("change", [{"target_weight_kg": np.nan}, {"sex": "other"}, {"goal": "bulk"}, {"activity_level": None}, {"age": np.nan}])
def test_users_with_an_incomplete_profile_are_left_out(change):
    assert build_table(*inputs(profile=change)).empty


def test_empty_inputs_give_an_empty_table_with_the_columns():
    empty = pd.DataFrame(columns=["user_id", "day", "kcal"])
    table = build_table(inputs()[0].iloc[0:0], empty, empty, empty)
    assert table.empty and list(table.columns) == list(forecast.TABLE_COLUMNS)
    assert build_table(inputs()[0], empty, empty, empty).empty


def test_features_matrix_order_and_codes():
    row = build_table(*inputs()).iloc[[0]]
    matrix = features_matrix(row)
    assert matrix.shape == (1, 8)
    assert list(matrix[0][:3]) == [0, 30, 180] and matrix[0][3] == pytest.approx(79.8)
    assert list(matrix[0][4:6]) == [75, 0] and matrix[0][6] == 2000
    female_gain = features_matrix(pd.DataFrame([{**row.iloc[0].to_dict(), "sex": "female", "goal": "maintain"}]))
    assert female_gain[0][0] == 1 and female_gain[0][5] == 2


# ---------------------------------------------------------------- split and sample
def test_split_by_user_is_disjoint_complete_and_repeatable():
    users = list(range(1, 101))
    train, test = split_users(users, 0.2, seed=3)
    assert len(test) == 20 and len(train) == 80
    assert not set(train) & set(test) and sorted(train + test) == users
    assert (train, test) == split_users(users, 0.2, seed=3)
    assert split_users(users, 0.2, seed=4) != (train, test)


def test_split_always_keeps_one_user_on_each_side():
    train, test = split_users([5, 9], 0.2)
    assert len(train) == 1 and len(test) == 1
    train, test = split_users(range(10), 0.99)
    assert len(train) >= 1 and len(test) == 9
    with pytest.raises(ValueError):
        split_users([1])


def test_sample_rows_keeps_at_most_the_limit_and_only_real_rows():
    table = pd.DataFrame({"user_id": range(100), "x": range(100)})
    assert len(sample_rows(table, 30, seed=1)) == 30
    assert set(sample_rows(table, 30, seed=1)["x"]) <= set(range(100))
    assert sample_rows(table, 30, seed=1).equals(sample_rows(table, 30, seed=1))
    assert sample_rows(table, 100) is table and sample_rows(table, 500) is table
    assert MAX_TRAIN_ROWS == 4000 and forecast.MAX_TEST_ROWS == 2000


# ---------------------------------------------------------------- the formula over 4 weeks
@pytest.mark.parametrize("weight, target, intake, burned, use, expected", [
    (80, 75, 1900, 0, 2400, -1.8182),        # -500 x 28 / 7700 = -1.81818
    (76, 75, 1900, 0, 2400, -1.0),           # the same deficit, but only 1 kg to go: the weight stops at the target
    (70, 73, 2900, 0, 2500, 1.4545),         # +400 x 28 / 7700 = 1.45455
    (70, 71, 2900, 0, 2500, 1.0),            # capped at the target
    (70, 73, 2900, 300, 2500, 0.3636),       # with 300 burned: +100 x 28 / 7700 = 0.36364
    (80, 75, 2600, 0, 2400, 0.7273),         # losing weight but eating above the use: the weight goes UP, no cap
])
def test_formula_change_by_hand(weight, target, intake, burned, use, expected):
    assert float(formula_change_kg(weight, target, intake, burned, use)) == pytest.approx(expected, abs=1e-4)


def test_formula_without_the_calories_burned():
    assert float(formula_change_kg(70, 73, 2900, 300, 2500, with_burned=False)) == pytest.approx(1.4545, abs=1e-4)
    assert HORIZON_DAYS == 28


def test_formula_works_on_whole_columns():
    out = formula_change_kg(np.array([80.0, 70.0]), np.array([75.0, 73.0]), np.array([1900.0, 2900.0]), np.zeros(2),
                            np.array([2400.0, 2500.0]))
    assert out == pytest.approx([-1.8182, 1.4545], abs=1e-4)


# ---------------------------------------------------------------- simple regressors
def test_linear_regressor_recovers_a_line_and_ignores_constant_columns():
    X = np.column_stack([np.arange(20.0), np.ones(20), np.arange(20.0) ** 0.5])
    y = 3 * X[:, 0] + 1
    model = LinearRegressor().fit(X, y)
    assert model.predict(X) == pytest.approx(y, abs=1e-6)
    assert model.predict(np.array([[100.0, 1.0, 10.0]])) == pytest.approx([301.0], abs=1e-3)


def test_mean_regressor():
    assert list(MeanRegressor().fit(np.zeros((3, 2)), [1, 2, 6]).predict(np.zeros((4, 2)))) == [3.0] * 4


# ---------------------------------------------------------------- the backtest
class Spy:
    """A fake regressor: always predicts `value`; remembers what it was given."""
    name = "fake"

    def __init__(self, value=0.5):
        self.value = value

    def fit(self, X, y):
        self.fit_X, self.fit_y = np.asarray(X), np.asarray(y)
        return self

    def predict(self, X):
        self.predict_X = np.asarray(X)
        return np.full(len(X), self.value)


def small_table(users=10, weeks=4):
    """age = user id (so a test can see which users reached fit and predict); change = 0.1 x week number."""
    rows = []
    for user in range(1, users + 1):
        for week in range(weeks):
            rows.append({"user_id": user, "as_of": D0, "sex": "male", "age": user, "height_cm": 180.0, "weight_kg": 80.0,
                         "target_weight_kg": 75.0, "goal": "lose_weight", "avg_kcal": 2000.0, "avg_burned": 0.0,
                         "activity_level": "moderate", "maintenance_kcal": 2400.0, "change_kg": 0.1 * (week + 1)})
    return pd.DataFrame(rows)


def test_the_model_never_sees_the_test_users():
    table, spy = small_table(), Spy()
    result = evaluate(table, spy, seed=1)
    seen_in_training, seen_in_test = set(spy.fit_X[:, 1]), set(spy.predict_X[:, 1])      # column 1 = age = user id
    assert not seen_in_training & seen_in_test
    assert len(seen_in_training) == result.train_users == 8 and len(seen_in_test) == result.test_users == 2
    assert result.users == 10 and result.table_rows == 40 and result.train_rows == 32 and result.test_rows == 8


def test_at_most_the_limits_are_used_for_training_and_testing():
    result_spy = Spy()
    result = evaluate(small_table(users=40, weeks=10), result_spy, max_train=50, max_test=12)
    assert len(result_spy.fit_X) == 50 == result.train_rows and len(result_spy.predict_X) == 12 == result.test_rows


def test_mae_by_hand():
    # every row: weight 80, target 75, intake 2000, use 2400, burned 0 -> formula change = -400 x 28 / 7700 = -1.4545 (not capped)
    # the fake model always says +0.5; the real change is 0.1, 0.2, 0.3 or 0.4 (each week number appears equally often)
    table = small_table(users=10, weeks=4)
    result = evaluate(table, Spy(0.5), seed=0)
    by_name = {row["name"]: row for row in result.results}
    test_changes = np.array(sorted(table[table["user_id"].isin(range(1, 11))]["change_kg"]))      # only the shape is needed
    assert set(by_name) == {"fake", "formula of T35 (with calories burned)", "formula without calories burned",
                            "linear regression", "training mean"}
    real = np.array([0.1, 0.2, 0.3, 0.4] * result.test_users)
    assert by_name["fake"]["mae"] == pytest.approx(np.abs(0.5 - real).mean())             # (0.4+0.3+0.2+0.1)/4 = 0.25
    assert by_name["fake"]["mae"] == pytest.approx(0.25)
    assert by_name["formula of T35 (with calories burned)"]["mae"] == pytest.approx(np.abs(-1.4545454 - real).mean())
    assert by_name["formula of T35 (with calories burned)"]["mae"] == pytest.approx(1.4545454 + 0.25)
    assert by_name["fake"]["bias"] == pytest.approx(0.25)                                 # always +0.5, mean real 0.25
    assert by_name["fake"]["wins"] == 1.0 and by_name["formula of T35 (with calories burned)"]["wins"] is None
    assert result.mean_abs_change == pytest.approx(0.25) and len(test_changes) == 40


def test_the_formula_error_does_not_depend_on_the_model():
    a = evaluate(small_table(), Spy(0.0))
    b = evaluate(small_table(), Spy(9.0))
    name = "formula of T35 (with calories burned)"
    assert next(r for r in a.results if r["name"] == name)["mae"] == next(r for r in b.results if r["name"] == name)["mae"]


def test_a_linear_stand_in_is_not_listed_twice():
    names = [r["name"] for r in evaluate(small_table(), LinearRegressor()).results]
    assert names.count("linear regression") == 1 and "training mean" in names
    assert [r["name"] for r in evaluate(small_table(), MeanRegressor()).results].count("training mean") == 1


def test_per_goal_table():
    table = small_table()
    table.loc[table["user_id"] > 5, "goal"] = "maintain"
    result = evaluate(table, Spy(), seed=0)
    assert {row["goal"] for row in result.per_goal} <= {"lose_weight", "maintain"}
    assert sum(row["rows"] for row in result.per_goal) == result.test_rows


@pytest.mark.parametrize("bad", [pd.DataFrame(columns=list(forecast.TABLE_COLUMNS)), small_table(users=1)])
def test_an_empty_or_one_user_table_is_a_clear_error(bad):
    with pytest.raises(ValueError):
        evaluate(bad, Spy())


# ---------------------------------------------------------------- the verdict and the report
def evaluation(model_mae, formula_mae, other_mae=None, tabpfn=None):
    rows = [{"name": "TabPFN-3", "mae": model_mae, "rmse": model_mae, "bias": 0.0, "wins": 0.5},
            {"name": "formula of T35 (with calories burned)", "mae": formula_mae, "rmse": formula_mae, "bias": -0.4, "wins": None}]
    if other_mae is not None:
        rows.append({"name": "formula without calories burned", "mae": other_mae, "rmse": other_mae, "bias": 0.0, "wins": 0.6})
    return forecast.Evaluation("TabPFN-3", tabpfn, "cpu", 1000, 20000, 800, 200, 4000, 2000, 0, 12.3, 45.6, 0.65, rows,
                               [{"goal": "lose_weight", "rows": 900, "TabPFN-3": 0.4,
                                 "formula of T35 (with calories burned)": 0.5,
                                 "formula without calories burned": 0.3}])


def test_verdict_when_the_model_wins():
    text = verdict(evaluation(0.30, 0.60))
    assert "beats the formula of T35" in text and "0.30 kg against 0.60 kg" in text and "50% lower" in text


def test_verdict_says_so_when_the_formula_wins():
    text = verdict(evaluation(0.70, 0.60))
    assert text.startswith("The formula of T35 wins") and "0.60 kg" in text and "0.70 kg" in text
    assert verdict(evaluation(0.60, 0.60)).startswith("The formula of T35 wins")           # a tie is not a win for the model


def test_verdict_mentions_a_better_reference():
    assert "The lowest error of all is formula without calories burned (0.20 kg)" in verdict(evaluation(0.30, 0.60, 0.20))
    assert "lowest error of all" not in verdict(evaluation(0.30, 0.60, 0.40))


def test_report_has_both_errors_the_version_and_the_synthetic_note():
    text = render_report(evaluation(0.30, 0.60, 0.20, tabpfn="10.4.0"))
    assert "tabpfn 10.4.0" in text and "ModelVersion.V3" in text and "stand-in" not in text
    assert "0.300" in text and "0.600" in text
    assert "synthetic" in text and "partly learns that rule" in text
    assert "general estimate, not medical advice" in text
    assert "800 training users and 200 test users" in text and "no user in both" in text


def test_report_of_a_stand_in_says_so_at_the_top():
    text = render_report(evaluation(0.30, 0.60))
    assert text.split("\n")[2].startswith("> **This report was made with a stand-in regressor, not with TabPFN.**")


def test_write_report_writes_lf_text(tmp_path):
    path = write_report(evaluation(0.3, 0.6), tmp_path / "out.md")
    assert path.read_bytes().startswith(b"# Forecast evaluation") and b"\r" not in path.read_bytes()


# ---------------------------------------------------------------- the forecast for one person
class Rule:
    """A fake regressor that follows the energy rule of the generator: change over 4 weeks = (avg_kcal - 2759) x 28 / 7700."""
    def __init__(self):
        self.rows = []

    def predict(self, X):
        self.rows.append(np.asarray(X)[0].copy())
        return (np.asarray(X)[:, 6] - 2759) * 28 / 7700


def test_weeks_by_hand_with_the_energy_rule():
    # eat 2259: deficit 500 -> -500 x 28 / 7700 = -1.81818 kg per 4 weeks; 5 kg / 1.81818 = 2.75 steps = 11.0 weeks
    result = predict_weeks_to_goal(Rule(), PROFILE, 2259)
    assert result.weeks == 11.0 and result.reason is None and result.formula_weeks == 11.0
    assert result.trajectory[0] == (4, pytest.approx(78.18, abs=0.01)) and result.trajectory[-1] == (11.0, 75.0)
    assert result.label == "general estimate, not medical advice"


def test_what_if_changes_the_answer_and_is_reported():
    base = predict_weeks_to_goal(Rule(), PROFILE, 2259)
    # what if I eat 2459: deficit 300 -> 5 x 7700 / (300 x 7) = 18.33 weeks
    result = predict_weeks_to_goal(Rule(), PROFILE, 2259, what_if={"avg_kcal": 2459})
    assert result.weeks == 18.3 and result.weeks > base.weeks
    assert result.used["avg_kcal"] == 2459 and base.used["avg_kcal"] == 2259
    assert result.formula_weeks == 18.3
    assert predict_weeks_to_goal(Rule(), PROFILE, 2259, what_if={"target_weight_kg": 77}).weeks == pytest.approx(6.6, abs=0.05)
    # 3 kg x 7700 / (500 x 7) = 6.6 weeks


def test_the_regressor_gets_the_features_in_the_documented_order():
    rule = Rule()
    predict_weeks_to_goal(rule, PROFILE, 2259, avg_burned=120, what_if={"target_weight_kg": 77})
    assert list(rule.rows[0]) == [0, 30, 180, 80, 77, 0, 2259, 120]                    # FEATURES order, sex male = 0, goal lose = 0
    assert rule.rows[1][3] == pytest.approx(80 - 1.8181818)                              # the second step starts at the predicted weight


@pytest.mark.parametrize("change, target, expected, last", [
    (-1.0, 75, 20.0, (20.0, 75)),          # 5 kg at 1 kg per 4 weeks = 5 steps = 20 weeks
    (-1.5, 75, 13.3, (13.3, 75)),          # 3.33 steps x 4 = 13.33 weeks
    (0.5, 83, 24.0, (24.0, 83)),           # gaining 3 kg at 0.5 kg per step = 6 steps = 24 weeks
])
def test_weeks_with_a_constant_prediction(change, target, expected, last):
    profile = {**PROFILE, "target_weight_kg": target, "goal": "lose_weight" if change < 0 else "gain_muscle", "weight_kg": 80 if change < 0 else 80}
    profile["weight_kg"] = 80
    if change > 0:
        profile["weight_kg"], profile["target_weight_kg"] = 80, 83
    result = predict_weeks_to_goal(Spy(change), profile, 2200)
    assert result.weeks == expected and result.trajectory[-1] == last


def test_the_maximum_is_104_weeks():
    profile = {**PROFILE, "weight_kg": 80, "target_weight_kg": 54}
    assert predict_weeks_to_goal(Spy(-1.0), profile, 2200).weeks == 104.0              # 26 kg at 1 kg per 4 weeks = exactly 104 weeks
    too_far = predict_weeks_to_goal(Spy(-1.0), {**profile, "target_weight_kg": 53.9}, 2200)
    assert too_far.weeks is None and "more than 104 weeks" in too_far.reason and len(too_far.trajectory) == 26
    slow = predict_weeks_to_goal(Spy(-0.06), PROFILE, 2200)                              # 0.06 kg per step: 83 steps are needed
    assert slow.weeks is None and "more than 104 weeks" in slow.reason


@pytest.mark.parametrize("change, words", [(0.5, "go down"), (0.0, "go down"), (-0.04, "go down")])
def test_a_model_that_does_not_move_the_weight_towards_the_target(change, words):
    result = predict_weeks_to_goal(Spy(change), PROFILE, 2200)
    assert result.weeks is None and words in result.reason and "not reached" in result.reason


def test_the_same_for_gaining_weight():
    profile = {**PROFILE, "goal": "gain_muscle", "target_weight_kg": 85}
    result = predict_weeks_to_goal(Spy(-0.3), profile, 3000)
    assert result.weeks is None and "go up" in result.reason


def test_a_model_that_stalls_later_says_where():
    class Stalls(Spy):
        def predict(self, X):
            return np.array([-1.0 if np.asarray(X)[0][3] > 78 else 0.0])
    result = predict_weeks_to_goal(Stalls(), PROFILE, 2200)
    assert result.weeks is None and "after about 8 weeks, at 78.0 kg" in result.reason and len(result.trajectory) == 2


def test_already_at_the_target_needs_no_model():
    class Never:
        def predict(self, X):
            raise AssertionError("not needed")
    result = predict_weeks_to_goal(Never(), {**PROFILE, "target_weight_kg": 80}, 2200)
    assert result.weeks == 0.0 and result.reason is None
    assert "already at your target" in format_forecast(result)


# ---- missing or invalid data: a clear message, never an exception
@pytest.mark.parametrize("profile, avg_kcal, missing", [
    (None, 2000, "sex"),
    ({}, 2000, "sex"),
    ("profile", 2000, "sex"),
    ({**PROFILE, "target_weight_kg": None}, 2000, "target weight"),
    ({**PROFILE, "weight_kg": None}, 2000, "current weight"),
    ({**PROFILE, "age": 0}, 2000, "age"),
    ({**PROFILE, "height_cm": "tall"}, 2000, "height"),
    ({**PROFILE, "sex": "other"}, 2000, "sex"),
    ({**PROFILE, "goal": "bulk"}, 2000, "goal"),
    ({**PROFILE, "goal": None}, 2000, "goal"),
    (PROFILE, None, "average calories eaten"),
    (PROFILE, 0, "average calories eaten"),
    (PROFILE, -50, "average calories eaten"),
    (PROFILE, float("nan"), "average calories eaten"),
    (PROFILE, True, "average calories eaten"),
])
def test_missing_or_invalid_data_gives_none_and_a_clear_message(profile, avg_kcal, missing):
    class Never:
        def predict(self, X):
            raise AssertionError("must not be called")
    result = predict_weeks_to_goal(Never(), profile, avg_kcal)
    assert result.weeks is None and result.reason.startswith("Missing or not valid:") and missing in result.reason
    assert result.label == "general estimate, not medical advice"
    assert "Goal date cannot be estimated" in format_forecast(result) and format_forecast(result).endswith("(general estimate, not medical advice)")


def test_several_missing_values_are_all_named():
    result = predict_weeks_to_goal(Rule(), {"age": 30}, None)
    for word in ("sex", "height", "current weight", "target weight", "average calories eaten", "goal"):
        assert word in result.reason


def test_no_model_gives_a_message():
    result = predict_weeks_to_goal(None, PROFILE, 2000)
    assert result.weeks is None and "No model is available" in result.reason


def test_unknown_what_if_keys_are_named():
    result = predict_weeks_to_goal(Rule(), PROFILE, 2000, what_if={"avg_kcla": 1800, "x": 1})
    assert result.weeks is None and "avg_kcla" in result.reason and "avg_kcal" in result.reason


def test_invalid_what_if_values_are_reported_like_missing_data():
    assert "average calories eaten" in predict_weeks_to_goal(Rule(), PROFILE, 2000, what_if={"avg_kcal": -5}).reason
    assert "average calories burned" in predict_weeks_to_goal(Rule(), PROFILE, 2000, what_if={"avg_burned": "lots"}).reason


def test_a_regressor_that_fails_does_not_break_the_forecast():
    class Broken:
        def predict(self, X):
            raise RuntimeError("weights not found")
    result = predict_weeks_to_goal(Broken(), PROFILE, 2000)
    assert result.weeks is None and "could not make a prediction" in result.reason and "RuntimeError" in result.reason
    assert predict_weeks_to_goal(Spy(float("nan")), PROFILE, 2000).reason == "The model gave no usable number."


def test_low_intake_gets_the_warning_and_the_answer():
    result = predict_weeks_to_goal(Rule(), PROFILE, 1100)
    assert "very low, talk to a professional" in result.warning and result.weeks is not None
    assert "very low, talk to a professional" in format_forecast(result)
    assert predict_weeks_to_goal(Rule(), PROFILE, 1200).warning is None
    assert "very low" in predict_weeks_to_goal(Rule(), {}, 1100).warning                 # also when data is missing


def test_database_decimals_and_no_burned_value_are_accepted():
    from decimal import Decimal
    profile = {**PROFILE, "weight_kg": Decimal("80.0"), "height_cm": Decimal("180.0"), "target_weight_kg": Decimal("75.00")}
    result = predict_weeks_to_goal(Rule(), profile, Decimal("2259.00"), avg_burned=None)
    assert result.weeks == 11.0 and result.used["avg_burned"] == 0.0


def test_formula_weeks_is_none_without_an_activity_level():
    result = predict_weeks_to_goal(Rule(), {**PROFILE, "activity_level": None}, 2259)
    assert result.weeks == 11.0 and result.formula_weeks is None
    assert "The plain formula says" not in format_forecast(result)
    assert "The plain formula says 11 weeks." in format_forecast(predict_weeks_to_goal(Rule(), PROFILE, 2259))


# ---------------------------------------------------------------- TabPFN stays optional
def test_importing_the_module_does_not_import_tabpfn_or_torch():
    code = ("import sys; sys.path.insert(0, %r); import prediction.forecast; "
            "bad = [m for m in ('tabpfn', 'torch') if m in sys.modules]; assert not bad, bad" % str(ROOT))
    assert subprocess.run([sys.executable, "-c", code], capture_output=True, text=True).returncode == 0


def test_tabpfn_3_is_chosen_explicitly_on_the_cpu(monkeypatch):
    calls = []

    class FakeVersion:
        V3 = "v3"
        V3_5 = "v3.5"

    class FakeTabPFN:
        @classmethod
        def create_default_for_version(cls, version, device=None):
            calls.append((version, device))
            return "regressor"

    from prediction import tabpfn_spike
    monkeypatch.setattr(tabpfn_spike, "import_tabpfn", lambda: (FakeTabPFN, FakeVersion))
    assert forecast.load_tabpfn_regressor() == "regressor" and calls == [("v3", "cpu")]


def test_without_tabpfn_the_command_stops_with_a_clear_message(monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "tabpfn", None)
    monkeypatch.setitem(sys.modules, "tabpfn.model_loading", None)
    with pytest.raises(SystemExit) as info:
        forecast.main(["evaluate", "--regressor", "tabpfn"])
    assert info.value.code == 1 and "requirements-ml.txt" in capsys.readouterr().err


# ---------------------------------------------------------------- with a database (the generator makes the data)
@pytest.fixture
def db_conn(pg):
    from synthetic.generate import generate
    generate(pg, users=0, do_reset=True, heart_rate=False)
    pg.commit()
    yield pg
    pg.rollback()
    generate(pg, users=0, do_reset=True, heart_rate=False)
    pg.commit()


def test_table_from_the_database_matches_the_simulation(db_conn):
    from synthetic.generate import generate
    from synthetic.model import simulate
    end = date(2026, 12, 1)
    generate(db_conn, users=12, days=60, seed=5, end_date=end, heart_rate=False)
    db_conn.commit()
    table = build_table(*forecast.load_daily(db_conn))
    assert table["user_id"].nunique() == 12 and len(table) == 12 * 3             # t = 13, 20, 27 for each user
    first_day = end - timedelta(days=59)
    row = table[(table["as_of"] == first_day + timedelta(days=13))].sort_values("user_id").iloc[0]
    user = db_conn.execute("SELECT user_id FROM users WHERE username = 'synth_0001'").fetchone()["user_id"]
    assert row["user_id"] == user
    from nutrition.etl import DATASET_PATH, load_food_dataset
    foods = [{"food_id": int(r["food_id"]), "category": r["category"], "serving_size_g": r["serving_size_g"],
              "calories_kcal": r["calories_kcal"]} for r in load_food_dataset(DATASET_PATH)]
    sim = simulate(foods, users=12, days=60, seed=5, end_date=end, exercise_ids=list(range(1, 31)))
    assert row["weight_kg"] == pytest.approx(sim.weights[0, 7:14].mean(), abs=1e-6)
    assert row["change_kg"] == pytest.approx(sim.weights[0, 35:42].mean() - sim.weights[0, 7:14].mean(), abs=1e-6)
    eaten = db_conn.execute("SELECT SUM(calories_kcal) AS kcal FROM integration_meals WHERE user_id = %s "
                            "AND (consumed_at AT TIME ZONE 'Europe/Berlin')::date BETWEEN %s AND %s",
                            (user, first_day, first_day + timedelta(days=13))).fetchone()["kcal"]
    assert row["avg_kcal"] == pytest.approx(float(eaten) / 14, rel=1e-9)


def test_real_users_are_left_out_unless_asked(db_conn):
    from synthetic.generate import generate
    generate(db_conn, users=3, days=60, seed=2, end_date=date(2026, 12, 1), heart_rate=False)
    db_conn.execute("UPDATE users SET is_synthetic = FALSE, username = 'forecast_real_user' WHERE username = 'synth_0001'")
    db_conn.commit()
    try:
        assert forecast.load_daily(db_conn)[0]["user_id"].nunique() == 2
        assert forecast.load_daily(db_conn, synthetic_only=False)[0]["user_id"].nunique() >= 3
    finally:
        db_conn.execute("DELETE FROM users WHERE username = 'forecast_real_user'")
        db_conn.commit()


def test_the_evaluate_command_writes_the_report(db_conn, monkeypatch, tmp_path):
    from database import db
    from synthetic.generate import generate
    generate(db_conn, users=30, days=70, seed=3, end_date=date(2026, 12, 1), heart_rate=False)
    db_conn.commit()
    monkeypatch.setattr(db, "connect", lambda: contextlib.nullcontext(db_conn))
    out = tmp_path / "report.md"
    assert forecast.main(["evaluate", "--regressor", "linear", "--out", str(out)]) == 0
    text = out.read_text(encoding="utf-8")
    assert "stand-in regressor" in text and "formula of T35 (with calories burned)" in text and "24 training users and 6 test users" in text
