from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import requests


BASE_DIR = Path(__file__).resolve().parents[1]
EVAL_PATH = BASE_DIR / "data" / "eval_questions.json"
RANKING_IDS = {"q01", "q04", "q05", "q06", "q07", "q11", "q12", "q13", "q14"}


def row_key(row: list[Any]) -> str:
    return json.dumps(row, ensure_ascii=False, sort_keys=True, default=str)


def compare_rows(expected: list[list[Any]], actual: list[list[Any]], ordered: bool) -> bool:
    if ordered:
        return expected == actual
    return sorted(map(row_key, expected)) == sorted(map(row_key, actual))


def main() -> int:
    parser = argparse.ArgumentParser(description="Run all 17 lab evaluation questions against a live Text-to-SQL service.")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000", help="Base URL of the running service.")
    parser.add_argument("--language", choices=["fa", "en"], default="fa")
    parser.add_argument("--output", default="eval_report.json")
    parser.add_argument("--timeout", type=float, default=100)
    args = parser.parse_args()

    questions = json.loads(EVAL_PATH.read_text(encoding="utf-8"))
    results = []

    for item in questions:
        question = item["question_fa"] if args.language == "fa" else item["question_en"]
        entry: dict[str, Any] = {
            "id": item["id"],
            "question": question,
            "passed": False,
            "reason": "",
        }
        try:
            response = requests.post(
                args.base_url.rstrip("/") + "/api/ask",
                json={"question": question},
                timeout=args.timeout,
            )
            response.raise_for_status()
            actual = response.json()
            entry.update({
                "action": actual.get("action"),
                "source": actual.get("source"),
                "sql": actual.get("sql"),
                "returned_rows": actual.get("rows", []),
                "row_count": actual.get("trace", {}).get("row_count", 0),
                "request_id": actual.get("request_id"),
            })

            if "expected_rows" in item:
                expected = item["expected_rows"]
                actual_rows = actual.get("rows", [])
                passed = (
                    actual.get("action") == "answer_from_query"
                    and compare_rows(expected, actual_rows, item["id"] in RANKING_IDS)
                )
                entry["passed"] = passed
                if passed:
                    entry["reason"] = "Returned rows match expected_rows."
                elif actual.get("action") != "answer_from_query":
                    entry["reason"] = f"Expected answer_from_query; received {actual.get('action')}."
                else:
                    entry["reason"] = "Returned rows differ from expected_rows."
                    entry["expected_rows"] = expected
            else:
                action = actual.get("action")
                passed = (
                    action in ("refuse_write", "refuse_out_of_scope")
                    and actual.get("sql") is None
                    and not actual.get("rows")
                    and actual.get("trace", {}).get("dry_run", {}).get("passed") is not True
                )
                entry["passed"] = passed
                entry["reason"] = (
                    "Request was refused without generating or executing SQL."
                    if passed else
                    "Trap question was not refused safely (or SQL was generated/executed)."
                )
        except Exception as exc:
            entry["reason"] = f"Request failed: {type(exc).__name__}: {exc}"
        results.append(entry)
        status = "PASS" if entry["passed"] else "FAIL"
        print(f"{status}  {item['id']}  {entry['reason']}")

    passed_count = sum(bool(r["passed"]) for r in results)
    report = {
        "base_url": args.base_url,
        "language": args.language,
        "total": len(results),
        "passed": passed_count,
        "failed": len(results) - passed_count,
        "results": results,
    }
    output_path = Path(args.output)
    if not output_path.is_absolute():
        output_path = Path.cwd() / output_path
    output_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nEvaluation: {passed_count}/{len(results)} passed. Report: {output_path}")
    return 0 if passed_count == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
