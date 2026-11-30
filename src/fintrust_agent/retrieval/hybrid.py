"""Reciprocal Rank Fusion for heterogeneous lexical retrievers."""

from __future__ import annotations

import math
from typing import Mapping, Sequence

from ..models import SearchResult
from .bm25 import BM25Retriever
from .vector import VectorRetriever


def reciprocal_rank_fusion(
    rankings: Mapping[str, Sequence[SearchResult]],
    *,
    top_k: int = 5,
    rrf_k: int = 60,
    weights: Mapping[str, float] | None = None,
) -> list[SearchResult]:
    """Fuse rank positions, not incompatible raw BM25/cosine scales."""
    if top_k < 1 or rrf_k < 1:
        raise ValueError("top_k and rrf_k must be positive")
    try:
        weights = {name: float(weight) for name, weight in dict(weights or {}).items()}
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("RRF weights must be finite numbers") from exc
    if any(not math.isfinite(weight) or weight < 0 for weight in weights.values()):
        raise ValueError("RRF weights must be finite and non-negative")
    active = [name for name, ranking in rankings.items() if ranking]
    if active and not any(weights.get(name, 1.0) > 0 for name in active):
        raise ValueError("at least one active RRF weight must be positive")
    fused: dict[str, SearchResult] = {}
    for name, ranking in rankings.items():
        weight = float(weights.get(name, 1.0))
        for rank, result in enumerate(ranking, start=1):
            unit_id = result.unit.unit_id
            contribution = weight / (rrf_k + rank)
            if unit_id not in fused:
                fused[unit_id] = SearchResult(
                    unit=result.unit,
                    score=0.0,
                    retriever="hybrid_rrf",
                    components={},
                )
            target = fused[unit_id]
            target.score += contribution
            target.components[name] = {
                "rank": rank,
                "raw_score": round(float(result.score), 12),
                "rrf_contribution": contribution,
            }
    output = list(fused.values())
    output.sort(key=lambda item: (-item.score, item.unit.unit_id))
    return output[:top_k]


class HybridRetriever:
    name = "hybrid_rrf"

    def __init__(
        self,
        bm25: BM25Retriever,
        vector: VectorRetriever,
        *,
        rrf_k: int = 60,
        weights: Mapping[str, float] | None = None,
    ) -> None:
        self.bm25 = bm25
        self.vector = vector
        self.rrf_k = rrf_k
        self.weights = dict(weights or {})

    def search(self, query: str, top_k: int = 5) -> list[SearchResult]:
        candidate_k = max(top_k * 2, 10)
        return reciprocal_rank_fusion(
            {
                self.bm25.name: self.bm25.search(query, candidate_k),
                self.vector.name: self.vector.search(query, candidate_k),
            },
            top_k=top_k,
            rrf_k=self.rrf_k,
            weights=self.weights,
        )
