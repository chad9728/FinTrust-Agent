from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = str(ROOT / "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)

from fintrust_agent.config import build_system
from fintrust_agent.ingestion.markdown import content_hash
from fintrust_agent.models import KnowledgeUnit

CONFIG = ROOT / "configs" / "default.json"


def unit(unit_id: str, text: str, path: tuple[str, ...] = ("Document",)) -> KnowledgeUnit:
    return KnowledgeUnit(
        unit_id=unit_id,
        doc_id=unit_id.split("#")[0],
        document_version="1",
        section_path=path,
        page=1,
        anchor=unit_id.split("#")[-1],
        text=text,
        content_hash=content_hash(text),
        report_period="2024-FY",
        effective_date="2024-01-01",
        source_uri="synthetic://test",
        license="CC0-1.0",
    )


def load_questions() -> list[dict]:
    return json.loads((ROOT / "evals" / "data" / "questions.json").read_text(encoding="utf-8"))


def make_system():
    return build_system(CONFIG)
