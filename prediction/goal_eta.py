"""Goal ETA with a plain formula: "if I keep this diet, in how many weeks do I reach my target weight?"

No model, no data: only the energy balance. It is the baseline that the machine-learning model of the later tasks is compared with.

    daily balance = daily intake - daily use - daily burned          (kcal per day; below 0 = a deficit)
    kcal to change = |target weight - current weight| x 7700
    weeks = kcal to change / (|daily balance| x 7)

* 7700 kcal per kg of body weight change is an APPROXIMATION (the energy of the fat tissue). Real bodies adapt: the daily use
  falls when the weight falls, so a real person is usually slower than this estimate.
* daily_use_kcal is the maintenance of the profile (nutrition.targets.maintenance_kcal: BMR x activity factor, before the goal
  adjustment). daily_burned_kcal is the average extra energy of the logged exercise per day; give 0 (or None) when the activity
  factor already covers the exercise, so that it is not counted twice.
* The answer is never a crash: every problem gives weeks = None and a reason. A goal that takes more than MAX_WEEKS weeks is
  also "None" with a reason, so the result is never an absurd number.
* An intake below LOW_INTAKE_KCAL always gets a warning. Every result carries LABEL.
"""
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Optional

from nutrition import targets

KCAL_PER_KG = 7700          # approximation: energy of 1 kg of body weight change
DAYS_PER_WEEK = 7
MAX_WEEKS = 104             # two years
LOW_INTAKE_KCAL = 1200
LOW_INTAKE_WARNING = "An intake below 1200 kcal per day is very low, talk to a professional."
LABEL = targets.TARGET_LABEL        # "general estimate, not medical advice"


@dataclass(frozen=True)
class GoalEta:
    """weeks: weeks to the target weight (1 decimal), 0.0 when already there, None when it cannot be given (see reason).
    daily_balance_kcal: intake - use - burned (None when an input is missing). warning: text or None."""
    weeks: Optional[float]
    reason: Optional[str]
    warning: Optional[str]
    daily_balance_kcal: Optional[float] = None
    label: str = LABEL


def _number(value, allow_zero=False):
    """Decimal of a finite number (positive, or zero too with allow_zero), or None for anything else."""
    if value is None or isinstance(value, bool):
        return None
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        return None
    if not number.is_finite():
        return None
    if number > 0 or (allow_zero and number == 0):
        return number
    return None


def weeks_to_goal(current_kg, target_kg, daily_intake_kcal, daily_burned_kcal, daily_use_kcal):
    """Weeks to reach target_kg from current_kg at this daily intake. Returns a GoalEta, never raises."""
    current = _number(current_kg)
    target = _number(target_kg)
    intake = _number(daily_intake_kcal)
    use = _number(daily_use_kcal)
    burned = Decimal(0) if daily_burned_kcal is None else _number(daily_burned_kcal, allow_zero=True)

    warning = LOW_INTAKE_WARNING if intake is not None and intake < LOW_INTAKE_KCAL else None

    missing = [name for name, value in (("current weight", current), ("target weight", target),
                                        ("daily intake", intake), ("daily calories burned", burned),
                                        ("daily energy use (profile incomplete)", use)) if value is None]
    if missing:
        return GoalEta(None, "Missing or not valid: " + ", ".join(missing) + ".", warning)

    balance = intake - use - burned
    balance_out = float(balance)
    if current == target:
        return GoalEta(0.0, None, warning, balance_out)
    losing = target < current
    if balance == 0:
        return GoalEta(None, "Intake equals daily use, so the weight does not change.", warning, balance_out)
    if losing and balance > 0:
        return GoalEta(None, "To lose weight you need to eat less than your daily use; at this intake the weight goes up.",
                       warning, balance_out)
    if not losing and balance < 0:
        return GoalEta(None, "To gain weight you need to eat more than your daily use; at this intake the weight goes down.",
                       warning, balance_out)

    weeks = abs(target - current) * KCAL_PER_KG / (abs(balance) * DAYS_PER_WEEK)
    if weeks > MAX_WEEKS:
        return GoalEta(None, f"At this intake the goal takes more than {MAX_WEEKS} weeks (2 years).", warning, balance_out)
    rounded = max(weeks.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP), Decimal("0.1"))
    return GoalEta(float(rounded), None, warning, balance_out)


def goal_eta_for_profile(profile, daily_intake_kcal, daily_burned_kcal=None):
    """weeks_to_goal with the weight, the target weight and the daily use taken from the profile (a dict-like row).

    Missing or invalid profile data gives weeks = None and a reason (no target weight: set one in /profile)."""
    get = profile.get if hasattr(profile, "get") else (lambda key: None)
    try:
        use = targets.maintenance_kcal(profile)
        current, target = get("weight_kg"), get("target_weight_kg")
    except (AttributeError, TypeError):
        use = current = target = None
    return weeks_to_goal(current, target, daily_intake_kcal, daily_burned_kcal, use)


def format_goal_eta(result):
    """The text to show: the answer, the warning if any, and the label (always)."""
    if result.weeks is None:
        lines = [f"Goal date cannot be estimated: {result.reason}"]
    elif result.weeks == 0:
        lines = ["You are already at your target weight."]
    else:
        lines = [f"About {result.weeks:g} weeks to reach your target weight if you keep this intake."]
    if result.warning:
        lines.append(f"Warning: {result.warning}")
    lines.append(f"({result.label})")
    return " ".join(lines)
