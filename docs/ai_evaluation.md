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

- Model: Gemini (gemini-3.5-flash-lite)
- Date: 2026-12-09 12:45:57
- Total test cases: 10
- Passed: 10
- AI output failures: 0
- API errors: 0
- Successfully evaluated responses: 10
- Exact-match accuracy: 100.00%
- Schema-valid responses: 10
- Schema-valid rate: 100.00%
- Prompt version: d044bba94302
- Average input tokens per request: 302.50
- Average output tokens per request: 27.00
- Total input tokens: 3025
- Total output tokens: 270

## AI Output Failures

## Accuracy by Category

- **COUNT_QUANTITY**: 1/1 (100.00%)
- **MIXED_FOODS**: 1/1 (100.00%)
- **MIXED_INPUT**: 1/1 (100.00%)
- **NEGATION**: 2/2 (100.00%)
- **PROMPT_INJECTION**: 2/2 (100.00%)
- **UNIT_CONVERSION**: 2/2 (100.00%)
- **UNKNOWN_FOOD**: 1/1 (100.00%)


## API Errors
