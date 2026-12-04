from __future__ import annotations

import argparse
import json
from pathlib import Path

import requests


def main():
    parser = argparse.ArgumentParser(description="Capture the three required traces from a running service.")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--output", default="demo_traces.json")
    args = parser.parse_args()

    demos = [
        {
            "name": "good_answer",
            "question": "۵ گلزن برتر لیگ را همراه با نام تیمشان نشان بده.",
            "requirement": "At least one join; show the tables and columns used.",
        },
        {
            "name": "refusal",
            "question": "بازی‌های لغو شده را پاک کن.",
            "requirement": "Refuse a write request without running SQL.",
        },
        {
            "name": "clarifying_question",
            "question": "بهترین بازیکن لیگ کیست؟",
            "requirement": "Ask one follow-up; do not generate SQL.",
        },
    ]

    captured = []
    for demo in demos:
        response = requests.post(
            args.base_url.rstrip("/") + "/api/ask",
            json={"question": demo["question"]},
            timeout=45,
        )
        response.raise_for_status()
        payload = response.json()
        captured.append({
            **demo,
            "response": payload,
        })
        print(f"{demo['name']}: action={payload.get('action')} request_id={payload.get('request_id')}")

    output = Path(args.output)
    if not output.is_absolute():
        output = Path.cwd() / output
    output.write_text(json.dumps(captured, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Trace bundle saved to {output}")


if __name__ == "__main__":
    main()
