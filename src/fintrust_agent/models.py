"""Shared, serializable data models."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass(frozen=True)
class KnowledgeUnit:
    """A structure-aware Markdown unit and its provenance."""

    unit_id: str
    doc_id: str
    document_version: str
    section_path: tuple[str, ...]
    page: Optional[int]
    anchor: str
    text: str
    content_hash: str
    report_period: Optional[str]
    effective_date: Optional[str]
    source_uri: str
    license: str

    @property
    def search_text(self) -> str:
        """Headings and period metadata are searchable, but not presented as quotes."""
        period = self.report_period or ""
        return "\n".join((" ".join(self.section_path), period, self.text)).strip()

    def to_dict(self, include_text: bool = True) -> dict[str, Any]:
        result: dict[str, Any] = {
            "unit_id": self.unit_id,
            "doc_id": self.doc_id,
            "document_version": self.document_version,
            "section_path": list(self.section_path),
            "page": self.page,
            "anchor": self.anchor,
            "content_hash": self.content_hash,
            "report_period": self.report_period,
            "effective_date": self.effective_date,
            "source_uri": self.source_uri,
            "license": self.license,
        }
        if include_text:
            result["text"] = self.text
        return result


@dataclass
class SearchResult:
    """A retrieval result; component scores remain inspectable after fusion."""

    unit: KnowledgeUnit
    score: float
    retriever: str
    components: dict[str, Any] = field(default_factory=dict)

    def to_dict(self, snippet: Optional[str] = None) -> dict[str, Any]:
        evidence = self.unit.to_dict(include_text=snippet is None)
        if snippet is not None:
            evidence["text"] = snippet
        evidence.update(
            {
                "score": round(float(self.score), 12),
                "retriever": self.retriever,
                "components": self.components,
            }
        )
        return evidence
