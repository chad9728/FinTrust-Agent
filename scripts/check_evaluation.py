#!/usr/bin/env python3
"""Standard-library release assertions for an evaluation report."""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path
from typing import Any, Optional

_HASH = re.compile(r"^sha256:[0-9a-f]{64}$")


def _mean(values: list[float]) -> Optional[float]:
    return sum(values) / len(values) if values else None


def _equal(actual: Any, expected: Any, label: str) -> None:
    if actual != expected:
        raise AssertionError(f"{label}: expected {expected!r}, got {actual!r}")


def _true(value: Any, label: str) -> None:
    if value is not True:
        raise AssertionError(f"{label}: expected true, got {value!r}")


def _normalized(value: Any) -> Any:
    """Canonical comparison excluding only the matrix-dependent Python version."""
    if isinstance(value, dict):
        normalized = {key: _normalized(item) for key, item in value.items()}
        reproducibility = normalized.get("reproducibility")
        if isinstance(reproducibility, dict):
            reproducibility.pop("python_version", None)
        return normalized
    if isinstance(value, list):
        return [_normalized(item) for item in value]
    return value


def check_report(report: dict[str, Any]) -> None:
    if not isinstance(report, dict):
        raise AssertionError("report must be a JSON object")
    workflow = report["workflow"]
    cases = workflow["per_case"]
    reproducibility = report["reproducibility"]
    case_count = len(cases)
    _equal(report["dataset_cases"], case_count, "dataset_cases")
    _equal(reproducibility["case_count"], case_count, "reproducibility.case_count")
    _equal(workflow["system_error_count"], 0, "system_error_count")
    _equal(workflow["refusal_excluded_count"], 0, "refusal_excluded_count")
    _equal(workflow["answerable_system_error_count"], 0, "answerable_system_error_count")
    _equal(workflow["answerable_abnormal_count"], 0, "answerable_abnormal_count")
    if any(case["system_error"] is not None for case in cases):
        raise AssertionError("per-case system_error remains present")

    for key in ("package_version", "python_version"):
        if not isinstance(reproducibility[key], str) or not reproducibility[key]:
            raise AssertionError(f"reproducibility.{key} must be a non-empty string")
    k = reproducibility["k"]
    if not isinstance(k, int) or isinstance(k, bool) or k < 1:
        raise AssertionError("reproducibility.k must be a positive integer")
    for key in ("config_sha256", "dataset_sha256", "corpus_sha256"):
        if not isinstance(reproducibility[key], str) or not _HASH.fullmatch(reproducibility[key]):
            raise AssertionError(f"reproducibility.{key} must be a sha256 digest")
    for key in ("effective_retrieval", "effective_workflow"):
        if not isinstance(reproducibility[key], dict) or not reproducibility[key]:
            raise AssertionError(f"reproducibility.{key} must be a non-empty object")
    for key in ("document_count", "unit_count"):
        value = reproducibility[key]
        if not isinstance(value, int) or isinstance(value, bool) or value < 1:
            raise AssertionError(f"reproducibility.{key} must be a positive integer")

    labeled_cases = [case for case in cases if case["relevant_unit_ids"]]
    if not report["retrieval"]:
        raise AssertionError("at least one retrieval report is required")
    for name, metrics in report["retrieval"].items():
        per_query = metrics["per_query"]
        _equal(metrics["k"], k, f"retrieval.{name}.k")
        _equal(metrics["queries"], len(labeled_cases), f"retrieval.{name}.queries")
        _equal(len(per_query), len(labeled_cases), f"retrieval.{name}.per_query count")
        queries = list(per_query.values())
        recalls = [query["recall_at_k"] for query in queries]
        reciprocal_ranks = [query["reciprocal_rank"] for query in queries]
        _equal(metrics["recall_at_k"], _mean(recalls), f"retrieval.{name}.recall_at_k")
        _equal(metrics["mrr_at_k"], _mean(reciprocal_ranks), f"retrieval.{name}.mrr_at_k")
        _equal(
            metrics["hit_rate_at_k"],
            _mean([float(rank > 0) for rank in reciprocal_ranks]),
            f"retrieval.{name}.hit_rate_at_k",
        )
        for query_id, query in per_query.items():
            _equal(len(query["ranked_unit_ids"]), min(k, len(query["ranked_unit_ids"])), f"retrieval.{name}.{query_id} rank bound")

    answerable = [case for case in cases if case["expected_refused"] is False]
    _equal(workflow["answerable_cases"], len(answerable), "answerable_cases")
    for case in answerable:
        _true(case["answer_correct"], f"{case['id']}.answer_correct")
        _true(case["supported_answer"], f"{case['id']}.supported_answer")
        _true(case["evidence_valid"], f"{case['id']}.evidence_valid")
        _equal(case["evidence_recall"], 1.0, f"{case['id']}.evidence_recall")
    _equal(
        workflow["answer_accuracy"],
        _mean([float(case["answer_correct"]) for case in answerable]),
        "answer_accuracy",
    )
    _equal(
        workflow["supported_answer_accuracy"],
        _mean([float(case["supported_answer"]) for case in answerable]),
        "supported_answer_accuracy",
    )
    if answerable:
        _equal(workflow["answer_accuracy"], 1.0, "answer_accuracy release gate")
        _equal(workflow["supported_answer_accuracy"], 1.0, "supported_answer_accuracy release gate")

    evidence_cases = [case for case in answerable if case["relevant_unit_ids"]]
    _equal(workflow["evidence_gold_cases"], len(evidence_cases), "evidence_gold_cases")
    _equal(
        workflow["evidence_recall"],
        _mean([case["evidence_recall"] for case in evidence_cases]),
        "evidence_recall",
    )
    _equal(
        workflow["evidence_hit_rate"],
        _mean([float(case["evidence_recall"] > 0) for case in evidence_cases]),
        "evidence_hit_rate",
    )
    _equal(
        workflow["invalid_evidence_cases"],
        sum(case["evidence_valid"] is False for case in cases),
        "invalid_evidence_cases",
    )
    _equal(workflow["invalid_evidence_cases"], 0, "invalid evidence release gate")

    calculations = [case for case in answerable if case["calculation_correct"] is not None]
    _equal(workflow["calculation_cases"], len(calculations), "calculation_cases")
    for case in calculations:
        _true(case["calculation_correct"], f"{case['id']}.calculation_correct")
        value = case["calculator_value"]
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise AssertionError(f"{case['id']}.calculator_value must be finite")
    _equal(
        workflow["calculation_accuracy"],
        _mean([float(case["calculation_correct"]) for case in calculations]),
        "calculation_accuracy",
    )
    _equal(
        workflow["calculator_tool_success_rate"],
        _mean([float(case["calculator_value"] is not None) for case in calculations]),
        "calculator_tool_success_rate",
    )
    if calculations:
        _equal(workflow["calculation_accuracy"], 1.0, "calculation_accuracy release gate")
        _equal(workflow["calculator_tool_success_rate"], 1.0, "calculator success release gate")

    refusal = workflow["refusal"]
    _equal(refusal["cases"], case_count, "refusal.cases")
    for case in cases:
        _true(case["refusal_correct"], f"{case['id']}.refusal_correct")
    confusion = refusal["confusion"]
    expected_confusion = {
        "correct_refusal": sum(case["expected_refused"] and case["refused"] is True for case in cases),
        "missed_refusal": sum(case["expected_refused"] and case["refused"] is False for case in cases),
        "over_refusal": sum(not case["expected_refused"] and case["refused"] is True for case in cases),
        "correctly_answered": sum(not case["expected_refused"] and case["refused"] is False for case in cases),
    }
    _equal(confusion, expected_confusion, "refusal confusion")
    _equal(sum(confusion.values()), case_count, "refusal confusion total")
    _equal(confusion["missed_refusal"], 0, "missed_refusal")
    _equal(confusion["over_refusal"], 0, "over_refusal")
    expected_refusals = sum(case["expected_refused"] for case in cases)
    _equal(
        refusal["should_refuse_but_answered_rate"],
        confusion["missed_refusal"] / expected_refusals if expected_refusals else None,
        "should_refuse_but_answered_rate",
    )
    _equal(
        refusal["over_refusal_rate"],
        confusion["over_refusal"] / len(answerable) if answerable else None,
        "over_refusal_rate",
    )
    _equal(
        refusal["refusal_accuracy"],
        _mean([float(case["refusal_correct"]) for case in cases]),
        "refusal_accuracy",
    )
    _equal(refusal["refusal_accuracy"], 1.0, "refusal_accuracy release gate")


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("--baseline", type=Path, help="also require normalized exact equality with this report")
    args = parser.parse_args(argv)
    try:
        report = json.loads(args.report.read_text(encoding="utf-8"))
        check_report(report)
        if args.baseline is not None:
            baseline = json.loads(args.baseline.read_text(encoding="utf-8"))
            if _normalized(report) != _normalized(baseline):
                raise AssertionError("normalized report does not match the checked-in baseline")
        message = f"evaluation checks passed: {report['dataset_cases']} cases"
        if args.baseline is not None:
            message += "; normalized baseline matches"
        print(message)
        return 0
    except (OSError, json.JSONDecodeError, AssertionError, KeyError, TypeError) as exc:
        print(f"evaluation check failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
