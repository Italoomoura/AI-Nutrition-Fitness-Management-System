"""Plain functions for the numbers shown in the dashboard: the period filter and the key facts.

Only facts that come from the data (no advice, no medical claims). The functions work on the
DataFrame returned by dashboard.build_frame (columns: day, food_name, calories_kcal, ...)
and never import matplotlib or the database, so they are easy to test and to reuse.
"""
import math
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

import pandas as pd

DEFAULT_DAYS = 7
PERIOD_CHOICES = {"7": 7, "30": 30, "all": None}
USAGE = "Use /dashboard 7, /dashboard 30 or /dashboard all."
TARGET_HINT = "Complete /profile to see your target"
KCAL_PER_GRAM = {"protein_g": 4, "carbohydrates_g": 4, "fat_g": 9}     # Atwater factors


def today_berlin():
    """Today's date in the same time zone that dashboard.build_frame uses for the days."""
    return pd.Timestamp.now(tz="Europe/Berlin").date()


def parse_period(text):
    """'' -> 7 days, '7' -> 7, '30' -> 30, 'all' -> None (all time). Anything else raises ValueError."""
    word = (text or "").strip().lower()
    if not word:
        return DEFAULT_DAYS
    if word not in PERIOD_CHOICES:
        raise ValueError(USAGE)
    return PERIOD_CHOICES[word]


def period_label(days):
    return "All time" if days is None else f"Last {days} days"


def period_bounds(df, days, today=None):
    """(start, end) of the period: the last N days ending today, or first to last day with data."""
    today = today or today_berlin()
    if days is None:
        return (df["day"].min(), df["day"].max()) if not df.empty else (today, today)
    return today - timedelta(days=days - 1), today


def filter_period(df, days, today=None):
    """Keep only the rows inside the period (days=None keeps everything)."""
    if df.empty or days is None:
        return df
    start, end = period_bounds(df, days, today)
    return df[(df["day"] >= start) & (df["day"] <= end)]


def _day(value):
    return f"{value:%a %d %b}"


def _kcal(value):
    return f"{value:,.1f} kcal"


def key_facts(df, start=None, end=None):
    """Four short facts from the rows of the period: average, highest and lowest day, days logged,
    most frequent food. Empty list when there is no data."""
    if df.empty:
        return []
    daily = df.groupby("day")["calories_kcal"].sum()
    start = start or daily.index.min()
    end = end or daily.index.max()
    window = (end - start).days + 1

    facts = [f"Average: {_kcal(daily.mean())} per logged day"]

    if len(daily) == 1:
        facts.append(f"Only one day logged: {_day(daily.index[0])} ({_kcal(daily.iloc[0])})")
    else:
        high, low = daily.idxmax(), daily.idxmin()          # a tie gives the earliest day
        facts.append(f"Highest day: {_day(high)} ({_kcal(daily[high])}); "
                     f"lowest logged day: {_day(low)} ({_kcal(daily[low])})")

    facts.append(f"Days logged: {len(daily)} of {window}")

    counts = df.groupby("food_name").size().sort_index().sort_values(ascending=False, kind="stable")
    food, n = counts.index[0], int(counts.iloc[0])           # a tie gives the first name in alphabetical order
    facts.append(f"Most frequent food: {food} ({n} {'entry' if n == 1 else 'entries'})")
    return facts


def empty_period_message(days, has_other_data):
    """Friendly sentence for a period without meals."""
    if not has_other_data:
        return "No meals recorded yet. Log your first meal to see your nutrition overview."
    where = "in this period" if days is None else f"in the last {days} days"
    hint = "Try /dashboard 30 or /dashboard all." if days in (None, 7) else "Try /dashboard all."
    return f"No meals recorded {where}. {hint}"


# ---------------------------------------------------------------- target, macros and protein per kg
def _round_half_up(value, places=0):
    step = Decimal(1).scaleb(-places)
    return Decimal(str(value)).quantize(step, rounding=ROUND_HALF_UP)


def percent_of(part, whole):
    """part as a whole percentage of `whole` (half up); None when `whole` is not positive."""
    if not whole or whole <= 0:
        return None
    return int(_round_half_up(part / whole * 100))


def valid_weight(value):
    """The weight in kg as a float, or None when it is missing or not a sensible number."""
    try:
        weight = float(value)
    except (TypeError, ValueError):
        return None
    if isinstance(value, bool) or not math.isfinite(weight) or not 20 <= weight <= 400:
        return None
    return weight


def today_progress(df, target, today=None):
    """(calories eaten today, percentage of the target). Percentage is None without a target."""
    today = today or today_berlin()
    eaten = float(df.loc[df["day"] == today, "calories_kcal"].sum()) if not df.empty else 0.0
    return eaten, percent_of(eaten, target)


def macro_split(df):
    """Protein, carbohydrates and fat as % of their calories (4, 4 and 9 kcal per gram).

    Returns {"kcal": {name: kcal}, "percent": {name: %, one decimal}} or None when there are no macro calories.
    """
    if df.empty:
        return None
    kcal = {name: float(df[name].sum()) * factor for name, factor in KCAL_PER_GRAM.items()}
    total = sum(kcal.values())
    if total <= 0:
        return None
    return {"kcal": kcal, "percent": {name: float(_round_half_up(value / total * 100, 1)) for name, value in kcal.items()}}


def protein_per_kg(df, weight_kg):
    """(grams of protein per kg of body weight per logged day, average protein g per logged day).

    None when there is no data or no valid weight.
    """
    weight = valid_weight(weight_kg)
    if df.empty or weight is None:
        return None
    average = float(df["protein_g"].sum()) / df["day"].nunique()
    return average / weight, average
