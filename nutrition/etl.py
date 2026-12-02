import csv
import json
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


# Load all food records dynamically
def load_food_dataset():
    with DATASET_PATH.open(
        encoding="utf-8-sig", newline=""
    ) as file:
        return list(csv.DictReader(file))


# Normalize food names for matching
def normalize(text):
    """Normalize food names and remove punctuation."""
    return " ".join(
        re.findall(r"\w+", text.lower())
    )


def singularize(word):
    """Convert common plural food words to singular."""

    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"

    if len(word) > 4 and word.endswith(
        ("ches", "shes", "xes", "oes", "sses")
    ):
        return word[:-2]

    if len(word) > 3 and word.endswith("s"):
        if not word.endswith(("ss", "us", "is")):
            return word[:-1]

    return word


# Match user food with dataset
def match_food(food_name, dataset):
    """Match food using exact and normalized tokens."""

    query = normalize(food_name)

    if not query:
        return []

    # Priority 1: Exact food name matching
    exact = [
        row for row in dataset
        if normalize(row["food_name"]) == query
    ]

    if exact:
        return exact

    # Priority 2: Singular and plural token matching
    query_tokens = {
        singularize(word)
        for word in query.split()
    }

    matches = []

    for row in dataset:
        food_tokens = {
            singularize(word)
            for word in normalize(
                row["food_name"]
            ).split()
        }

        if query_tokens.issubset(food_tokens):
            matches.append(row)

    return matches


# Extract multiple food snippets
def extract_snippets(raw_text):
    snippets = []

    meal_pattern = (
        r"(.*?)\s+for\s+"
        r"(breakfast|lunch|dinner|snack)\b"
    )

    for match in re.finditer(
        meal_pattern,
        raw_text,
        re.IGNORECASE | re.DOTALL,
    ):
        food_text, meal = match.groups()

        food_text = re.sub(
            r"^[\s,.;]+", "", food_text
        )

        food_text = re.sub(
            r"^(?:and\s+)?(?:I\s+)?"
            r"(?:ate|had|consumed|eat)\s+",
            "",
            food_text,
            flags=re.IGNORECASE,
        )

        food_text = re.sub(
            r"^and\s+",
            "",
            food_text,
            flags=re.IGNORECASE,
        )

        food_items = re.split(
            r"\s+and\s+|;\s*|,\s*(?=\d)",
            food_text,
            flags=re.IGNORECASE,
        )

        for item in food_items:
            item = item.strip(" ,.;\n")

            if not item:
                continue

            quantity_match = re.match(
                r"^(-?\d+(?:\.\d+)?)\s*"
                r"(kg|grams?|g)\b"
                r"\s*(?:of\s+)?(.+)$",
                item,
                re.IGNORECASE,
            )

            if quantity_match:
                amount, unit, food = (
                    quantity_match.groups()
                )

                quantity = Decimal(amount)

                if unit.lower() == "kg":
                    quantity *= 1000

                if quantity <= 0:
                    raise ValueError(
                        "Quantity must be positive."
                    )

            else:
                quantity = None

                food = re.sub(
                    r"^(a|an|some)\s+",
                    "",
                    item,
                    flags=re.IGNORECASE,
                )

            snippets.append({
                "meal_type": meal.lower(),
                "food_name": food.strip(),
                "quantity_g": quantity,
            })

    if not snippets:
        raise ValueError(
            "No valid food snippets found."
        )

    return snippets


# Calculate all nutritional values
def calculate_nutrition(snippet, dataset):
    matches = match_food(
        snippet["food_name"], dataset
    )

    snippet["food_id"] = None

    for field in NUTRIENT_FIELDS:
        snippet[field] = None

    if not matches:
        snippet["status"] = "food_not_found"
        return snippet

    if len(matches) > 1:
        snippet["status"] = "ambiguous_food"

        snippet["options"] = [
            row["food_name"] for row in matches
        ]

        return snippet

    row = matches[0]

    snippet["food_id"] = int(row["food_id"])
    snippet["food_name"] = row["food_name"]

    if snippet["quantity_g"] is None:
        snippet["status"] = "quantity_required"
        return snippet

    serving_size = Decimal(
        row["serving_size_g"]
    )

    factor = (
        snippet["quantity_g"] / serving_size
    )

    for field in NUTRIENT_FIELDS:
        snippet[field] = (
            Decimal(row[field]) * factor
        ).quantize(
            Decimal("0.01"),
            rounding=ROUND_HALF_UP,
        )

    snippet["status"] = "calculated"

    return snippet


# Process dynamic user input
def process_user_input(raw_text):
    dataset = load_food_dataset()
    snippets = extract_snippets(raw_text)

    return [
        calculate_nutrition(snippet, dataset)
        for snippet in snippets
    ]

# Convert Decimal values into JSON-compatible values
def json_converter(value):
    """Convert Decimal objects for JSON serialization."""

    if isinstance(value, Decimal):
        return float(value)

    raise TypeError(
        f"Unsupported type: {type(value).__name__}"
    )


# Generate structured output for AI Agent
def process_for_ai_agent(raw_text):
    """Return structured nutrition data for AI integration."""

    snippets = process_user_input(raw_text)

    calculated = [
        snippet
        for snippet in snippets
        if snippet["status"] == "calculated"
    ]

    totals = {
        field: sum(
            (
                snippet[field]
                for snippet in calculated
            ),
            Decimal("0.00"),
        )
        for field in NUTRIENT_FIELDS
    }

    result = {
        "raw_input": raw_text,
        "status": (
            "success"
            if len(calculated) == len(snippets)
            else "requires_clarification"
        ),
        "total_meal_categories": len({
            snippet["meal_type"]
            for snippet in snippets
        }),
        "total_food_count": len(snippets),
        "successfully_calculated": len(calculated),
        "pending": len(snippets) - len(calculated),
        "snippets": snippets,
        "nutritional_summary": totals,
    }

    return json.loads(
        json.dumps(
            result,
            default=json_converter,
        )
    )

# Display all generated snippets
def display_snippets(snippets):
    """Display structured nutritional results."""

    print("\n" + "=" * 50)
    print("NUTRITION ETL RESULTS")
    print("=" * 50)

    for index, snippet in enumerate(
        snippets, start=1
    ):
        print(f"\n--- Meal {index} ---")

        for key, value in snippet.items():
            if value is None:
                value = "Unknown"

            print(f"{key}: {value}")

    meal_types = {
        snippet["meal_type"]
        for snippet in snippets
    }

    calculated = sum(
        snippet["status"] == "calculated"
        for snippet in snippets
    )

    print("\n" + "=" * 50)
    print("PROCESSING SUMMARY")
    print("=" * 50)

    print(f"Total Meal Categories: {len(meal_types)}")
    print(f"Total Food Count: {len(snippets)}")
    print(f"Successfully Calculated: {calculated}")
    print(f"Pending: {len(snippets) - calculated}")
    totals = {
        field: sum(
            (
                snippet[field]
                for snippet in snippets
                if snippet["status"] == "calculated"
            ),
            Decimal("0.00"),
        )
        for field in NUTRIENT_FIELDS
    }

    print("\n" + "=" * 50)
    print("TOTAL NUTRITIONAL SUMMARY")
    print("=" * 50)

    print(f"Calories:      {totals['calories_kcal']:.2f} kcal")
    print(f"Protein:       {totals['protein_g']:.2f} g")
    print(f"Carbohydrates: {totals['carbohydrates_g']:.2f} g")
    print(f"Fat:           {totals['fat_g']:.2f} g")
    print(f"Fibre:         {totals['fibre_g']:.2f} g")

    if calculated < len(snippets):
        print("\nNote: Totals exclude pending food items.")
    print("=" * 50)


# Dynamic user input
if __name__ == "__main__":
    print("Nutrition ETL System")
    print(
        f"Available foods: "
        f"{len(load_food_dataset())}"
    )

    while True:
        raw_text = input(
            "\nEnter what you ate "
            "(or type exit): "
        ).strip()

        if raw_text.lower() == "exit":
            break

        try:
            snippets = process_user_input(
                raw_text
            )

            display_snippets(snippets)

        except ValueError as error:
            print("Error:", error)