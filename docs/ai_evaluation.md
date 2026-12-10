# AI Output Evaluation

Scope: synthetic set + edge cases

## How to run

```bash
python tests/evaluate_ai.py                # full set, writes docs/ai_evaluation.md
python tests/evaluate_ai.py --edge-only    # edge cases only, writes docs/ai_evaluation_edge_cases.md
python tests/evaluate_ai.py --limit 10     # first 10 cases, nothing is written
python tests/evaluate_ai.py --delay 2      # seconds between requests (default 5)
```

Names are compared in singular lower case and quantities within 1 %. A food-only case passes only if the model also returns no exercises.

## Result

- Model: Gemini (gemini-3.5-flash-lite)
- Date: 2026-12-10 17:28:58
- Prompt version: fcc6cc4a8ada
- Test cases: 218
- Passed: 218
- AI output failures: 0
- API errors (not evaluated): 0
- Evaluated responses: 218
- Exact-match accuracy: 100.00%
- Schema-valid responses: 218 (100.00%)
- Average input tokens per request: 429.19
- Average output tokens per request: 40.17
- Total input tokens: 93564
- Total output tokens: 8756

## Results by task

### Food
- Passed: 209/209
- Accuracy: 100.00%
- Average input tokens: 429.13
- Average output tokens: 40.11
- Total input tokens: 89689
- Total output tokens: 8382

### Exercise
- Passed: 8/8
- Accuracy: 100.00%
- Average input tokens: 429.50
- Average output tokens: 41.12
- Total input tokens: 3436
- Total output tokens: 329

### Mixed
- Passed: 1/1
- Accuracy: 100.00%
- Average input tokens: 439.00
- Average output tokens: 45.00
- Total input tokens: 439
- Total output tokens: 45


## Accuracy by category

- **COUNT_QUANTITY**: 1/1 (100.00%)
- **EXERCISE**: 8/8 (100.00%)
- **MISSING_QUANTITY**: 40/40 (100.00%)
- **MIXED_FOODS**: 1/1 (100.00%)
- **MIXED_INPUT**: 1/1 (100.00%)
- **MULTIPLE_FOODS**: 30/30 (100.00%)
- **NEGATION**: 2/2 (100.00%)
- **PROMPT_INJECTION**: 2/2 (100.00%)
- **UNIT_CONVERSION**: 2/2 (100.00%)
- **UNKNOWN_FOOD**: 1/1 (100.00%)
- **UNRELATED**: 30/30 (100.00%)
- **VAGUE_QUANTITY**: 40/40 (100.00%)
- **VALID**: 60/60 (100.00%)

## AI output failures

None.

## API errors

None.
