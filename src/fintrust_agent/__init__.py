"""FinTrust-Agent: a small, offline, evidence-first QA reference implementation."""

__version__ = "0.1.0"

from .models import KnowledgeUnit, SearchResult

__all__ = ["KnowledgeUnit", "SearchResult", "__version__"]
