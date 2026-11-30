"""Offline lexical hashing features. This is explicitly NOT a semantic model."""

from __future__ import annotations

import hashlib
import math
from typing import Iterable, Sequence

from ..models import KnowledgeUnit, SearchResult
from ..tokenizer import tokenize

HASHING_EMBEDDER_DESCRIPTION = "offline lexical hashing features; non-semantic; no neural embedding model"


class HashingEmbedder:
    """Signed feature hashing followed by L2 normalization.

    The representation captures token overlap only. It has no learned semantic
    representation and must not be described as a semantic embedding model.
    """

    description = HASHING_EMBEDDER_DESCRIPTION
    is_semantic = False

    def __init__(self, dimensions: int = 128) -> None:
        if not isinstance(dimensions, int) or isinstance(dimensions, bool) or dimensions < 8:
            raise ValueError("dimensions must be an integer >= 8")
        self.dimensions = dimensions

    def embed(self, text: str) -> tuple[float, ...]:
        vector = [0.0] * self.dimensions
        for token in tokenize(text):
            digest = hashlib.blake2b(token.encode("utf-8"), digest_size=16).digest()
            bucket = int.from_bytes(digest[:8], "big") % self.dimensions
            sign = 1.0 if digest[8] & 1 else -1.0
            vector[bucket] += sign
        norm = math.sqrt(math.fsum(value * value for value in vector))
        if norm == 0:
            return tuple(vector)
        return tuple(value / norm for value in vector)


class VectorRetriever:
    """Cosine retrieval over non-semantic, offline lexical hashing features."""

    name = "hashing_vector_nonsemantic"

    def __init__(self, units: Iterable[KnowledgeUnit], *, embedder: HashingEmbedder | None = None) -> None:
        self.units = list(units)
        self.embedder = embedder or HashingEmbedder()
        self._token_sets = [set(tokenize(unit.search_text)) for unit in self.units]
        self._vectors = [self.embedder.embed(unit.search_text) for unit in self.units]

    def search(self, query: str, top_k: int = 5) -> list[SearchResult]:
        if not isinstance(top_k, int) or isinstance(top_k, bool) or top_k < 1:
            raise ValueError("top_k must be a positive integer")
        query_vector = self.embedder.embed(query)
        query_tokens = set(tokenize(query))
        if not any(query_vector) or not query_tokens:
            return []
        results: list[SearchResult] = []
        for unit, document_tokens, document_vector in zip(self.units, self._token_sets, self._vectors):
            # A lexical collision filter prevents a completely disjoint OOV query
            # from being returned solely because signed hash buckets collided.
            if query_tokens.isdisjoint(document_tokens):
                continue
            score = math.fsum(a * b for a, b in zip(query_vector, document_vector))
            if score > 1e-12:
                results.append(SearchResult(unit=unit, score=score, retriever=self.name))
        results.sort(key=lambda item: (-item.score, item.unit.unit_id))
        return results[:top_k]
