"""Food dataset loading, name matching and the reference nutrient calculation.

Based on the prototype by M2. What changed: the regular-expression extraction of
foods from the sentence was removed (the AI Agent does that now) and the display
code moved to main.py. The calculation here is the *reference*: the stored
procedure in database/schema.sql must give the same numbers (tests compare them).
"""
import csv
import re
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

DATASET_PATH = Path(__file__).parent / "food_nutrition.csv"

NUTRIENT_FIELDS = [
    "calories_kcal",
    "protein_g",
    "carbohydrates_g",
    "fat_g",
    "fibre_g",
]


def load_food_dataset(path=DATASET_PATH):
    """Load all food records from the CSV (used by setup_db.py and the tests)."""
    with Path(path).open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def normalize(text):
    """Lower case and remove punctuation."""
    return " ".join(re.findall(r"\w+", text.lower()))


def singularize(word):
    """Convert common plural food words to singular."""
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 4 and word.endswith(("ches", "shes", "xes", "oes", "sses")):
        return word[:-2]
    if len(word) > 3 and word.endswith("s"):
        if not word.endswith(("ss", "us", "is")):
            return word[:-1]
    return word


def match_food(food_name, dataset, name_key="food_name"):
    """Return the dataset rows that match the name: [] (not found), one row, or several (ambiguous).

    `dataset` is a list of dicts with at least the name column (CSV rows or database rows).
    name_key is "food_name" for foods and "exercise_name" for exercises (see match_exercise).
    """
    query = normalize(food_name)
    if not query:
        return []

    # Priority 1: exact name
    exact = [row for row in dataset if normalize(row[name_key]) == query]
    if exact:
        return exact

    # Priority 2: all query words (singular/plural) appear in the food name
    query_tokens = {singularize(w) for w in query.split()}
    matches = []
    for row in dataset:
        food_tokens = {singularize(w) for w in normalize(row[name_key]).split()}
        if query_tokens.issubset(food_tokens):
            matches.append(row)
    return matches


def match_exercise(exercise_name, exercises):
    """Same matching rules as match_food, on rows with exercise_id and exercise_name."""
    return match_food(exercise_name, exercises, name_key="exercise_name")


def calculate_nutrients(row, quantity_g):
    """Reference calculation: value = quantity / serving_size x reference value, 2 decimals, half up."""
    quantity = Decimal(str(quantity_g))
    if quantity <= 0:
        raise ValueError("Quantity must be positive.")
    factor = quantity / Decimal(str(row["serving_size_g"]))
    return {
        field: (Decimal(str(row[field])) * factor).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        for field in NUTRIENT_FIELDS
    }


def calculate_burned(met_value, weight_kg, duration_min):
    """Reference calculation: kcal = MET x weight (kg) x duration (min) / 60, 2 decimals, half up."""
    met, weight, minutes = Decimal(str(met_value)), Decimal(str(weight_kg)), Decimal(str(duration_min))
    if met <= 0 or weight <= 0 or minutes <= 0:
        raise ValueError("MET, weight and duration must be positive.")
    return (met * weight * minutes / Decimal(60)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)