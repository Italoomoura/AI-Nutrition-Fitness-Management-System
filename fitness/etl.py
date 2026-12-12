"""Exercise dataset loading and reference calorie calculation."""

import csv
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path

DATASET_PATH = Path(__file__).parent / "exercise_met.csv"


def load_exercise_dataset(path=DATASET_PATH):
    """Load exercise records from the MET reference CSV."""
    with Path(path).open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def calculate_burned(row, weight_kg, duration_min):
    """Calculate estimated calories burned using MET × weight × duration / 60."""
    try:
        met = Decimal(str(row["met_value"]))
        weight = Decimal(str(weight_kg))
        duration = Decimal(str(duration_min))
    except (KeyError, TypeError, ValueError, InvalidOperation) as exc:
        raise ValueError("MET, weight and duration must be valid numbers.") from exc

    if not all(value.is_finite() and value > 0 for value in (met, weight, duration)):
        raise ValueError("MET, weight and duration must be positive finite numbers.")

    calories = met * weight * duration / Decimal("60")
    return calories.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
