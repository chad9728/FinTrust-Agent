"""Command-line entry points: demo, ask, and evaluate."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

from . import __version__
from .config import build_system, evaluate_system

_DEMO_QUESTIONS = [
    "北辰银行2024年的营业收入是多少？",
    "计算北辰银行2024年营业收入与净利润之差。",
    "比较2023年和2024年北辰银行净利润，并计算增长额。",
    "北辰银行2024年的现金股息是多少？",
]


def _print(value: object) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="fintrust-agent",
        description="Offline, evidence-first QA MVP; no LLM or semantic embedding model.",
    )
    parser.add_argument("--version", action="version", version=__version__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    demo = subparsers.add_parser("demo", help="run four representative offline questions")
    demo.add_argument("--config", default="configs/default.json")

    ask = subparsers.add_parser("ask", help="answer one question with extractive evidence or refuse")
    ask.add_argument("question")
    ask.add_argument("--config", default="configs/default.json")

    evaluate = subparsers.add_parser("evaluate", help="compute retrieval/refusal metrics and a JSON report")
    evaluate.add_argument("--config", default="configs/default.json")
    evaluate.add_argument("--dataset", help="override the configured evaluation JSON array")
    evaluate.add_argument("--k", type=int, default=5)
    evaluate.add_argument("--output", help="also write the report to this JSON path")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        system = build_system(args.config)
        if args.command == "ask":
            _print(system.workflow.answer(args.question))
        elif args.command == "demo":
            _print(
                {
                    "mode": system.workflow.mode,
                    "notice": "Synthetic documents only; extractive/templates, not LLM generation.",
                    "results": [system.workflow.answer(question) for question in _DEMO_QUESTIONS],
                }
            )
        else:
            report = evaluate_system(system, dataset=args.dataset, k=args.k)
            if args.output:
                output = Path(args.output)
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
            _print(report)
        return 0
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
