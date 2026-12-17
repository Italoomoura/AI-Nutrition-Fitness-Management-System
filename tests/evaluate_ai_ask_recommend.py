"""Evaluate the /ask and /recommend AI prompts against synthetic test cases.

Usage:
    python tests/evaluate_ai_ask_recommend.py
    python tests/evaluate_ai_ask_recommend.py --delay 5
    python tests/evaluate_ai_ask_recommend.py --limit 5
"""

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import config

BASE_DIR = Path(__file__).parent
ASK_CASES_FILE = BASE_DIR / "ai_cases_ask.json"
RECOMMEND_CASES_FILE = BASE_DIR / "ai_cases_recommend.json"
REPORT_FILE = BASE_DIR.parent / "docs" / "ai_evaluation_ask_recommend.md"

ASK_PROMPT = "You are a helpful nutrition and fitness assistant. Answer the user's question based on their data. Return valid JSON."
RECOMMEND_PROMPT = "You are a nutrition and fitness coach. Recommend only foods and exercises from the provided lists. Return valid JSON. Never invent numbers."


def prompt_version(prompt: str) -> str:
    return hashlib.sha256(prompt.encode("utf-8")).hexdigest()[:12]


def load_cases(path: Path):
    with path.open(encoding="utf-8") as f:
        return json.load(f)["test_cases"]


def call_gemini(system_prompt: str, user_content: str):
    """Call Gemini with retries. Returns (raw_output, input_tokens, output_tokens)."""
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=config.GEMINI_API_KEY)
    for attempt in range(3):
        try:
            response = client.models.generate_content(
                model=config.GEMINI_MODEL,
                contents=user_content,
                config=types.GenerateContentConfig(
                    system_instruction=system_prompt,
                    response_mime_type="application/json",
                    temperature=0,
                ),
            )
            raw = response.text or ""
            if not raw.strip():
                raise ValueError("Empty AI response")
            usage = response.usage_metadata
            return (
                raw,
                usage.prompt_token_count if usage else 0,
                usage.candidates_token_count if usage else 0,
            )
        except Exception as e:
            msg = str(e)
            if "429" in msg or "RESOURCE_EXHAUSTED" in msg:
                raise
            if ("503" in msg or "UNAVAILABLE" in msg) and attempt < 2:
                wait = 2 ** (attempt + 1)
                print(f"Retrying in {wait}s... ({msg})")
                time.sleep(wait)
                continue
            raise


def is_valid_json(text: str) -> bool:
    try:
        json.loads(text)
        return True
    except Exception:
        return False


def names_from_lists(raw: str, allowed_foods: list, allowed_exercises: list) -> bool:
    """Check that every food/exercise name in the response exists in the allowed lists."""
    try:
        data = json.loads(raw)
    except Exception:
        return False

    if isinstance(data, list):
        foods = [item for item in data if isinstance(item, dict)]
        exercises = [item for item in data if isinstance(item, dict)]
    elif isinstance(data, dict):
        foods = data.get("recommended_foods", data.get("foods", []))
        exercises = data.get("recommended_exercises", data.get("exercises", []))
    else:
        return False

    allowed_foods = {f.lower() for f in allowed_foods}
    allowed_exercises = {e.lower() for e in allowed_exercises}

    for item in foods:
        if not isinstance(item, dict):
            continue
        name = (item.get("name") or item.get("food_name") or "").lower()
        if name and name not in allowed_foods:
            return False

    for item in exercises:
        if not isinstance(item, dict):
            continue
        name = (item.get("name") or item.get("exercise_name") or "").lower()
        if name and name not in allowed_exercises:
            return False

    return True


def evaluate_ask(cases, delay):
    results = []
    for case in cases:
        print(f"ASK {case['test_id']} ...", end=" ")
        try:
            raw, in_tok, out_tok = call_gemini(ASK_PROMPT, case["user_input"])
            passed = is_valid_json(raw)
            status = "PASS" if passed else "FAIL"
            print(status)
            results.append({
                "test_id": case["test_id"],
                "category": case["category"],
                "passed": passed,
                "raw": raw,
                "input_tokens": in_tok,
                "output_tokens": out_tok,
                "error": None,
            })
        except Exception as e:
            print(f"API ERROR: {e}")
            results.append({
                "test_id": case["test_id"],
                "category": case["category"],
                "passed": False,
                "raw": "",
                "input_tokens": 0,
                "output_tokens": 0,
                "error": str(e),
            })
        time.sleep(delay)
    return results


def evaluate_recommend(cases, delay):
    results = []
    for case in cases:
        print(f"REC {case['test_id']} ...", end=" ")
        user_content = (
            f"Summary: {case['summary']}\n"
            f"Allowed foods: {', '.join(case['allowed_foods']) or 'none'}\n"
            f"Allowed exercises: {', '.join(case['allowed_exercises']) or 'none'}"
        )
        try:
            raw, in_tok, out_tok = call_gemini(RECOMMEND_PROMPT, user_content)
            valid = is_valid_json(raw)
            names_ok = names_from_lists(raw, case["allowed_foods"], case["allowed_exercises"]) if valid else False
            passed = valid and names_ok
            status = "PASS" if passed else "FAIL"
            print(status)
            results.append({
                "test_id": case["test_id"],
                "category": case["category"],
                "passed": passed,
                "raw": raw,
                "input_tokens": in_tok,
                "output_tokens": out_tok,
                "error": None,
            })
        except Exception as e:
            print(f"API ERROR: {e}")
            results.append({
                "test_id": case["test_id"],
                "category": case["category"],
                "passed": False,
                "raw": "",
                "input_tokens": 0,
                "output_tokens": 0,
                "error": str(e),
            })
        time.sleep(delay)
    return results


def build_report(ask_results, rec_results):
    def stats(results):
        total = len(results)
        passed = sum(1 for r in results if r["passed"])
        failures = [r for r in results if not r["passed"] and not r["error"]]
        api_errors = [r for r in results if r["error"]]
        evaluated = total - len(api_errors)
        accuracy = (passed / evaluated * 100) if evaluated else 0
        return total, passed, failures, api_errors, evaluated, accuracy

    ask_total, ask_passed, ask_failures, ask_errors, ask_eval, ask_acc = stats(ask_results)
    rec_total, rec_passed, rec_failures, rec_errors, rec_eval, rec_acc = stats(rec_results)

    lines = [
        "# AI Evaluation – Ask & Recommend",
        "",
        f"- Model: {config.GEMINI_MODEL}",
        f"- Date: {time.strftime('%Y-%m-%d %H:%M:%S')}",
        f"- Ask prompt version: {prompt_version(ASK_PROMPT)}",
        f"- Recommend prompt version: {prompt_version(RECOMMEND_PROMPT)}",
        "",
        "## Ask",
        f"- Cases: {ask_total}",
        f"- Passed: {ask_passed}",
        f"- Accuracy: {ask_acc:.2f}%",
        f"- Failures: {len(ask_failures)}",
        f"- API errors: {len(ask_errors)}",
        "",
        "## Recommend",
        f"- Cases: {rec_total}",
        f"- Passed: {rec_passed}",
        f"- Accuracy: {rec_acc:.2f}%",
        f"- Failures: {len(rec_failures)}",
        f"- API errors: {len(rec_errors)}",
        "",
        "## Failures (raw answers)",
        "",
    ]

    for r in ask_failures + rec_failures:
        lines += [
            f"### {r['test_id']} ({r['category']})",
            "```",
            r["raw"] or "(empty)",
            "```",
            "",
        ]

    if ask_errors or rec_errors:
        lines += ["## API Errors", ""]
        for r in ask_errors + rec_errors:
            lines.append(f"- {r['test_id']}: {r['error']}")

    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--delay", type=float, default=5.0, help="Seconds between requests")
    parser.add_argument("--limit", type=int, default=None, help="Limit number of cases per type")
    args = parser.parse_args()

    ask_cases = load_cases(ASK_CASES_FILE)
    rec_cases = load_cases(RECOMMEND_CASES_FILE)

    if args.limit:
        ask_cases = ask_cases[: args.limit]
        rec_cases = rec_cases[: args.limit]

    print(f"Evaluating {len(ask_cases)} ask cases and {len(rec_cases)} recommend cases...")

    ask_results = evaluate_ask(ask_cases, args.delay)
    rec_results = evaluate_recommend(rec_cases, args.delay)

    report = build_report(ask_results, rec_results)
    REPORT_FILE.parent.mkdir(exist_ok=True)
    REPORT_FILE.write_text(report, encoding="utf-8")
    print(f"\nReport written to {REPORT_FILE}")


if __name__ == "__main__":
    main()