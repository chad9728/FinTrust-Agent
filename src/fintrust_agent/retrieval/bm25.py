"""BM25 over deterministic multilingual lexical tokens."""

from __future__ import annotations

import math
from collections import Counter
from typing import Iterable

from ..models import KnowledgeUnit, SearchResult
from ..tokenizer import tokenize


class BM25Retriever:
    name = "bm25"

    def __init__(self, units: Iterable[KnowledgeUnit], *, k1: float = 1.5, b: float = 0.75) -> None:
        if not math.isfinite(k1) or not math.isfinite(b) or not 0 < k1 or not 0 <= b <= 1:
            raise ValueError("BM25 requires finite k1 > 0 and 0 <= b <= 1")
        self.units = list(units)
        self.k1, self.b = float(k1), float(b)
        self._tokens = [tokenize(unit.search_text) for unit in self.units]
        self._lengths = [len(tokens) for tokens in self._tokens]
        self._avgdl = sum(self._lengths) / len(self.units) if self.units else 0.0
        self._document_frequency: Counter[str] = Counter()
        for tokens in self._tokens:
            self._document_frequency.update(set(tokens))

    def search(self, query: str, top_k: int = 5) -> list[SearchResult]:
        if not isinstance(top_k, int) or isinstance(top_k, bool) or top_k < 1:
            raise ValueError("top_k must be a positive integer")
        query_terms = Counter(tokenize(query))
        if not self.units or not query_terms:
            return []
        count = len(self.units)
        results: list[SearchResult] = []
        for index, unit in enumerate(self.units):
            frequencies = Counter(self._tokens[index])
            score = 0.0
            for term, query_frequency in query_terms.items():
                df = self._document_frequency.get(term, 0)
                if not df:
                    continue
                tf = frequencies.get(term, 0)
                if not tf:
                    continue
                idf = math.log(1.0 + (count - df + 0.5) / (df + 0.5))
                denominator = tf + self.k1 * (
                    1.0 - self.b + self.b * self._lengths[index] / self._avgdl
                )
                score += query_frequency * idf * (tf * (self.k1 + 1.0) / denominator)
            if score > 0:
                results.append(SearchResult(unit=unit, score=score, retriever=self.name))
        results.sort(key=lambda item: (-item.score, item.unit.unit_id))
        return results[:top_k]
