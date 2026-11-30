"""Configuration loading and dependency assembly without global state."""

from __future__ import annotations

import hashlib
import json
import math
import platform
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import __version__
from .evaluation.metrics import run_evaluation
from .ingestion.markdown import parse_documents
from .retrieval.bm25 import BM25Retriever
from .retrieval.hybrid import HybridRetriever
from .retrieval.reranker import CoverageReranker
from .retrieval.vector import HashingEmbedder, VectorRetriever
from .workflows.qa import FinTrustWorkflow


@dataclass
class System:
    units: list[Any]
    retrievers: dict[str, Any]
    workflow: FinTrustWorkflow
    config: dict[str, Any]
    root: Path


def load_config(path: str | Path) -> tuple[dict[str, Any], Path]:
    config_path = Path(path).resolve()
    with config_path.open("r", encoding="utf-8") as handle:
        config = json.load(handle)
    if not isinstance(config, dict):
        raise ValueError("configuration must be a JSON object")
    root = config_path.parent.parent if config_path.parent.name == "configs" else config_path.parent
    documents = config.get("document_paths")
    if not isinstance(documents, list) or not documents or not all(isinstance(item, str) for item in documents):
        raise ValueError("document_paths must be a non-empty list of strings")
    return config, root


def build_system(path: str | Path) -> System:
    config, root = load_config(path)
    units = parse_documents(root / item for item in config["document_paths"])
    retrieval = config.get("retrieval", {})
    workflow_values = dict(config.get("workflow", {}))
    top_k = int(retrieval.get("top_k", 4))
    workflow_values["top_k"] = top_k
    bm25 = BM25Retriever(
        units,
        k1=float(retrieval.get("bm25_k1", 1.5)),
        b=float(retrieval.get("bm25_b", 0.75)),
    )
    embedder = HashingEmbedder(dimensions=int(retrieval.get("hash_dimensions", 128)))
    vector = VectorRetriever(units, embedder=embedder)
    hybrid = HybridRetriever(bm25, vector, rrf_k=int(retrieval.get("rrf_k", 60)))
    reranker = CoverageReranker(weight=float(retrieval.get("coverage_weight", 0.25)))
    workflow = FinTrustWorkflow(hybrid, reranker=reranker, config=workflow_values)
    return System(
        units=units,
        retrievers={"bm25": bm25, "hashing_vector_nonsemantic": vector, "hybrid_rrf": hybrid},
        workflow=workflow,
        config=config,
        root=root,
    )


def validate_dataset(cases: Any, units: list[Any]) -> None:
    """Fail fast on malformed or broken gold instead of turning it into scores."""
    if not isinstance(cases, list) or not cases:
        raise ValueError("evaluation dataset must be a non-empty JSON array")
    known_units = {unit.unit_id for unit in units}
    seen_cases: set[str] = set()
    for index, case in enumerate(cases):
        if not isinstance(case, dict) or not isinstance(case.get("id"), str) or not case["id"].strip():
            raise ValueError(f"evaluation case {index} requires a non-empty string id")
        case_id = case["id"]
        if case_id in seen_cases:
            raise ValueError(f"duplicate evaluation case id: {case_id}")
        seen_cases.add(case_id)
        if not isinstance(case.get("question"), str) or not case["question"].strip():
            raise ValueError(f"evaluation case {case_id} requires a question")
        if not isinstance(case.get("type"), str) or not case["type"].strip():
            raise ValueError(f"evaluation case {case_id} requires a non-empty string type")
        if not isinstance(case.get("expected_refused"), bool):
            raise ValueError(f"evaluation case {case_id} requires boolean expected_refused")
        expected_refused = case["expected_refused"]

        references = case.get("relevant_unit_ids")
        if not isinstance(references, list) or not all(
            isinstance(item, str) and item.strip() for item in references
        ):
            raise ValueError(f"evaluation case {case_id} requires a relevant_unit_ids non-empty-string list")
        if len(set(references)) != len(references):
            raise ValueError(f"evaluation case {case_id} has duplicate relevant_unit_ids")
        if not expected_refused and not references:
            raise ValueError(f"answerable evaluation case {case_id} requires retrieval gold labels")
        # Expected-refusal cases may retain nonempty retrieval gold: retrieval and
        # refusal behavior are evaluated independently, and final answer-evidence
        # aggregates only use answerable cases.
        missing = sorted(set(references) - known_units)
        if missing:
            raise ValueError(f"evaluation case {case_id} references missing units: {', '.join(missing)}")

        substrings = case.get("expected_substrings")
        if not expected_refused:
            if not isinstance(substrings, list) or not substrings or any(
                not isinstance(item, str) or not item.strip() for item in substrings
            ):
                raise ValueError(
                    f"answerable evaluation case {case_id} requires non-empty expected_substrings strings"
                )
        elif substrings is not None and (
            not isinstance(substrings, list)
            or any(not isinstance(item, str) for item in substrings)
            or any(substrings)
        ):
            raise ValueError(f"expected-refusal evaluation case {case_id} requires empty expected_substrings")

        has_value = "expected_value" in case
        has_expression = "expected_expression" in case
        if has_value != has_expression:
            raise ValueError(f"evaluation case {case_id} requires expected_value and expected_expression together")
        if has_value:
            if expected_refused:
                raise ValueError(f"expected-refusal evaluation case {case_id} cannot have calculation gold")
            value = case["expected_value"]
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(f"evaluation case {case_id} expected_value must be a finite non-boolean number")
            try:
                finite = math.isfinite(float(value))
            except (OverflowError, TypeError, ValueError):
                finite = False
            if not finite:
                raise ValueError(f"evaluation case {case_id} expected_value must be a finite non-boolean number")
            expression = case["expected_expression"]
            if not isinstance(expression, str) or not expression.strip():
                raise ValueError(f"evaluation case {case_id} expected_expression must be a non-empty string")


def _canonical_sha256(value: Any) -> str:
    encoded = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    return "sha256:" + hashlib.sha256(encoded).hexdigest()


def _effective_configuration(system: System) -> dict[str, Any]:
    bm25 = system.retrievers["bm25"]
    vector = system.retrievers["hashing_vector_nonsemantic"]
    hybrid = system.retrievers["hybrid_rrf"]
    workflow = system.workflow
    return {
        "retrieval": {
            "top_k": workflow.top_k,
            "bm25_k1": bm25.k1,
            "bm25_b": bm25.b,
            "hash_dimensions": vector.embedder.dimensions,
            "rrf_k": hybrid.rrf_k,
            "coverage_weight": workflow.reranker.weight,
        },
        "workflow": {
            "max_steps": workflow.max_steps,
            "max_retries": workflow.max_retries,
            "min_coverage": workflow.min_coverage,
            "tool_timeout_seconds": workflow.timeout,
        },
    }


def evaluate_system(system: System, *, dataset: str | Path | None = None, k: int = 5) -> dict[str, Any]:
    dataset_path = Path(dataset) if dataset else system.root / system.config["dataset_path"]
    if not dataset_path.is_absolute():
        dataset_path = Path.cwd() / dataset_path
    with dataset_path.open("r", encoding="utf-8") as handle:
        cases = json.load(handle)
    validate_dataset(cases, system.units)
    report = run_evaluation(
        cases,
        system.retrievers,
        system.workflow,
        k=k,
        corpus_units=system.units,
    )
    effective = _effective_configuration(system)
    corpus = sorted(
        (unit.to_dict(include_text=True) for unit in system.units),
        key=lambda item: (item["unit_id"], item["content_hash"]),
    )
    report["reproducibility"] = {
        "package_version": __version__,
        "python_version": platform.python_version(),
        "k": k,
        "effective_retrieval": effective["retrieval"],
        "effective_workflow": effective["workflow"],
        # Only semantic runtime settings are hashed. Corpus/dataset hashes cover
        # the data, keeping this fingerprint independent of paths and document order.
        "config_sha256": _canonical_sha256(effective),
        "dataset_sha256": _canonical_sha256(cases),
        "corpus_sha256": _canonical_sha256(corpus),
        "document_count": len(system.config["document_paths"]),
        "unit_count": len(system.units),
        "case_count": len(cases),
    }
    return report
