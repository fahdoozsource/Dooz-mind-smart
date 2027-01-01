#!/usr/bin/env python3
"""CLI wrapper for ZiMiL's deterministic whole-project structural review."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from zimil.ops.project_review import review_project  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the bounded structural project review.")
    parser.add_argument("--root", type=Path, default=ROOT, help="Repository root to inspect.")
    parser.add_argument("--json", action="store_true", help="Print the complete machine-readable report.")
    parser.add_argument("--strict", action="store_true", help="Exit non-zero on blocking findings.")
    args = parser.parse_args(argv)

    report = review_project(args.root)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(report.get("report_ar", "لم يتوفر تقرير المراجعة."))
        details = report.get("details", {})
        print(
            "ملفات Python: "
            f"{details.get('python_files', 0)} | "
            f"وحدات محتمل خمولها: {len(details.get('possibly_dead_modules', []))} | "
            f"ملفات ديون: {len(details.get('debt_files', []))}"
        )
        for finding in report.get("findings_ar", []):
            print(f"- {finding}")

    return 1 if args.strict and report.get("blocking_findings") else 0


if __name__ == "__main__":
    raise SystemExit(main())
