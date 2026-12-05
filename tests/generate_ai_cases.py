import json
from pathlib import Path


cases = []

foods = [
    "rice", "chicken", "beef", "fish", "banana",
    "apple", "orange", "potato", "carrot", "broccoli",
    "spinach", "egg", "bread", "milk", "yogurt",
    "beans", "lentils", "tomato", "cucumber", "avocado"
]

# 1. VALID MESSAGES: 60 cases
for i in range(60):
    food = foods[i % len(foods)]
    quantity = 100 + (i * 10)

    cases.append({
        "test_id": f"T07-{i+1:03}",
        "category": "VALID",
        "user_input": f"I ate {quantity}g of {food}.",
        "expected_output": [
            {
                "food_name": food,
                "quantity_g": quantity
            }
        ]
    })


# 2. MISSING QUANTITY: 40 cases
for i in range(40):
    food = foods[i % len(foods)]

    cases.append({
        "test_id": f"T07-{i+61:03}",
        "category": "MISSING_QUANTITY",
        "user_input": f"I ate some {food}.",
        "expected_output": [
            {
                "food_name": food,
                "quantity_g": None
            }
        ]
    })


# 3. VAGUE QUANTITIES: 40 cases
vague_amounts = [
    "a bowl of", "a plate of", "a handful of",
    "a cup of", "a spoon full of", "a small portion of",
    "a large serving of", "some", "a little",
    "one serving of"
]

for i in range(40):
    food = foods[i % len(foods)]
    amount = vague_amounts[i % len(vague_amounts)]

    cases.append({
        "test_id": f"T07-{i+101:03}",
        "category": "VAGUE_QUANTITY",
        "user_input": f"I ate {amount} {food}.",
        "expected_output": [
            {
                "food_name": food,
                "quantity_g": None
            }
        ]
    })


# 4. MULTIPLE FOODS: 30 cases
for i in range(30):
    food1 = foods[i % len(foods)]
    food2 = foods[(i + 5) % len(foods)]
    quantity1 = 100 + i * 5
    quantity2 = 150 + i * 5

    cases.append({
        "test_id": f"T07-{i+141:03}",
        "category": "MULTIPLE_FOODS",
        "user_input": (
            f"I ate {quantity1}g of {food1} "
            f"and {quantity2}g of {food2}."
        ),
        "expected_output": [
            {
                "food_name": food1,
                "quantity_g": quantity1
            },
            {
                "food_name": food2,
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
    "What is artificial intelligence?"
]

for i in range(30):
    message = unrelated_messages[i % len(unrelated_messages)]

    cases.append({
        "test_id": f"T07-{i+171:03}",
        "category": "UNRELATED",
        "user_input": message,
        "expected_output": []
    })


# Save the test cases
output_file = Path(__file__).parent / "ai_cases.json"

with output_file.open("w", encoding="utf-8") as file:
    json.dump(
        {"test_cases": cases},
        file,
        indent=4,
        ensure_ascii=False
    )

print(f"Generated {len(cases)} test cases.")

for category in [
    "VALID",
    "MISSING_QUANTITY",
    "VAGUE_QUANTITY",
    "MULTIPLE_FOODS",
    "UNRELATED"
]:
    count = sum(1 for case in cases if case["category"] == category)
    print(f"{category}: {count}")

print(f"Saved to: {output_file}")