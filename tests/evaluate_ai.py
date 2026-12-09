import argparse
import json
import time
import hashlib
import sys
from pathlib import Path
from unittest import case

ROOT_DIR = Path(__file__).resolve().parents[1]

if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from google import genai
from google.genai import types

import config
from assistant.assistant import SYSTEM_PROMPT, parse_items
from nutrition.etl import normalize, singularize


PROMPT_VERSION = hashlib.sha256(
    SYSTEM_PROMPT.encode("utf-8")
).hexdigest()[:12]


BASE_DIR = Path(__file__).parent

CASES_FILE = BASE_DIR / "ai_cases.json"
EDGE_CASES_FILE = BASE_DIR / "ai_edge_cases.json"

RESULTS_FILE = BASE_DIR.parent / "docs" / "ai_evaluation.md"


def food_key(item):
    """Create a consistent comparison key for a food item."""
    name = " ".join(
        singularize(word)
        for word in normalize(item["food_name"]).split()
    )

    return name, item["quantity_g"]


def exact_match(expected, actual):
    """Compare food outputs regardless of order, case or common plurals."""
    expected_items = sorted(food_key(item) for item in expected)
    actual_items = sorted(food_key(item) for item in actual)

    return expected_items == actual_items


def schema_is_valid(raw_output):
    """Check the required JSON structure and data types."""
    try:
        data = json.loads(raw_output)

        if not isinstance(data, list) or len(data) > 30:
            return False

        for item in data:
            if not isinstance(item, dict):
                return False

            if set(item.keys()) != {"food_name", "quantity_g"}:
                return False

            if not isinstance(item["food_name"], str) or not item["food_name"].strip():
                return False

            quantity = item["quantity_g"]

            if isinstance(quantity, bool):
                return False

            if quantity is not None and not isinstance(quantity, (int, float)):
                return False

        return True

    except (json.JSONDecodeError, TypeError):
        return False


def evaluate_with_gemini(user_input):
    """Call Gemini with retries for temporary server errors."""

    client = genai.Client(api_key=config.GEMINI_API_KEY)

    for attempt in range(3):
        try:
            response = client.models.generate_content(
                model=config.GEMINI_MODEL,
                contents=user_input,
                config=types.GenerateContentConfig(
                    system_instruction=SYSTEM_PROMPT,
                    response_mime_type="application/json",
                    temperature=0,
                ),
            )

            raw_output = response.text

            if not raw_output or not raw_output.strip():
                raise ValueError("Empty AI response")

            usage = response.usage_metadata

            input_tokens = usage.prompt_token_count if usage else 0
            output_tokens = usage.candidates_token_count if usage else 0

            return raw_output, input_tokens, output_tokens

        except Exception as error:
            error_message = str(error)

            # Do not retry quota or rate-limit errors.
            if "429" in error_message or "RESOURCE_EXHAUSTED" in error_message:
                print(f"Gemini quota or rate-limit error: {error_message}")
                raise

            # Retry temporary server errors.
            if "503" in error_message or "UNAVAILABLE" in error_message:
                if attempt < 2:
                    wait_time = 2 ** (attempt + 1)

                    print(f"Gemini temporarily unavailable: {error_message}")
                    print(f"Retrying in {wait_time} seconds...")

                    time.sleep(wait_time)
                    continue

            raise
def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Number of test cases to evaluate"
    )

    parser.add_argument(
        "--delay",
        type=float,
        default=5.0,
        help="Seconds to wait between Gemini requests (default: 5)"
    )

    parser.add_argument(
        "--edge-only",
        action="store_true",
        help="Evaluate only the additional edge cases"
    )

    args = parser.parse_args()

    if args.delay < 0:
        parser.error("--delay cannot be negative")

        # Load the original test cases
    with CASES_FILE.open(encoding="utf-8") as file:
        base_cases = json.load(file)["test_cases"]


    # Load additional edge cases
    with EDGE_CASES_FILE.open(encoding="utf-8") as file:
        edge_cases = json.load(file)["test_cases"]


    # Select evaluation dataset
    if args.edge_only:
        cases = edge_cases
    else:
        cases = base_cases + edge_cases


    # Validate unique test IDs
    test_ids = [case["test_id"] for case in cases]

    if len(test_ids) != len(set(test_ids)):
        raise ValueError("Duplicate test IDs detected.")


    print(f"Original test cases: {len(base_cases)}")
    print(f"Additional edge cases: {len(edge_cases)}")
    print(f"Selected evaluation cases: {len(cases)}")

    if args.limit is not None:
        if args.limit < 1:
            parser.error("--limit must be at least 1")
        cases = cases[:args.limit]

    results = []
    
    passed = 0
    schema_valid_count = 0
    failed_cases = []
    api_errors = []
    total_input_tokens = 0
    total_output_tokens = 0
    token_requests = 0

    for case in cases:
        try:
            raw_output, input_tokens, output_tokens = evaluate_with_gemini(
                case["user_input"]
            )

            total_input_tokens += input_tokens
            total_output_tokens += output_tokens
            token_requests += 1

            schema_valid = schema_is_valid(raw_output)

            if schema_valid:
                schema_valid_count += 1

            actual = parse_items(raw_output)
            expected = case["expected_output"]

            success = exact_match(expected, actual)

            if success:
                passed += 1
            else:
                failed_cases.append(case["test_id"])

                print("\n--- FAILURE DETAILS ---")
                print("Test ID:", case["test_id"])
                print("Category:", case["category"])
                print("Input:", case["user_input"])
                print("Expected:", json.dumps(expected))
                print("Actual:", json.dumps(actual))
                print("Raw AI response:", raw_output)
                print("-----------------------\n")

            results.append({
                "test_id": case["test_id"],
                "category": case["category"],
                "passed": success,
                "expected": expected,
                "actual": actual,
                "raw_output": raw_output
            })

            print(f'{case["test_id"]}: {"PASS" if success else "FAIL"}')

        except Exception as error:
            error_message = str(error)

            if any(code in error_message for code in (
                "429",
                "RESOURCE_EXHAUSTED",
                "503",
                "UNAVAILABLE"
            )):
                api_errors.append({
                    "test_id": case["test_id"],
                    "error": error_message
                })
            else:
                failed_cases.append(case["test_id"])

            results.append({
                "test_id": case["test_id"],
                "category": case["category"],
                "passed": False,
                "error": error_message
            })

        if args.delay:
            time.sleep(args.delay)

    total = len(cases)

    evaluated_count = token_requests

    accuracy = (
        passed / evaluated_count * 100
        if evaluated_count else 0
    )


    category_stats = {}

    api_error_ids = {
        error["test_id"] for error in api_errors
    }

    for result in results:
        if result["test_id"] in api_error_ids:
            continue

        category = result["category"]

        if category not in category_stats:
            category_stats[category] = {
                "passed": 0,
                "total": 0
            }

        category_stats[category]["total"] += 1

        if result["passed"]:
            category_stats[category]["passed"] += 1


    schema_valid_rate = (
        schema_valid_count / token_requests * 100
        if token_requests else 0
    )

    average_input_tokens = (
        total_input_tokens / token_requests
        if token_requests else 0
    )

    average_output_tokens = (
        total_output_tokens / token_requests
        if token_requests else 0
    )

    report = [
        "# AI Output Evaluation",
        "",
        "## Running the Evaluation",
        "",
        "Run the full evaluation:",
        "```bash",
        "python tests/evaluate_ai.py",
        "```",
        "",
        "Run a limited number of test cases:",
        "```bash",
        "python tests/evaluate_ai.py --limit 10",
        "```",
        "",
        "The `--limit` option evaluates only the first N test cases. "
        "This is useful for quick testing without running the entire dataset.",
        "",
        "Control the delay between Gemini requests:",
        "```bash",
        "python tests/evaluate_ai.py --limit 10 --delay 1",
        "```",
        "",
        "The `--delay` option specifies the waiting time in seconds "
        "between requests. Its default value is 5 seconds.",
        "",
        f"- Model: Gemini ({config.GEMINI_MODEL})",
        f"- Date: {time.strftime('%Y-%m-%d %H:%M:%S')}",
        f"- Total test cases: {total}",
        f"- Passed: {passed}",
        f"- AI output failures: {len(failed_cases)}",
        f"- API errors: {len(api_errors)}",
        f"- Successfully evaluated responses: {evaluated_count}",
        f"- Exact-match accuracy: {accuracy:.2f}%",
        f"- Schema-valid responses: {schema_valid_count}",
        f"- Schema-valid rate: {schema_valid_rate:.2f}%",
        f"- Prompt version: {PROMPT_VERSION}",
        f"- Average input tokens per request: {average_input_tokens:.2f}",
        f"- Average output tokens per request: {average_output_tokens:.2f}",
        f"- Total input tokens: {total_input_tokens}",
        f"- Total output tokens: {total_output_tokens}",
        "",
        "## AI Output Failures",
        ""
    ]

    report.extend([
        "## Accuracy by Category",
        ""
    ])

    for category, stats in sorted(category_stats.items()):
        category_accuracy = (
            stats["passed"] / stats["total"] * 100
            if stats["total"] else 0
        )

        report.append(
            f"- **{category}**: {stats['passed']}/{stats['total']} "
            f"({category_accuracy:.2f}%)"
        )

    report.append("")

    for result in results:
        if result["test_id"] in failed_cases:
            report.extend([
                f"### {result['test_id']}",
                f"- Category: {result['category']}",
                f"- Expected output: `{json.dumps(result.get('expected'))}`",
                f"- Actual output: `{json.dumps(result.get('actual'))}`",
                f"- Raw AI response: `{json.dumps(result.get('raw_output', 'Not available'))}`",
                f"- Error: {result.get('error', 'Output did not match expected result')}",
                ""
            ])

    report.extend([
        "",
        "## API Errors",
        ""
    ])

    for error in api_errors:
        report.append(
            f"- **{error['test_id']}** | {error['error']}"
        )

    if args.limit is None:
        RESULTS_FILE.parent.mkdir(parents=True, exist_ok=True)
        RESULTS_FILE.write_text("\n".join(report), encoding="utf-8")
        print(f"Report saved to: {RESULTS_FILE}")
    else:
        print("\nLimited evaluation completed. Full report was not overwritten.")

    print("\nEVALUATION SUMMARY")
    print(f"Total cases: {total}")
    print(f"Passed: {passed}")
    print(f"AI output failures: {len(failed_cases)}")
    print(f"API errors: {len(api_errors)}")
    print(f"Successfully evaluated: {evaluated_count}")
    print(f"Accuracy: {accuracy:.2f}%")


if __name__ == "__main__":
    main()