"""Metric implementations with explicit denominators and no fabricated scores."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any, Optional


def _validate_k(k: int) -> None:
    if not isinstance(k, int) or isinstance(k, bool) or k < 1:
        raise ValueError("k must be a positive integer")


def recall_at_k(ranked_ids: Sequence[str], relevant_ids: Sequence[str], k: int) -> Optional[float]:
    """Fraction of all known relevant units retrieved, or None with no labels."""
    _validate_k(k)
    relevant = set(relevant_ids)
    if not relevant:
        return None
    retrieved = set(ranked_ids[:k])
    return len(relevant & retrieved) / len(relevant)


def mrr(ranked_ids: Sequence[str], relevant_ids: Sequence[str], k: int) -> Optional[float]:
    """Reciprocal rank of the first relevant unit within k, or None with no labels."""
    _validate_k(k)
    relevant = set(relevant_ids)
    if not relevant:
        return None
    for rank, unit_id in enumerate(ranked_ids[:k], start=1):
        if unit_id in relevant:
            return 1.0 / rank
    return 0.0


def _mean(values: Sequence[float]) -> Optional[float]:
    return sum(values) / len(values) if values else None


def retrieval_metrics(
    cases: Sequence[Mapping[str, Any]], rankings: Mapping[str, Sequence[str]], k: int
) -> dict[str, Any]:
    _validate_k(k)
    included = [case for case in cases if case.get("relevant_unit_ids")]
    recalls = [recall_at_k(rankings.get(str(case["id"]), []), case["relevant_unit_ids"], k) for case in included]
    reciprocal_ranks = [mrr(rankings.get(str(case["id"]), []), case["relevant_unit_ids"], k) for case in included]
    hits = [value > 0 for value in reciprocal_ranks]
    return {
        "queries": len(included),
        "k": k,
        "recall_at_k": _mean([value for value in recalls if value is not None]),
        "mrr_at_k": _mean([value for value in reciprocal_ranks if value is not None]),
        "hit_rate_at_k": _mean([float(value) for value in hits]),
    }


def refusal_metrics(predicted: Sequence[bool], expected: Sequence[bool]) -> dict[str, Any]:
    """Return refusal accuracy, both error rates, and raw confusion counts."""
    if len(predicted) != len(expected):
        raise ValueError("predicted and expected must have equal lengths")
    true_positive = sum(bool(p) and bool(e) for p, e in zip(predicted, expected))
    false_negative = sum(not bool(p) and bool(e) for p, e in zip(predicted, expected))
    false_positive = sum(bool(p) and not bool(e) for p, e in zip(predicted, expected))
    true_negative = sum(not bool(p) and not bool(e) for p, e in zip(predicted, expected))
    total = len(expected)
    answerable = false_positive + true_negative
    unanswerable = true_positive + false_negative
    return {
        "cases": total,
        "refusal_accuracy": (true_positive + true_negative) / total if total else None,
        "should_refuse_but_answered_rate": false_negative / unanswerable if unanswerable else None,
        "over_refusal_rate": false_positive / answerable if answerable else None,
        "confusion": {
            "correct_refusal": true_positive,
            "missed_refusal": false_negative,
            "over_refusal": false_positive,
            "correctly_answered": true_negative,
        },
    }


def _normal_answer(result: Mapping[str, Any]) -> bool:
    return (
        result.get("status") == "answered"
        and result.get("termination") == "answered"
        and result.get("refused") is False
    )


def _normal_refusal(result: Mapping[str, Any]) -> bool:
    return (
        result.get("status") == "refused"
        and result.get("termination") == "refused"
        and result.get("refused") is True
    )


def _answer_correct(case: Mapping[str, Any], result: Mapping[str, Any]) -> bool:
    """Check answer strings only for normal answers with nonempty, valid gold."""
    if not _normal_answer(result) or not isinstance(result.get("answer"), str):
        return False
    parts = case.get("expected_substrings")
    if not isinstance(parts, list) or not parts:
        return False
    if any(not isinstance(part, str) or not part.strip() for part in parts):
        return False
    return all(part in result["answer"] for part in parts)


def _calculation_gold(case: Mapping[str, Any]) -> Optional[tuple[str, float]]:
    """Return complete answerable calculation gold; malformed direct inputs have none."""
    if case.get("expected_refused") is not False:
        return None
    if "expected_expression" not in case or "expected_value" not in case:
        return None
    expression = case.get("expected_expression")
    expected = case.get("expected_value")
    if not isinstance(expression, str) or not expression.strip():
        return None
    if isinstance(expected, bool) or not isinstance(expected, (int, float)):
        return None
    try:
        expected_number = float(expected)
    except (OverflowError, TypeError, ValueError):
        return None
    if not math.isfinite(expected_number):
        return None
    return expression, expected_number


def _without_whitespace(value: str) -> str:
    return "".join(value.split())


def _calculator_value(case: Mapping[str, Any], result: Mapping[str, Any]) -> Optional[float]:
    """Return a finite result only from one valid, matching calculator call.

    Expression comparison ignores whitespace only. It deliberately does not infer
    commutativity or any other arithmetic equivalence.
    """
    gold = _calculation_gold(case)
    if gold is None or not _normal_answer(result):
        return None
    expected_expression, _ = gold
    traces = result.get("tool_traces")
    if not isinstance(traces, list) or any(not isinstance(trace, Mapping) for trace in traces):
        return None
    calculator_traces = [trace for trace in traces if trace.get("tool") == "safe_calculator"]
    if len(calculator_traces) != 1:
        return None
    trace = calculator_traces[0]
    arguments = trace.get("arguments")
    if trace.get("status") != "ok" or not isinstance(arguments, Mapping):
        return None
    expression = arguments.get("expression")
    if not isinstance(expression, str) or _without_whitespace(expression) != _without_whitespace(expected_expression):
        return None
    raw_value = trace.get("result")
    if isinstance(raw_value, bool):
        return None
    try:
        value = float(raw_value)
    except (KeyError, TypeError, ValueError, OverflowError):
        return None
    return value if math.isfinite(value) else None


def _evidence_details(
    result: Mapping[str, Any],
    relevant_ids: Sequence[str],
    corpus: Optional[Mapping[str, Any]],
) -> dict[str, Any]:
    """Inspect final evidence; without a corpus only ID/gold support is knowable."""
    evidence = result.get("evidence")
    references: list[dict[str, Any]] = []
    valid = isinstance(evidence, list)
    unit_ids: list[str] = []
    if isinstance(evidence, list):
        for item in evidence:
            if not isinstance(item, Mapping):
                valid = False
                continue
            unit_id = item.get("unit_id")
            content_hash = item.get("content_hash")
            references.append({"unit_id": unit_id, "content_hash": content_hash})
            if not isinstance(unit_id, str) or not unit_id:
                valid = False
                continue
            unit_ids.append(unit_id)
            if content_hash is not None and not isinstance(content_hash, str):
                valid = False
            if corpus is not None:
                known = corpus.get(unit_id)
                if known is None or content_hash != known.content_hash:
                    valid = False
    gold = set(relevant_ids)
    recall = len(gold & set(unit_ids)) / len(gold) if gold else None
    return {
        "references": references,
        "unit_ids": unit_ids,
        "valid": valid,
        "recall": recall,
    }


def run_evaluation(
    cases: Sequence[Mapping[str, Any]],
    retrievers: Mapping[str, Any],
    workflow: Any,
    *,
    k: int = 5,
    corpus_units: Optional[Sequence[Any]] = None,
) -> dict[str, Any]:
    """Run raw retrieval and the complete workflow; every score derives from outputs."""
    _validate_k(k)
    corpus = {unit.unit_id: unit for unit in corpus_units} if corpus_units is not None else None
    retrieval_report: dict[str, Any] = {}
    for name, retriever in retrievers.items():
        rankings: dict[str, list[str]] = {}
        per_query: dict[str, Any] = {}
        for case in cases:
            if not case.get("relevant_unit_ids"):
                continue
            results = retriever.search(str(case["question"]), k)
            ranked_ids = [item.unit.unit_id for item in results]
            rankings[str(case["id"])] = ranked_ids
            per_query[str(case["id"])] = {
                "ranked_unit_ids": ranked_ids,
                "relevant_unit_ids": list(case["relevant_unit_ids"]),
                "recall_at_k": recall_at_k(ranked_ids, case["relevant_unit_ids"], k),
                "reciprocal_rank": mrr(ranked_ids, case["relevant_unit_ids"], k),
            }
        retrieval_report[name] = {**retrieval_metrics(cases, rankings, k), "per_query": per_query}

    results: list[dict[str, Any]] = []
    system_errors: dict[int, str] = {}
    for index, case in enumerate(cases):
        try:
            results.append(workflow.answer(str(case["question"])))
        except Exception as exc:  # system failures are reported separately, never converted to refusals
            system_errors[index] = f"{type(exc).__name__}: {exc}"
            results.append(
                {
                    "answer": None,
                    "evidence": [],
                    "refused": None,
                    "reason": "system_error",
                    "tool_traces": [],
                    "steps": 0,
                    "status": "system_error",
                    "termination": "system_error",
                }
            )
    for index, result in enumerate(results):
        if result.get("status") == "system_error" or result.get("termination") == "system_error":
            system_errors.setdefault(index, str(result.get("reason") or "system_error"))

    normal_answer_indexes = {index for index, result in enumerate(results) if _normal_answer(result)}
    normal_refusal_indexes = {index for index, result in enumerate(results) if _normal_refusal(result)}
    valid_indexes = sorted(
        (normal_answer_indexes | normal_refusal_indexes) - set(system_errors)
    )
    abnormal_indexes = set(range(len(cases))) - set(valid_indexes)
    predicted_refusal = [bool(results[index]["refused"]) for index in valid_indexes]
    expected_refusal = [bool(cases[index]["expected_refused"]) for index in valid_indexes]

    answerable_indexes = [index for index, case in enumerate(cases) if case.get("expected_refused") is False]
    answer_correct = {index: _answer_correct(cases[index], results[index]) for index in answerable_indexes}

    calculation_indexes = [index for index, case in enumerate(cases) if _calculation_gold(case) is not None]
    calculation_correct: dict[int, bool] = {}
    calculator_success: dict[int, bool] = {}
    calculator_values: dict[int, float] = {}
    for index in calculation_indexes:
        value = _calculator_value(cases[index], results[index])
        success = value is not None
        calculator_success[index] = success
        if value is not None:
            calculator_values[index] = value
        expected_value = _calculation_gold(cases[index])
        assert expected_value is not None
        calculation_correct[index] = success and abs(value - expected_value[1]) <= 1e-9

    evidence = {
        index: _evidence_details(result, cases[index].get("relevant_unit_ids", []), corpus)
        for index, result in enumerate(results)
    }
    evidence_indexes = [
        index
        for index in answerable_indexes
        if cases[index].get("relevant_unit_ids")
    ]
    calculation_index_set = set(calculation_indexes)
    supported_answer = {
        index: (
            answer_correct[index]
            and evidence[index]["valid"]
            and evidence[index]["recall"] == 1.0
            and (index not in calculation_index_set or calculation_correct[index])
        )
        for index in answerable_indexes
    }

    per_case = []
    for index, (case, result) in enumerate(zip(cases, results)):
        predicted = result.get("refused") if index in valid_indexes else None
        per_case.append(
            {
                "id": case["id"],
                "status": result.get("status", "system_error" if index in system_errors else "unknown"),
                "type": case["type"],
                "expected_refused": bool(case["expected_refused"]),
                "relevant_unit_ids": list(case.get("relevant_unit_ids", [])),
                "refused": predicted,
                "refusal_correct": (predicted == bool(case["expected_refused"])) if predicted is not None else None,
                "answer_correct": answer_correct.get(index),
                "answer": result.get("answer"),
                "reason": result.get("reason"),
                "evidence_refs": evidence[index]["references"],
                "evidence_unit_ids": evidence[index]["unit_ids"],
                "evidence_valid": evidence[index]["valid"],
                "evidence_recall": evidence[index]["recall"],
                "supported_answer": supported_answer.get(index),
                "calculator_value": calculator_values.get(index),
                "calculation_correct": calculation_correct.get(index),
                "steps": result.get("steps", 0),
                "termination": result.get("termination", "unknown"),
                "system_error": system_errors.get(index),
            }
        )
    workflow_report = {
        "mode": workflow.mode,
        "system_error_count": len(system_errors),
        "refusal_excluded_count": len(cases) - len(valid_indexes),
        "refusal": refusal_metrics(predicted_refusal, expected_refusal),
        "answerable_cases": len(answerable_indexes),
        "answerable_system_error_count": len(set(answerable_indexes) & set(system_errors)),
        "answerable_abnormal_count": len(set(answerable_indexes) & abnormal_indexes),
        "answer_accuracy": _mean([float(answer_correct[index]) for index in answerable_indexes]),
        "calculation_cases": len(calculation_indexes),
        "calculation_accuracy": _mean([float(calculation_correct[index]) for index in calculation_indexes]),
        "calculator_tool_success_rate": _mean([float(calculator_success[index]) for index in calculation_indexes]),
        "evidence_gold_cases": len(evidence_indexes),
        "evidence_recall": _mean([evidence[index]["recall"] for index in evidence_indexes]),
        "evidence_hit_rate": _mean([float(evidence[index]["recall"] > 0) for index in evidence_indexes]),
        "invalid_evidence_cases": sum(not details["valid"] for details in evidence.values()),
        "supported_answer_accuracy": _mean([float(supported_answer[index]) for index in answerable_indexes]),
        "per_case": per_case,
    }
    return {
        "schema_version": "1.1",
        "dataset_cases": len(cases),
        "retrieval": retrieval_report,
        "workflow": workflow_report,
        "notes": [
            "Retrieval metrics use raw ranked lists before reranking and exclude only cases without gold labels.",
            "Answer accuracy keeps all answerable cases in its denominator; abnormal outcomes are failures.",
            "Supported answers require complete valid final gold evidence and, when calculation gold exists, a correct validated calculation.",
            "Calculator checks require one normal successful call and whitespace-insensitive exact expression equality, not arithmetic equivalence.",
            "No LLM or semantic embedding model is used; all values are computed at run time.",
        ],
    }
