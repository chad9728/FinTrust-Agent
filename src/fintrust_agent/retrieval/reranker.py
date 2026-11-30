"""Pluggable reranker interface and an inspectable lexical coverage baseline."""

from __future__ import annotations

import math
from abc import ABC, abstractmethod
from typing import Sequence

from ..models import SearchResult
from ..tokenizer import query_tokens, tokenize


class Reranker(ABC):
    """Implementations may use any scorer; the workflow depends only on this API."""

    name = "reranker"

    @abstractmethod
    def rerank(self, query: str, results: Sequence[SearchResult], top_k: int = 5) -> list[SearchResult]:
        raise NotImplementedError


class CoverageReranker(Reranker):
    """Add the fraction of distinct, content-bearing query tokens found in a unit."""

    name = "lexical_coverage"

    def __init__(self, weight: float = 0.25) -> None:
        if not math.isfinite(weight) or weight < 0:
            raise ValueError("coverage weight must be finite and non-negative")
        self.weight = float(weight)

    @staticmethod
    def coverage(query: str, text: str) -> float:
        terms = query_tokens(query)
        if not terms:
            return 0.0
        available = set(tokenize(text))
        return sum(term in available for term in terms) / len(terms)

    def rerank(self, query: str, results: Sequence[SearchResult], top_k: int = 5) -> list[SearchResult]:
        if top_k < 1:
            raise ValueError("top_k must be positive")
        reranked: list[SearchResult] = []
        for result in results:
            coverage = self.coverage(query, result.unit.search_text)
            components = dict(result.components)
            components[self.name] = {"coverage": coverage, "weight": self.weight}
            reranked.append(
                SearchResult(
                    unit=result.unit,
                    score=result.score + self.weight * coverage,
                    retriever=result.retriever,
                    components=components,
                )
            )
        reranked.sort(key=lambda item: (-item.score, item.unit.unit_id))
        return reranked[:top_k]
