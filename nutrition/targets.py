"""Daily calorie target (a personal reference line for the dashboard).

Formula (all values from the user's profile):

    BMR (Mifflin-St Jeor) = 10 x weight_kg + 6.25 x height_cm - 5 x age + S
        S = +5 for male, -161 for female
    maintenance = BMR x activity factor
        sedentary 1.2 | light 1.375 | moderate 1.55 | active 1.725 | very_active 1.9
    target = maintenance + goal adjustment
        lose_weight -500 | gain_muscle +300 | maintain 0
    The result is rounded to the nearest 10 kcal (half up).

If any needed value is missing or not valid, calorie_target returns None.
Whenever a target is shown to the user it must carry TARGET_LABEL; use format_target for that.
"""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

TARGET_LABEL = "general estimate, not medical advice"

ACTIVITY_FACTORS = {
    "sedentary": Decimal("1.2"),
    "light": Decimal("1.375"),
    "moderate": Decimal("1.55"),
    "active": Decimal("1.725"),
    "very_active": Decimal("1.9"),
}
GOAL_ADJUSTMENTS = {"lose_weight": -500, "gain_muscle": 300, "maintain": 0}
SEX_CONSTANTS = {"male": 5, "female": -161}


def _positive(value):
    """Decimal of a positive number, or None for missing, non-numeric, zero or negative values."""
    if value is None or isinstance(value, bool):
        return None
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        return None
    return number if number.is_finite() and number > 0 else None


def calorie_target(profile):
    """Daily calorie target in kcal (an int, multiple of 10), or None when the profile is incomplete.

    profile: a dict-like row with age, height_cm, weight_kg, sex, activity_level and goal.
    """
    if not profile:
        return None
    try:
        age, height, weight = (_positive(profile.get(k)) for k in ("age", "height_cm", "weight_kg"))
        sex_constant = SEX_CONSTANTS.get(profile.get("sex"))
        factor = ACTIVITY_FACTORS.get(profile.get("activity_level"))
        adjustment = GOAL_ADJUSTMENTS.get(profile.get("goal"))
    except (AttributeError, TypeError):      # not a mapping, or an unhashable value
        return None
    if None in (age, height, weight, sex_constant, factor, adjustment):
        return None

    bmr = 10 * weight + Decimal("6.25") * height - 5 * age + sex_constant
    target = bmr * factor + adjustment
    if target <= 0:
        return None
    return int((target / 10).quantize(Decimal("1"), rounding=ROUND_HALF_UP)) * 10


def format_target(profile):
    """Text line with the target and its label, or None when there is no target."""
    target = calorie_target(profile)
    if target is None:
        return None
    return f"Daily calorie target: {target} kcal ({TARGET_LABEL})"
