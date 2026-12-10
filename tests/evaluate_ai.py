"""Evaluate the AI extraction (assistant.SYSTEM_PROMPT + Gemini) against the synthetic test set.

    python tests/evaluate_ai.py                 full set (ai_cases.json + ai_edge_cases.json) -> docs/ai_evaluation.md
    python tests/evaluate_ai.py --edge-only     only the edge cases -> docs/ai_evaluation_edge_cases.md
    python tests/evaluate_ai.py --limit 10      first 10 cases, nothing is written
    python tests/evaluate_ai.py --delay 2       seconds between requests (default 5)

A case has "user_input", "expected_output" (the foods) and, optionally, "expected_exercises"
(default: none). Names are compared in singular lower case; quantities and durations within 1 %.
"""
import argparse
import hashlib
import json
import math
import sys
import time
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import config
from assistant.assistant import SYSTEM_PROMPT, AssistantError, parse_items
from nutrition.etl import normalize, singularize

PROMPT_VERSION = hashlib.sha256(SYSTEM_PROMPT.encode("utf-8")).hexdigest()[:12]

BASE_DIR = Path(__file__).parent
CASES_FILE = BASE_DIR / "ai_cases.json"
EDGE_CASES_FILE = BASE_DIR / "ai_edge_cases.json"
FULL_REPORT = BASE_DIR.parent / "docs" / "ai_evaluation.md"
EDGE_REPORT = BASE_DIR.parent / "docs" / "ai_evaluation_edge_cases.md"

TOLERANCE = 0.01          # 1 % on grams and minutes (8 oz = 226.796 g, 227 is fine)
MAX_ITEMS = 30


def _name(text):
    return " ".join(singularize(word) for word in normalize(text).split())


def _same_number(expected, actual):
    if expected is None or actual is None:
        return expected is None and actual is None
    return math.isclose(expected, actual, rel_tol=TOLERANCE, abs_tol=0.01)


def _same_items(expected, actual, name_key, amount_key):
    """Same items regardless of order, case and plurals; amounts within the tolerance."""
    def order(item):
        amount = item[amount_key]
        return _name(item[name_key]), -1 if amount is None else amount

    expected, actual = sorted(expected, key=order), sorted(actual, key=order)
    return len(expected) == len(actual) and all(
        _name(e[name_key]) == _name(a[name_key]) and _same_number(e[amount_key], a[amount_key])
        for e, a in zip(expected, actual)
    )


def case_matches(case, foods, exercises):
    """Foods and exercises must both match (no exercises expected unless the case says so)."""
    return (
        _same_items(case["expected_output"], foods, "food_name", "quantity_g")
        and _same_items(case.get("expected_exercises", []), exercises, "exercise_name", "duration_min")
    )


def _list_is_valid(entries, name_key, amount_key):
    if not isinstance(entries, list) or len(entries) > MAX_ITEMS:
        return False
    for item in entries:
        if not isinstance(item, dict) or set(item) != {name_key, amount_key}:
            return False
        if not isinstance(item[name_key], str) or not item[name_key].strip():
            return False
        amount = item[amount_key]
        if isinstance(amount, bool) or not (amount is None or isinstance(amount, (int, float))):
            return False
    return True


def schema_is_valid(raw_output):
    """The raw model answer must be exactly {"foods": [...], "exercises": [...]} with the agreed keys and types."""
    try:
        data = json.loads(raw_output)
    except (json.JSONDecodeError, TypeError):
        return False
    return (
        isinstance(data, dict)
        and set(data) == {"foods", "exercises"}
        and _list_is_valid(data["foods"], "food_name", "quantity_g")
        and _list_is_valid(data["exercises"], "exercise_name", "duration_min")
    )


def evaluate_with_gemini(user_input):
    """Call Gemini with retries for temporary server errors. Returns (raw_output, input_tokens, output_tokens)."""
    from google import genai
    from google.genai import types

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
            return (
                raw_output,
                usage.prompt_token_count if usage else 0,
                usage.candidates_token_count if usage else 0,
            )
        except Exception as error:
            message = str(error)
            if "429" in message or "RESOURCE_EXHAUSTED" in message:      # quota: do not retry
                print(f"Gemini quota or rate-limit error: {message}")
                raise
            if ("503" in message or "UNAVAILABLE" in message) and attempt < 2:
                wait = 2 ** (attempt + 1)
                print(f"Gemini temporarily unavailable: {message}\nRetrying in {wait} seconds...")
                time.sleep(wait)
                continue
            raise


def is_api_error(message):
    return any(code in message for code in ("429", "RESOURCE_EXHAUSTED", "503", "UNAVAILABLE"))


def load_cases(path):
    with path.open(encoding="utf-8") as file:
        return json.load(file)["test_cases"]


def build_report(*, cases_total, passed, failures, api_errors, evaluated, schema_valid, category_stats,
                 input_tokens, output_tokens, task_stats, scope):
    accuracy = passed / evaluated * 100 if evaluated else 0
    schema_rate = schema_valid / evaluated * 100 if evaluated else 0
    lines = [
        "# AI Output Evaluation",
        "",
        f"Scope: {scope}",
        "",
        "## How to run",
        "",
        "```bash",
        "python tests/evaluate_ai.py                # full set, writes docs/ai_evaluation.md",
        "python tests/evaluate_ai.py --edge-only    # edge cases only, writes docs/ai_evaluation_edge_cases.md",
        "python tests/evaluate_ai.py --limit 10     # first 10 cases, nothing is written",
        "python tests/evaluate_ai.py --delay 2      # seconds between requests (default 5)",
        "```",
        "",
        "Names are compared in singular lower case and quantities within 1 %. "
        "A food-only case passes only if the model also returns no exercises.",
        "",
        "## Result",
        "",
        f"- Model: Gemini ({config.GEMINI_MODEL})",
        f"- Date: {time.strftime('%Y-%m-%d %H:%M:%S')}",
        f"- Prompt version: {PROMPT_VERSION}",
        f"- Test cases: {cases_total}",
        f"- Passed: {passed}",
        f"- AI output failures: {len(failures)}",
        f"- API errors (not evaluated): {len(api_errors)}",
        f"- Evaluated responses: {evaluated}",
        f"- Exact-match accuracy: {accuracy:.2f}%",
        f"- Schema-valid responses: {schema_valid} ({schema_rate:.2f}%)",
        f"- Average input tokens per request: {input_tokens / evaluated if evaluated else 0:.2f}",
        f"- Average output tokens per request: {output_tokens / evaluated if evaluated else 0:.2f}",
        f"- Total input tokens: {input_tokens}",
        f"- Total output tokens: {output_tokens}",
    ]

    lines += ["", "## Results by task", ""]

    for task, stats in task_stats.items():
        task_accuracy = (
            stats["passed"] / stats["total"] * 100
            if stats["total"] else 0
        )

        avg_input = (
            stats["input_tokens"] / stats["total"]
            if stats["total"] else 0
        )

        avg_output = (
            stats["output_tokens"] / stats["total"]
            if stats["total"] else 0
        )

        lines += [
            f"### {task}",
            f"- Passed: {stats['passed']}/{stats['total']}",
            f"- Accuracy: {task_accuracy:.2f}%",
            f"- Average input tokens: {avg_input:.2f}",
            f"- Average output tokens: {avg_output:.2f}",
            f"- Total input tokens: {stats['input_tokens']}",
            f"- Total output tokens: {stats['output_tokens']}",
            "",
        ]
    if api_errors:
        lines += ["", f"**INCOMPLETE RUN: {len(api_errors)} case(s) were not evaluated because of API errors. Run it again.**"]
    lines += ["", "## Accuracy by category", ""]
    for category, stats in sorted(category_stats.items()):
        lines.append(f"- **{category}**: {stats['passed']}/{stats['total']} ({stats['passed'] / stats['total'] * 100:.2f}%)")
    lines += ["", "## AI output failures", ""]
    if not failures:
        lines.append("None.")
    for result in failures:
        lines += [
            f"### {result['test_id']}",
            f"- Category: {result['category']}",
            f"- Input: `{result.get('user_input', '')}`",
            f"- Expected foods: `{json.dumps(result.get('expected'))}`",
            f"- Expected exercises: `{json.dumps(result.get('expected_exercises', []))}`",
            f"- Actual: `{json.dumps(result.get('actual'))}`",
            f"- Raw AI response: `{json.dumps(result.get('raw_output', 'Not available'))}`",
            f"- Error: {result.get('error', 'Output did not match the expected result')}",
            "",
        ]
    lines += ["", "## API errors", ""]
    if not api_errors:
        lines.append("None.")
    for error in api_errors:
        lines.append(f"- **{error['test_id']}** | {error['error']}")
    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--limit", type=int, default=None, help="evaluate only the first N cases (nothing is written)")
    parser.add_argument("--delay", type=float, default=5.0, help="seconds between Gemini requests (default 5)")
    parser.add_argument("--edge-only", action="store_true", help="evaluate only the edge cases")
    args = parser.parse_args(argv)
    if args.delay < 0:
        parser.error("--delay cannot be negative")
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be at least 1")

    base_cases, edge_cases = load_cases(CASES_FILE), load_cases(EDGE_CASES_FILE)
    cases = edge_cases if args.edge_only else base_cases + edge_cases
    ids = [case["test_id"] for case in cases]
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate test IDs detected.")
    print(f"Original test cases: {len(base_cases)}\nAdditional edge cases: {len(edge_cases)}\nSelected evaluation cases: {len(cases)}")
    if args.limit is not None:
        cases = cases[:args.limit]

    passed = schema_valid = input_tokens = output_tokens = evaluated = 0
    failures, api_errors, category_stats = [], [], {}

    task_stats = {
        "Food": {"passed": 0, "total": 0, "input_tokens": 0, "output_tokens": 0},
        "Exercise": {"passed": 0, "total": 0, "input_tokens": 0, "output_tokens": 0},
        "Mixed": {"passed": 0, "total": 0, "input_tokens": 0, "output_tokens": 0},
    }

    def get_task_group(case):
        if case["category"] == "EXERCISE":
            return "Exercise"
        if case["category"] == "MIXED_INPUT":
            return "Mixed"
        return "Food"

    def count(category, ok):
        stats = category_stats.setdefault(category, {"passed": 0, "total": 0})
        stats["total"] += 1
        stats["passed"] += ok

    for case in cases:
        base = {"test_id": case["test_id"], "category": case["category"], "user_input": case["user_input"],
                "expected": case["expected_output"], "expected_exercises": case.get("expected_exercises", [])}
        try:
            raw_output, tokens_in, tokens_out = evaluate_with_gemini(case["user_input"])

            task_group = get_task_group(case)
            task_stats[task_group]["total"] += 1
            task_stats[task_group]["input_tokens"] += tokens_in
            task_stats[task_group]["output_tokens"] += tokens_out

            input_tokens += tokens_in
            output_tokens += tokens_out
            evaluated += 1
            schema_valid += schema_is_valid(raw_output)
            try:
                foods, exercises = parse_items(raw_output)
            except AssistantError as error:                      # unusable answer: counts as an AI failure
                failures.append({**base, "raw_output": raw_output, "error": str(error)})
                count(case["category"], False)
                print(f'{case["test_id"]}: FAIL (unusable answer)')
            else:
                ok = case_matches(case, foods, exercises)
                passed += ok

                if ok:
                    task_stats[task_group]["passed"] += 1

                count(case["category"], ok)
                if not ok:
                    failures.append({**base, "actual": {"foods": foods, "exercises": exercises}, "raw_output": raw_output})
                print(f'{case["test_id"]}: {"PASS" if ok else "FAIL"}')
        except Exception as error:
            message = str(error)
            if is_api_error(message):
                api_errors.append({"test_id": case["test_id"], "error": message})
                print(f'{case["test_id"]}: API ERROR')
            else:
                failures.append({**base, "error": message})
                count(case["category"], False)
                print(f'{case["test_id"]}: FAIL ({message})')
        if args.delay:
            time.sleep(args.delay)

    report = build_report(
        cases_total=len(cases), passed=passed, failures=failures, api_errors=api_errors, evaluated=evaluated,
        schema_valid=schema_valid, category_stats=category_stats, input_tokens=input_tokens,
        output_tokens=output_tokens, task_stats=task_stats,
        scope="edge cases only" if args.edge_only else "synthetic set + edge cases",
    )
    if args.limit is None:
        target = EDGE_REPORT if args.edge_only else FULL_REPORT
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(report, encoding="utf-8")
        print(f"Report saved to: {target}")
    else:
        print("\nLimited evaluation: no report was written.")

    print(f"\nEVALUATION SUMMARY\nTotal cases: {len(cases)}\nPassed: {passed}\nAI output failures: {len(failures)}"
          f"\nAPI errors: {len(api_errors)}\nEvaluated: {evaluated}"
          f"\nAccuracy: {passed / evaluated * 100 if evaluated else 0:.2f}%")
    return 0 if not failures and not api_errors else 1


if __name__ == "__main__":
    sys.exit(main())
