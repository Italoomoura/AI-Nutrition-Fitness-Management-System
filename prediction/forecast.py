"""Weight forecast with a regressor (TabPFN-3) and its backtest against the plain formula of T35.

What it does

* build_table(): one row per user and week. Features: sex, age, height, weight, target weight, goal, the average calories eaten
  and the average calories burned over the last 14 days. Target: weight change over the next 4 weeks (28 days).
* split_users() and sample_rows(): the test users are never seen in training; at most MAX_TRAIN_ROWS rows are used for training
  (the CPU limit of TabPFN-3 is 5000).
* predict_weeks_to_goal(regressor, profile, avg_kcal, avg_burned, what_if=...): predicts the next 4 weeks again and again until the
  target weight is reached or 104 weeks have passed. The regressor is a PARAMETER (anything with predict(X)), so the tests use
  a fake one and never download weights.
* evaluate() and write_report(): the backtest. Mean absolute error (MAE) of the 4-week weight change of the model and of the
  formula of T35 on users the model has not seen. The result is written to docs/forecast_evaluation.md:

      python -m prediction.forecast evaluate --regressor tabpfn

tabpfn and torch are OPTIONAL: they are imported only inside load_tabpfn_regressor() (through prediction.tabpfn_spike).
All numbers are labelled "general estimate, not medical advice". The data are synthetic.
"""
import argparse
import sys
import time
from dataclasses import dataclass, field
from importlib import metadata
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd

from nutrition import targets
from prediction import goal_eta
from prediction.goal_eta import KCAL_PER_KG, LABEL, LOW_INTAKE_KCAL, LOW_INTAKE_WARNING, MAX_WEEKS

WINDOW_DAYS = 14            # the average calories are taken over the last 14 days
HORIZON_DAYS = 28           # the target: weight change over the next 4 weeks
WEIGHT_DAYS = 7             # weight now / weight later = mean of the weights logged on 7 days (the scale is noisy)
MIN_EATEN_DAYS = 7          # at least 7 of the 14 days must have meals
MIN_WEIGHTS = 3             # at least 3 weights in each 7-day window
STEP_DAYS = 7               # one row per user and week
MAX_TRAIN_ROWS = 4000       # CPU limit of TabPFN-3 is 5000 rows
MAX_TEST_ROWS = 2000
TEST_FRACTION = 0.2
MAX_STEPS = MAX_WEEKS * 7 // HORIZON_DAYS          # 26 steps of 4 weeks = 104 weeks
MIN_STEP_KG = 0.05          # a step that moves the weight less than this towards the target counts as "not moving"
REPORT_PATH = Path(__file__).resolve().parent.parent / "docs" / "forecast_evaluation.md"

FEATURES = ("sex", "age", "height_cm", "weight_kg", "target_weight_kg", "goal", "avg_kcal", "avg_burned")
SEX_CODE = {"male": 0, "female": 1}
GOAL_CODE = {"lose_weight": 0, "gain_muscle": 1, "maintain": 2}
TABLE_COLUMNS = ("user_id", "as_of", *FEATURES, "activity_level", "maintenance_kcal", "change_kg")

SYNTHETIC_NOTE = (
    "The data are synthetic. The weight of every simulated person follows an energy-balance rule: each day the weight "
    "changes by (calories eaten - maintenance) / 7700 kcal per kg, plus a little noise (synthetic/model.py). "
    "The formula of T35 is built on the same rule, and a model trained on this data partly learns that rule. "
    "So the result shows how well each method recovers a known rule, not how well it predicts real people. "
    "The generator does not let exercise change the weight, although the calories burned are stored; "
    "the formula of T35 subtracts them, so it is expected to be biased on this data (a second formula row leaves them out). "
    "All results are general estimates, not medical advice."
)


# ---------------------------------------------------------------------------------------------- regressors
class LinearRegressor:
    """Least squares on standardised columns. A simple reference model, and a stand-in when TabPFN is not available."""
    name = "linear regression"

    def fit(self, X, y):
        X = np.asarray(X, dtype=float)
        self.mean_, self.std_ = X.mean(axis=0), X.std(axis=0)
        self.std_[self.std_ == 0] = 1.0
        design = np.column_stack([np.ones(len(X)), (X - self.mean_) / self.std_])
        self.coef_ = np.linalg.lstsq(design, np.asarray(y, dtype=float), rcond=None)[0]
        return self

    def predict(self, X):
        X = np.asarray(X, dtype=float)
        return np.column_stack([np.ones(len(X)), (X - self.mean_) / self.std_]) @ self.coef_


class MeanRegressor:
    """Always predicts the mean change of the training rows: the error of a model that learned nothing."""
    name = "training mean"

    def fit(self, X, y):
        self.value_ = float(np.mean(y))
        return self

    def predict(self, X):
        return np.full(len(X), self.value_)


def tabpfn_version():
    try:
        return metadata.version("tabpfn")
    except metadata.PackageNotFoundError:
        return None


def load_tabpfn_regressor(device="cpu"):
    """TabPFN-3 chosen explicitly (the default of tabpfn 9 and newer is another version). tabpfn is imported only here."""
    from prediction import tabpfn_spike
    regressor_class, model_version = tabpfn_spike.import_tabpfn()
    return regressor_class.create_default_for_version(model_version.V3, device=device)


# ---------------------------------------------------------------------------------------------- the data
PROFILE_SQL = """
SELECT p.user_id, p.sex, p.age, p.height_cm, p.activity_level, p.goal, p.target_weight_kg
FROM user_profiles p JOIN users u ON u.user_id = p.user_id
WHERE (NOT %(synthetic)s OR u.is_synthetic)"""
EATEN_SQL = """
SELECT m.user_id, (m.consumed_at AT TIME ZONE 'Europe/Berlin')::date AS day, SUM(m.calories_kcal) AS kcal
FROM integration_meals m JOIN users u ON u.user_id = m.user_id
WHERE (NOT %(synthetic)s OR u.is_synthetic) GROUP BY 1, 2"""
BURNED_SQL = """
SELECT e.user_id, (e.performed_at AT TIME ZONE 'Europe/Berlin')::date AS day, SUM(e.calories_burned_kcal) AS kcal
FROM integration_exercises e JOIN users u ON u.user_id = e.user_id
WHERE (NOT %(synthetic)s OR u.is_synthetic) GROUP BY 1, 2"""
WEIGHT_SQL = """
SELECT w.user_id, w.logged_on AS day, w.weight_kg AS kcal
FROM integration_weight_log w JOIN users u ON u.user_id = w.user_id
WHERE (NOT %(synthetic)s OR u.is_synthetic)"""


def _frame(conn, sql, synthetic_only, columns):
    rows = conn.execute(sql, {"synthetic": synthetic_only}).fetchall()
    frame = pd.DataFrame(rows, columns=columns) if rows and not isinstance(rows[0], dict) else pd.DataFrame(rows)
    if frame.empty:
        return pd.DataFrame(columns=columns)
    for column in frame.columns:                    # NUMERIC columns arrive as Decimal
        if column not in ("sex", "goal", "activity_level", "day"):
            frame[column] = pd.to_numeric(frame[column])
    return frame


def load_daily(conn, synthetic_only=True):
    """Read profiles, daily calories eaten, daily calories burned and the weight log (days are Europe/Berlin days)."""
    return (_frame(conn, PROFILE_SQL, synthetic_only, ["user_id", "sex", "age", "height_cm", "activity_level", "goal", "target_weight_kg"]),
            _frame(conn, EATEN_SQL, synthetic_only, ["user_id", "day", "kcal"]),
            _frame(conn, BURNED_SQL, synthetic_only, ["user_id", "day", "kcal"]),
            _frame(conn, WEIGHT_SQL, synthetic_only, ["user_id", "day", "kcal"]))


def _matrix(frame, user_index, first, n_days, fill):
    matrix = np.full((len(user_index), n_days), fill, dtype=float)
    if frame.empty:
        return matrix
    frame = frame[frame["user_id"].isin(user_index)]
    rows = frame["user_id"].map(user_index).to_numpy()
    days = (pd.to_datetime(frame["day"]) - first).dt.days.to_numpy()
    inside = (days >= 0) & (days < n_days)
    matrix[rows[inside], days[inside]] = frame["kcal"].to_numpy(dtype=float)[inside]
    return matrix


def _window(matrix, low, high):
    """Count and sum of the days low..high (inclusive) that have a value."""
    block = matrix[:, low:high + 1]
    present = ~np.isnan(block)
    return present.sum(axis=1), np.where(present, block, 0.0).sum(axis=1)


def build_table(profiles, eaten, burned, weights, step_days=STEP_DAYS):
    """One row per user and week. A row needs: a complete profile, meals on at least 7 of the last 14 days and at least 3
    weights in the 7 days before it and in the last 7 days of the next 4 weeks. Days with no exercise count as 0 kcal burned."""
    empty = pd.DataFrame(columns=list(TABLE_COLUMNS))
    needed = ["sex", "age", "height_cm", "activity_level", "goal", "target_weight_kg"]
    profiles = profiles.dropna(subset=needed) if not profiles.empty else profiles
    profiles = profiles[profiles["sex"].isin(SEX_CODE) & profiles["goal"].isin(GOAL_CODE)] if not profiles.empty else profiles
    if profiles.empty or weights.empty:
        return empty
    profiles = profiles.sort_values("user_id").reset_index(drop=True)
    user_index = {int(user): i for i, user in enumerate(profiles["user_id"])}
    first, last = pd.to_datetime(weights["day"]).min(), pd.to_datetime(weights["day"]).max()
    n_days = (last - first).days + 1
    kcal = _matrix(eaten, user_index, first, n_days, np.nan)
    burn = _matrix(burned, user_index, first, n_days, 0.0)
    scale = _matrix(weights, user_index, first, n_days, np.nan)

    parts = []
    for t in range(WINDOW_DAYS - 1, n_days - HORIZON_DAYS, step_days):
        eaten_count, eaten_sum = _window(kcal, t - WINDOW_DAYS + 1, t)
        now_count, now_sum = _window(scale, t - WEIGHT_DAYS + 1, t)
        later_count, later_sum = _window(scale, t + HORIZON_DAYS - WEIGHT_DAYS + 1, t + HORIZON_DAYS)
        ok = (eaten_count >= MIN_EATEN_DAYS) & (now_count >= MIN_WEIGHTS) & (later_count >= MIN_WEIGHTS)
        if not ok.any():
            continue
        index = np.flatnonzero(ok)
        weight_now = now_sum[index] / now_count[index]
        part = profiles.iloc[index][["user_id", "sex", "age", "height_cm", "target_weight_kg", "goal", "activity_level"]].copy()
        part["as_of"] = (first + pd.Timedelta(days=t)).date()
        part["weight_kg"] = weight_now
        part["avg_kcal"] = eaten_sum[index] / eaten_count[index]
        part["avg_burned"] = burn[index, t - WINDOW_DAYS + 1:t + 1].sum(axis=1) / WINDOW_DAYS
        part["change_kg"] = later_sum[index] / later_count[index] - weight_now
        parts.append(part)
    if not parts:
        return empty
    table = pd.concat(parts, ignore_index=True)
    table["target_weight_kg"] = table["target_weight_kg"].astype(float)
    table["height_cm"] = table["height_cm"].astype(float)
    table["maintenance_kcal"] = [_maintenance(row) for row in table.itertuples(index=False)]
    table = table.dropna(subset=["maintenance_kcal"]).reset_index(drop=True)
    return table[list(TABLE_COLUMNS)]


def _maintenance(row):
    use = targets.maintenance_kcal({"age": row.age, "height_cm": row.height_cm, "weight_kg": row.weight_kg,
                                    "sex": row.sex, "activity_level": row.activity_level})
    return float(use) if use is not None else np.nan


def features_matrix(table):
    """The numeric matrix of the FEATURES, in order (sex and goal as numbers)."""
    return np.column_stack([
        table["sex"].map(SEX_CODE), table["age"], table["height_cm"], table["weight_kg"], table["target_weight_kg"],
        table["goal"].map(GOAL_CODE), table["avg_kcal"], table["avg_burned"]]).astype(float)


def split_users(user_ids, test_fraction=TEST_FRACTION, seed=0):
    """(train users, test users): disjoint, sorted, at least one of each. The model is tested on users it has never seen."""
    users = sorted({int(u) for u in user_ids})
    if len(users) < 2:
        raise ValueError("At least 2 users are needed to split them into training and test users.")
    order = np.random.default_rng(seed).permutation(len(users))
    n_test = min(max(1, round(len(users) * test_fraction)), len(users) - 1)
    test = sorted(users[i] for i in order[:n_test])
    train = sorted(users[i] for i in order[n_test:])
    return train, test


def sample_rows(table, max_rows, seed=0):
    """At most max_rows rows (a random sample), in the order of the table."""
    if len(table) <= max_rows:
        return table
    return table.iloc[np.sort(np.random.default_rng(seed).choice(len(table), size=max_rows, replace=False))]


# ---------------------------------------------------------------------------------------------- the formula (T35) on 4 weeks
def formula_change_kg(weight, target, intake, burned, use, days=HORIZON_DAYS, with_burned=True):
    """Weight change over `days` days from the energy balance of T35 (vectorised): (intake - use - burned) x days / 7700.
    The weight stops at the target weight, as T35 stops there. with_burned=False leaves the calories burned out."""
    weight, target, intake, burned, use = (np.asarray(v, dtype=float) for v in (weight, target, intake, burned, use))
    change = (intake - use - (burned if with_burned else 0.0)) * days / KCAL_PER_KG
    to_target = target - weight
    return np.where((change < 0) & (to_target < 0), np.maximum(change, to_target),
                    np.where((change > 0) & (to_target > 0), np.minimum(change, to_target), change))


# ---------------------------------------------------------------------------------------------- the backtest
@dataclass
class Evaluation:
    regressor: str
    tabpfn: Optional[str]                  # the tabpfn version, or None when the regressor is not TabPFN
    device: str
    users: int
    table_rows: int
    train_users: int
    test_users: int
    train_rows: int
    test_rows: int
    seed: int
    fit_seconds: float
    predict_seconds: float
    mean_abs_change: float                 # mean |real change|: the scale of the errors
    results: list = field(default_factory=list)       # dicts: name, mae, rmse, bias, wins (share of rows where it beats the formula)
    per_goal: list = field(default_factory=list)      # dicts: goal, rows, one MAE per method


def _errors(prediction, real):
    error = np.asarray(prediction, dtype=float) - np.asarray(real, dtype=float)
    return {"mae": float(np.abs(error).mean()), "rmse": float(np.sqrt((error ** 2).mean())), "bias": float(error.mean())}


def evaluate(table, regressor, name=None, device="cpu", seed=0, max_train=MAX_TRAIN_ROWS, max_test=MAX_TEST_ROWS, tabpfn=None):
    """Backtest on users never seen in training. Returns an Evaluation. regressor: any object with fit(X, y) and predict(X).
    tabpfn: the tabpfn version when the regressor is TabPFN (written in the report), otherwise None."""
    if table.empty:
        raise ValueError("The table is empty: no user-week has enough data.")
    train_users, test_users = split_users(table["user_id"].unique(), seed=seed)
    train = sample_rows(table[table["user_id"].isin(train_users)], max_train, seed)
    test = sample_rows(table[table["user_id"].isin(test_users)], max_test, seed)
    if train.empty or test.empty:
        raise ValueError("Training or test users have no rows.")
    X_train, y_train, X_test, y_test = features_matrix(train), train["change_kg"].to_numpy(), features_matrix(test), test["change_kg"].to_numpy()

    started = time.perf_counter()
    regressor.fit(X_train, y_train)
    fit_seconds = time.perf_counter() - started
    started = time.perf_counter()
    model = np.asarray(regressor.predict(X_test), dtype=float)
    predict_seconds = time.perf_counter() - started

    name = name or getattr(regressor, "name", type(regressor).__name__)
    columns = (test["weight_kg"], test["target_weight_kg"], test["avg_kcal"], test["avg_burned"], test["maintenance_kcal"])
    predictions = {
        name: model,
        "formula of T35 (with calories burned)": formula_change_kg(*columns),
        "formula without calories burned": formula_change_kg(*columns, with_burned=False),
    }
    for reference in (LinearRegressor(), MeanRegressor()):
        if not isinstance(regressor, type(reference)):
            predictions[reference.name] = reference.fit(X_train, y_train).predict(X_test)

    formula_error = np.abs(predictions["formula of T35 (with calories burned)"] - y_test)
    results = []
    for label, values in predictions.items():
        row = {"name": label, **_errors(values, y_test)}
        row["wins"] = None if label.startswith("formula of T35") else float((np.abs(values - y_test) < formula_error).mean())
        results.append(row)
    per_goal = []
    for goal in GOAL_CODE:
        mask = (test["goal"] == goal).to_numpy()
        if mask.any():
            per_goal.append({"goal": goal, "rows": int(mask.sum()),
                             **{label: float(np.abs(values[mask] - y_test[mask]).mean()) for label, values in predictions.items()}})
    return Evaluation(
        regressor=name, tabpfn=tabpfn, device=device,
        users=int(table["user_id"].nunique()), table_rows=len(table), train_users=len(train_users), test_users=len(test_users),
        train_rows=len(train), test_rows=len(test), seed=seed, fit_seconds=fit_seconds, predict_seconds=predict_seconds,
        mean_abs_change=float(np.abs(y_test).mean()), results=results, per_goal=per_goal)


def verdict(evaluation):
    """Honest sentences: the model against the formula of T35, and the method with the lowest error. If the formula wins, it says so."""
    model = evaluation.results[0]
    formula = next(r for r in evaluation.results if r["name"].startswith("formula of T35"))
    if model["mae"] < formula["mae"]:
        gain = (1 - model["mae"] / formula["mae"]) * 100
        text = (f"{model['name']} beats the formula of T35: error {model['mae']:.2f} kg against {formula['mae']:.2f} kg "
                f"({gain:.0f}% lower).")
    else:
        text = (f"The formula of T35 wins: its error ({formula['mae']:.2f} kg) is not higher than the error of {model['name']} "
                f"({model['mae']:.2f} kg).")
    best = min(evaluation.results, key=lambda r: r["mae"])
    if best["name"] not in (model["name"], formula["name"]):
        text += f" The lowest error of all is {best['name']} ({best['mae']:.2f} kg)."
    return text


def render_report(evaluation):
    """The text of docs/forecast_evaluation.md."""
    e = evaluation
    lines = ["# Forecast evaluation (T37): TabPFN-3 against the formula of T35", ""]
    if e.tabpfn is None:
        lines += ["> **This report was made with a stand-in regressor, not with TabPFN.** It only shows the layout and the numbers of the "
                  "formula. Run `python -m prediction.forecast evaluate --regressor tabpfn` (needs the optional packages, "
                  "see docs/tabpfn_notes.md) to make the real report.", ""]
    lines += [
        "**Question:** from the profile and the last 14 days of habits, how well can each method predict the weight change of "
        "the next 4 weeks for users it has never seen? The error is the mean absolute error (MAE) in kg over 4 weeks; lower is better.", "",
        f"**Result:** {verdict(e)}", "",
        "## Setup", "",
        f"* Model: {e.regressor}" + (f" (TabPFN-3, `ModelVersion.V3`; tabpfn {e.tabpfn}, device {e.device})" if e.tabpfn else f" (device {e.device})"),
        f"* Data: {e.users} users, {e.table_rows} user-weeks (one row per user and week). Features: {', '.join(FEATURES)}. "
        f"Target: weight change over the next {HORIZON_DAYS} days (mean of 7 weights after 4 weeks minus mean of 7 weights now).",
        f"* Split by user (seed {e.seed}): {e.train_users} training users and {e.test_users} test users, with no user in both.",
        f"* Rows: {e.train_rows} for training (at most {MAX_TRAIN_ROWS}, the CPU limit is 5000), {e.test_rows} for testing (at most {MAX_TEST_ROWS}).",
        f"* Time: fit {e.fit_seconds:.1f} s, prediction of {e.test_rows} rows {e.predict_seconds:.1f} s.",
        f"* For scale: the mean absolute real change on the test rows is {e.mean_abs_change:.2f} kg.", "",
        "## Results (test users, 4-week weight change in kg)", "",
        "| Method | MAE | RMSE | Bias (prediction - real) | Rows where it beats the formula of T35 |", "|---|---|---|---|---|"]
    for row in e.results:
        wins = "-" if row["wins"] is None else f"{row['wins'] * 100:.0f}%"
        lines.append(f"| {row['name']} | {row['mae']:.3f} | {row['rmse']:.3f} | {row['bias']:+.3f} | {wins} |")
    labels = [r["name"] for r in e.results]
    lines += ["", "## MAE by goal", "", "| Goal | Rows | " + " | ".join(labels) + " |", "|---|---|" + "---|" * len(labels)]
    for row in e.per_goal:
        lines.append(f"| {row['goal']} | {row['rows']} | " + " | ".join(f"{row[label]:.3f}" for label in labels) + " |")
    lines += [
        "", "## How to read this", "",
        f"* {SYNTHETIC_NOTE}",
        "* The model does not receive the activity level (it sees the calories burned instead), the formula does: it needs the "
        "activity level for the maintenance calories.",
        "* \"training mean\" always predicts the average change of the training rows. A method that is not clearly better than it "
        "has learned little.",
        f"* Every result is a {LABEL}.", "",
        "## Repeat it", "",
        "```", "python -m database.db                                                     # tables and foods",
        "python -m synthetic.generate --users 1000 --days 180 --seed 42 --end-date 2026-12-13   # the data (T34)",
        "python -m prediction.forecast evaluate --regressor tabpfn                              # writes this file", "```", ""]
    return "\n".join(lines)


def write_report(evaluation, path=REPORT_PATH):
    Path(path).write_text(render_report(evaluation), encoding="utf-8", newline="\n")
    return Path(path)


# ---------------------------------------------------------------------------------------------- the forecast for one person
@dataclass(frozen=True)
class ForecastResult:
    """weeks: weeks to the target weight (1 decimal), 0.0 when already there, None when it cannot be given (see reason).
    trajectory: (weeks, predicted weight) at the end of every 4-week step. formula_weeks: the answer of the formula of T35 for the
    same inputs (None when it cannot be given). used: the values the forecast used (after what_if)."""
    weeks: Optional[float]
    reason: Optional[str]
    warning: Optional[str] = None
    trajectory: tuple = ()
    formula_weeks: Optional[float] = None
    used: dict = field(default_factory=dict)
    label: str = LABEL


def _float(value, allow_zero=False):
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(str(value))
    except ValueError:
        return None
    if not np.isfinite(number) or number < 0 or (number == 0 and not allow_zero):
        return None
    return number


WHAT_IF_KEYS = ("avg_kcal", "avg_burned", "target_weight_kg")


def predict_weeks_to_goal(regressor, profile, avg_kcal, avg_burned=None, what_if=None):
    """Weeks to the target weight: predict the next 4 weeks again and again, until the target is reached or 104 weeks have passed.

    regressor: any object with predict(X) (the TabPFN regressor, or a fake in the tests). profile: a dict-like row with sex, age,
    height_cm, weight_kg, target_weight_kg, goal (and activity_level for the comparison with the formula).
    avg_kcal, avg_burned: average calories eaten and burned per day (avg_burned None = 0).
    what_if: a dict that replaces some inputs, e.g. {"avg_kcal": 1800} for "what if I eat 1800 kcal", or
    {"avg_burned": 400, "target_weight_kg": 70}. Never raises: a problem gives weeks = None and a reason.
    """
    what_if = dict(what_if or {})
    unknown = sorted(set(what_if) - set(WHAT_IF_KEYS))
    if unknown:
        return ForecastResult(None, f"what_if has unknown keys: {', '.join(unknown)}. Use {', '.join(WHAT_IF_KEYS)}.")
    get = profile.get if hasattr(profile, "get") else (lambda key: None)
    burned_input = what_if.get("avg_burned", avg_burned)
    try:
        sex, goal = get("sex"), get("goal")
        values = {"age": _float(get("age")), "height_cm": _float(get("height_cm")), "weight_kg": _float(get("weight_kg")),
                  "target_weight_kg": _float(what_if.get("target_weight_kg", get("target_weight_kg"))),
                  "avg_kcal": _float(what_if.get("avg_kcal", avg_kcal)),
                  "avg_burned": _float(0 if burned_input is None else burned_input, allow_zero=True)}
    except (AttributeError, TypeError):
        sex = goal = None
        values = {key: None for key in ("age", "height_cm", "weight_kg", "target_weight_kg", "avg_kcal", "avg_burned")}
    names = {"age": "age", "height_cm": "height", "weight_kg": "current weight", "target_weight_kg": "target weight",
             "avg_kcal": "average calories eaten", "avg_burned": "average calories burned"}
    missing = [label for key, label in names.items() if values[key] is None]
    if not isinstance(sex, str) or sex not in SEX_CODE:
        missing.insert(0, "sex")
    if not isinstance(goal, str) or goal not in GOAL_CODE:
        missing.append("goal")
    warning = LOW_INTAKE_WARNING if values["avg_kcal"] is not None and values["avg_kcal"] < LOW_INTAKE_KCAL else None
    if missing:
        return ForecastResult(None, "Missing or not valid: " + ", ".join(missing) + ".", warning)
    if regressor is None:
        return ForecastResult(None, "No model is available. Use the formula of T35 instead.", warning)

    used = {"avg_kcal": values["avg_kcal"], "avg_burned": values["avg_burned"], "target_weight_kg": values["target_weight_kg"]}
    use = targets.maintenance_kcal({"age": values["age"], "height_cm": values["height_cm"], "weight_kg": values["weight_kg"],
                                    "sex": sex, "activity_level": get("activity_level")})
    formula = goal_eta.weeks_to_goal(values["weight_kg"], values["target_weight_kg"], values["avg_kcal"], values["avg_burned"],
                                     use).weeks
    weight, target = values["weight_kg"], values["target_weight_kg"]
    base = dict(warning=warning, formula_weeks=formula, used=used)
    if weight == target:
        return ForecastResult(0.0, None, **base)

    losing, trajectory = target < weight, []
    for step in range(MAX_STEPS):
        row = np.array([[SEX_CODE[sex], values["age"], values["height_cm"], weight, target, GOAL_CODE[goal],
                         values["avg_kcal"], values["avg_burned"]]], dtype=float)
        try:
            change = float(np.asarray(regressor.predict(row), dtype=float).ravel()[0])
        except Exception as exc:                     # a model that fails must not break the app
            return ForecastResult(None, f"The model could not make a prediction ({type(exc).__name__}: {exc}).",
                                  trajectory=tuple(trajectory), **base)
        if not np.isfinite(change):
            return ForecastResult(None, "The model gave no usable number.", trajectory=tuple(trajectory), **base)
        progress = -change if losing else change
        if progress < MIN_STEP_KG:
            direction = "go down" if losing else "go up"
            where = "at this intake" if step == 0 else f"after about {step * HORIZON_DAYS // 7} weeks, at {weight:.1f} kg"
            return ForecastResult(None, f"The model does not expect the weight to {direction} {where}, so the target is not reached.",
                                  trajectory=tuple(trajectory), **base)
        new_weight = weight + change
        if (losing and new_weight <= target) or (not losing and new_weight >= target):
            weeks = (step + (weight - target) / (weight - new_weight)) * HORIZON_DAYS / 7
            trajectory.append((round(weeks, 1), round(target, 2)))
            return ForecastResult(round(weeks, 1), None, trajectory=tuple(trajectory), **base)
        weight = new_weight
        trajectory.append(((step + 1) * HORIZON_DAYS // 7, round(weight, 2)))
    return ForecastResult(None, f"At this intake the goal takes more than {MAX_WEEKS} weeks (2 years).", trajectory=tuple(trajectory), **base)


def format_forecast(result):
    """The text to show: the answer, the warning if any, the comparison with the formula and the label (always)."""
    if result.weeks is None:
        lines = [f"Goal date cannot be estimated: {result.reason}"]
    elif result.weeks == 0:
        lines = ["You are already at your target weight."]
    else:
        lines = [f"About {result.weeks:g} weeks to reach your target weight (model)."]
        if result.formula_weeks is not None:
            lines.append(f"The plain formula says {result.formula_weeks:g} weeks.")
    if result.warning:
        lines.append(f"Warning: {result.warning}")
    lines.append(f"({result.label})")
    return " ".join(lines)


# ---------------------------------------------------------------------------------------------- command line
def main(argv=None):
    parser = argparse.ArgumentParser(description="Backtest of the weight forecast (T37).")
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("evaluate", help="train on some users, test on others, write docs/forecast_evaluation.md")
    run.add_argument("--regressor", choices=("tabpfn", "linear"), default="tabpfn")
    run.add_argument("--device", default="cpu")
    run.add_argument("--seed", type=int, default=0)
    run.add_argument("--out", default=str(REPORT_PATH))
    args = parser.parse_args(argv)

    from database import db
    if args.regressor == "tabpfn":
        from prediction import tabpfn_spike
        if tabpfn_version() is not None:
            tabpfn_spike.prepare_license()
        try:
            regressor = load_tabpfn_regressor(args.device)
        except tabpfn_spike.TabPFNUnavailable as exc:
            parser.exit(1, f"{exc}\n")
        name = "TabPFN-3"
    else:
        regressor, name = LinearRegressor(), None
    with db.connect() as conn:
        table = build_table(*load_daily(conn))
    print(f"{table['user_id'].nunique()} users, {len(table)} user-weeks")
    try:
        evaluation = evaluate(table, regressor, name, args.device, args.seed,
                              tabpfn=tabpfn_version() if args.regressor == "tabpfn" else None)
    except ValueError as exc:
        parser.exit(1, f"{exc}\n")
    except Exception as exc:                          # e.g. the license step of TabPFN on the first fit
        from prediction import tabpfn_spike
        parser.exit(1, f"{type(exc).__name__}: {exc}\n{tabpfn_spike.hint_for(exc)}\n")
    path = write_report(evaluation, args.out)
    print(verdict(evaluation))
    print(f"Report written to {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
