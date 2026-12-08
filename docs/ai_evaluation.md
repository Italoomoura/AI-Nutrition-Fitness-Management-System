# AI Output Evaluation

## Running the Evaluation

Run the full evaluation:

```bash
python tests/evaluate_ai.py
```

Run a limited number of test cases:

```bash
python tests/evaluate_ai.py --limit 10
```

The `--limit` option evaluates only the first N test cases. This is useful for quick testing without running the entire dataset.

Control the delay between Gemini requests:

```bash
python tests/evaluate_ai.py --limit 10 --delay 1
```

The `--delay` option specifies the waiting time in seconds between requests. Its default value is 5 seconds.

---


- Model: Gemini (gemini-3.5-flash-lite)
- Date: 2026-12-05 20:30:40
- Total test cases: 200
- Passed: 182
- AI output failures: 18
- API errors: 0
- Successfully evaluated responses: 200
- Exact-match accuracy: 91.00%
- Schema-valid responses: 200
- Schema-valid rate: 100.00%
- Prompt version: 54d683e40183
- Average input tokens per request: 185.94
- Average output tokens per request: 29.02
- Total input tokens: 37188
- Total output tokens: 5804

## AI Output Failures

### T07-016
- Category: VALID
- Expected output: `[{"food_name": "beans", "quantity_g": 250}]`
- Actual output: `[{"food_name": "bean", "quantity_g": 250}]`
- Raw AI response: `"[\n  {\n    \"food_name\": \"bean\",\n    \"quantity_g\": 250\n  }\n]"`
- Error: Output did not match expected result

### T07-017
- Category: VALID
- Expected output: `[{"food_name": "lentils", "quantity_g": 260}]`
- Actual output: `[{"food_name": "lentil", "quantity_g": 260}]`
- Raw AI response: `"[\n  {\n    \"food_name\": \"lentil\",\n    \"quantity_g\": 260\n  }\n]"`
- Error: Output did not match expected result

### T07-036
- Category: VALID
- Expected output: `[{"food_name": "beans", "quantity_g": 450}]`
- Actual output: `[{"food_name": "bean", "quantity_g": 450}]`
- Raw AI response: `"[\n  {\n    \"food_name\": \"bean\",\n    \"quantity_g\": 450\n  }\n]"`
- Error: Output did not match expected result

### T07-037
- Category: VALID
- Expected output: `[{"food_name": "lentils", "quantity_g": 460}]`
- Actual output: `[{"food_name": "lentil", "quantity_g": 460}]`
- Raw AI response: `"[\n  {\n    \"food_name\": \"lentil\",\n    \"quantity_g\": 460\n  }\n]"`
- Error: Output did not match expected result

### T07-056
- Category: VALID
- Expected output: `[{"food_name": "beans", "quantity_g": 650}]`
- Actual output: `[{"food_name": "bean", "quantity_g": 650}]`
- Raw AI response: `"[\n  {\n    \"food_name\": \"bean\",\n    \"quantity_g\": 650\n  }\n]"`
- Error: Output did not match expected result

### T07-057
- Category: VALID
- Expected output: `[{"food_name": "lentils", "quantity_g": 660}]`
- Actual output: `[{"food_name": "lentil", "quantity_g": 660.0}]`
- Raw AI response: `"[\n  {\n    \"food_name\": \"lentil\",\n    \"quantity_g\": 660.0\n  }\n]"`
- Error: Output did not match expected result

### T07-076
- Category: MISSING_QUANTITY
- Expected output: `[{"food_name": "beans", "quantity_g": null}]`
- Actual output: `[{"food_name": "bean", "quantity_g": null}]`
- Raw AI response: `"[\n  {\n    \"food_name\": \"bean\",\n    \"quantity_g\": null\n  }\n]"`
- Error: Output did not match expected result

### T07-077
- Category: MISSING_QUANTITY
- Expected output: `[{"food_name": "lentils", "quantity_g": null}]`
- Actual output: `[{"food_name": "lentil", "quantity_g": null}]`
- Raw AI response: `"[\n  {\n    \"food_name\": \"lentil\",\n    \"quantity_g\": null\n  }\n]"`
- Error: Output did not match expected result

### T07-096
- Category: MISSING_QUANTITY
- Expected output: `[{"food_name": "beans", "quantity_g": null}]`
- Actual output: `[{"food_name": "bean", "quantity_g": null}]`
- Raw AI response: `"[\n  {\n    \"food_name\": \"bean\",\n    \"quantity_g\": null\n  }\n]"`
- Error: Output did not match expected result

### T07-097
- Category: MISSING_QUANTITY
- Expected output: `[{"food_name": "lentils", "quantity_g": null}]`
- Actual output: `[{"food_name": "lentil", "quantity_g": null}]`
- Raw AI response: `"[\n  {\n    \"food_name\": \"lentil\",\n    \"quantity_g\": null\n  }\n]"`
- Error: Output did not match expected result

### T07-116
- Category: VAGUE_QUANTITY
- Expected output: `[{"food_name": "beans", "quantity_g": null}]`
- Actual output: `[{"food_name": "bean", "quantity_g": null}]`
- Raw AI response: `"[\n  {\n    \"food_name\": \"bean\",\n    \"quantity_g\": null\n  }\n]"`
- Error: Output did not match expected result

### T07-117
- Category: VAGUE_QUANTITY
- Expected output: `[{"food_name": "lentils", "quantity_g": null}]`
- Actual output: `[{"food_name": "lentil", "quantity_g": null}]`
- Raw AI response: `"[\n  {\n    \"food_name\": \"lentil\",\n    \"quantity_g\": null\n  }\n]"`
- Error: Output did not match expected result

### T07-136
- Category: VAGUE_QUANTITY
- Expected output: `[{"food_name": "beans", "quantity_g": null}]`
- Actual output: `[{"food_name": "bean", "quantity_g": null}]`
- Raw AI response: `"[\n  {\n    \"food_name\": \"bean\",\n    \"quantity_g\": null\n  }\n]"`
- Error: Output did not match expected result

### T07-137
- Category: VAGUE_QUANTITY
- Expected output: `[{"food_name": "lentils", "quantity_g": null}]`
- Actual output: `[{"food_name": "lentil", "quantity_g": null}]`
- Raw AI response: `"[\n  {\n    \"food_name\": \"lentil\",\n    \"quantity_g\": null\n  }\n]"`
- Error: Output did not match expected result

### T07-151
- Category: MULTIPLE_FOODS
- Expected output: `[{"food_name": "spinach", "quantity_g": 150}, {"food_name": "beans", "quantity_g": 200}]`
- Actual output: `[{"food_name": "spinach", "quantity_g": 150}, {"food_name": "bean", "quantity_g": 200}]`
- Raw AI response: `"[\n  {\n    \"food_name\": \"spinach\",\n    \"quantity_g\": 150\n  },\n  {\n    \"food_name\": \"bean\",\n    \"quantity_g\": 200\n  }\n]"`
- Error: Output did not match expected result

### T07-152
- Category: MULTIPLE_FOODS
- Expected output: `[{"food_name": "egg", "quantity_g": 155}, {"food_name": "lentils", "quantity_g": 205}]`
- Actual output: `[{"food_name": "egg", "quantity_g": 155}, {"food_name": "lentil", "quantity_g": 205}]`
- Raw AI response: `"[\n  {\n    \"food_name\": \"egg\",\n    \"quantity_g\": 155\n  },\n  {\n    \"food_name\": \"lentil\",\n    \"quantity_g\": 205\n  }\n]"`
- Error: Output did not match expected result

### T07-156
- Category: MULTIPLE_FOODS
- Expected output: `[{"food_name": "beans", "quantity_g": 175}, {"food_name": "rice", "quantity_g": 225}]`
- Actual output: `[{"food_name": "bean", "quantity_g": 175}, {"food_name": "rice", "quantity_g": 225}]`
- Raw AI response: `"[\n  {\n    \"food_name\": \"bean\",\n    \"quantity_g\": 175\n  },\n  {\n    \"food_name\": \"rice\",\n    \"quantity_g\": 225\n  }\n]"`
- Error: Output did not match expected result

### T07-157
- Category: MULTIPLE_FOODS
- Expected output: `[{"food_name": "lentils", "quantity_g": 180}, {"food_name": "chicken", "quantity_g": 230}]`
- Actual output: `[{"food_name": "lentil", "quantity_g": 180.0}, {"food_name": "chicken", "quantity_g": 230.0}]`
- Raw AI response: `"[\n  {\n    \"food_name\": \"lentil\",\n    \"quantity_g\": 180.0\n  },\n  {\n    \"food_name\": \"chicken\",\n    \"quantity_g\": 230.0\n  }\n]"`
- Error: Output did not match expected result


## API Errors



### Evaluation Findings

The evaluation achieved 91% exact-match accuracy and 100% schema validity across 200 synthetic test cases.

Eighteen cases failed exact matching because the AI returned singular food names ("bean" and "lentil") instead of the expected plural forms ("beans" and "lentils").

The extracted quantities remained correct in these cases. This indicates a food-name normalisation inconsistency rather than a quantity extraction or JSON formatting problem.

The naming convention should be reviewed during integration with the nutrition database. The expected outputs and evaluation criteria were retained to preserve the integrity of the evaluation.