import json
from pathlib import Path
from collections import Counter

cases = []

# Food names as users may naturally type them,
# alongside canonical singular names expected from the AI.

foods = [
    ("rice", "rice"),
    ("chicken", "chicken"),
    ("beef", "beef"),
    ("fish", "fish"),
    ("banana", "banana"),
    ("apple", "apple"),
    ("orange", "orange"),
    ("potato", "potato"),
    ("carrot", "carrot"),
    ("broccoli", "broccoli"),
    ("spinach", "spinach"),
    ("eggs", "egg"),
    ("bread", "bread"),
    ("milk", "milk"),
    ("yogurt", "yogurt"),
    ("beans", "bean"),
    ("lentils", "lentil"),
    ("tomatoes", "tomato"),
    ("cucumber", "cucumber"),
    ("avocado", "avocado")
]


# 1. VALID MESSAGES: 60 cases

for i in range(60):
    input_food, expected_food = foods[i % len(foods)]

    quantity = 80 + (i * 10)

    cases.append({
        "test_id": f"T07-{i+1:03}",
        "category": "VALID",
        "user_input": f"I ate {quantity}g of {input_food}.",
        "expected_output": [
            {
                "food_name": expected_food,
                "quantity_g": quantity
            }
        ]
    })


# 2. MISSING QUANTITY: 40 cases

missing_phrases = [
    "I ate some {}.",
    "I had {}."
]

for i in range(40):
    input_food, expected_food = foods[i % len(foods)]

    phrase = missing_phrases[i // len(foods)]

    cases.append({
        "test_id": f"T07-{i+61:03}",
        "category": "MISSING_QUANTITY",
        "user_input": phrase.format(input_food),
        "expected_output": [
            {
                "food_name": expected_food,
                "quantity_g": None
            }
        ]
    })


# 3. VAGUE QUANTITIES: 40 cases

vague_amounts = [
    "a bowl of",
    "a plate of",
    "a handful of",
    "a cup of",
    "a spoonful of",
    "a small portion of",
    "a large serving of",
    "a little",
    "one serving of",
    "a few pieces of",
    "a side of",
    "a helping of",
    "a small bowl of",
    "a large bowl of",
    "a small plate of",
    "a big portion of",
    "a bit of",
    "a serving of",
    "a small amount of",
    "a large amount of"
]

for i in range(40):
    # every vague phrase is used twice, with a different food each time
    input_food, expected_food = foods[(i + i // len(vague_amounts)) % len(foods)]

    amount = vague_amounts[i % len(vague_amounts)]

    cases.append({
        "test_id": f"T07-{i+101:03}",
        "category": "VAGUE_QUANTITY",
        "user_input": f"I ate {amount} {input_food}.",
        "expected_output": [
            {
                "food_name": expected_food,
                "quantity_g": None
            }
        ]
    })


# 4. MULTIPLE FOODS: 30 cases

for i in range(30):
    input_food1, expected_food1 = foods[i % len(foods)]
    input_food2, expected_food2 = foods[(i + 5) % len(foods)]

    quantity1 = 80 + (i * 5)
    quantity2 = 120 + (i * 3)

    cases.append({
        "test_id": f"T07-{i+141:03}",
        "category": "MULTIPLE_FOODS",
        "user_input": (
            f"I ate {quantity1}g of {input_food1} "
            f"and {quantity2}g of {input_food2}."
        ),
        "expected_output": [
            {
                "food_name": expected_food1,
                "quantity_g": quantity1
            },
            {
                "food_name": expected_food2,
                "quantity_g": quantity2
            }
        ]
    })


# 5. UNRELATED MESSAGES: 30 cases

unrelated_messages = [
    "What is the weather today?",
    "Tell me a joke.",
    "How do I reset my password?",
    "What time is it?",
    "Explain machine learning.",
    "Who won the football match?",
    "How do I create a database?",
    "Write a Python program.",
    "Where is the nearest supermarket?",
    "What is artificial intelligence?",
    "Explain the difference between Python and Java.",
    "How can I improve my computer skills?",
    "What is the capital of Germany?",
    "Tell me about data science.",
    "How do I create an Excel spreadsheet?",
    "What are the benefits of cloud computing?",
    "Explain how the internet works.",
    "Who invented the computer?",
    "What is a database schema?",
    "How do I install VS Code?",
    "Tell me a story about a dog.",
    "What is the meaning of statistics?",
    "How do I write a professional email?",
    "Explain supervised learning.",
    "What is the latest technology news?",
    "How can I improve my English?",
    "What is the difference between RAM and ROM?",
    "Give me five interview questions.",
    "How does a search engine work?",
    "Explain artificial neural networks."
]

for i, message in enumerate(unrelated_messages):
    cases.append({
        "test_id": f"T07-{i+171:03}",
        "category": "UNRELATED",
        "user_input": message,
        "expected_output": []
    })


# VALIDATION

test_ids = [case["test_id"] for case in cases]
inputs = [case["user_input"] for case in cases]

assert len(cases) == 200
assert len(set(test_ids)) == 200
assert len(set(inputs)) == 200

# Verify category distribution

category_counts = Counter(
    case["category"] for case in cases
)

expected_counts = {
    "VALID": 60,
    "MISSING_QUANTITY": 40,
    "VAGUE_QUANTITY": 40,
    "MULTIPLE_FOODS": 30,
    "UNRELATED": 30
}

assert dict(category_counts) == expected_counts


# SAVE TEST CASES

output_file = Path(__file__).parent / "ai_cases.json"

with output_file.open("w", encoding="utf-8") as file:
    json.dump(
        {"test_cases": cases},
        file,
        indent=4,
        ensure_ascii=False
    )


# DISPLAY SUMMARY

print("\nT07 TEST DATA GENERATION SUMMARY")
print("--------------------------------")

print(f"Total test cases: {len(cases)}")
print(f"Unique test IDs: {len(set(test_ids))}")
print(f"Unique user inputs: {len(set(inputs))}")

for category, count in expected_counts.items():
    print(f"{category}: {count}")

print("\nValidation: PASSED")
print(f"Saved to: {output_file}")