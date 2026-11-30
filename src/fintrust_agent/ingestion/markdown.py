"""Strict, standard-library-only Markdown heading and metadata parser."""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from datetime import date
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional

from ..models import KnowledgeUnit

_REQUIRED = ("doc_id", "document_version", "source_uri", "license")
_OPTIONAL = ("report_period", "effective_date", "page")
_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_PAGE = re.compile(r"^\s*<!--\s*page\s*:\s*(\d+)\s*-->\s*$", re.IGNORECASE)
_FENCE = re.compile(r"^\s*(`{3,}|~{3,})")


class MarkdownParseError(ValueError):
    """Raised when metadata or Markdown structure is invalid."""


def content_hash(text: str) -> str:
    """Hash normalized unit text; provenance fields are intentionally not hashed."""
    normalized = unicodedata.normalize("NFKC", text.replace("\r\n", "\n").replace("\r", "\n")).strip()
    return "sha256:" + hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def _scalar(value: str) -> Any:
    value = value.strip()
    if not value:
        return ""
    if value.startswith('"'):
        try:
            return json.loads(value)
        except json.JSONDecodeError as exc:
            raise MarkdownParseError(f"invalid quoted front matter value: {value}") from exc
    if value.startswith("'") and value.endswith("'"):
        return value[1:-1].replace("''", "'")
    if value in {"null", "Null", "NULL", "~"}:
        return None
    return value


def _front_matter(lines: list[str]) -> tuple[dict[str, Any], int]:
    if not lines or lines[0].strip() != "---":
        return {}, 0
    for end in range(1, len(lines)):
        if lines[end].strip() == "---":
            metadata: dict[str, Any] = {}
            for line_number, raw in enumerate(lines[1:end], start=2):
                if not raw.strip() or raw.lstrip().startswith("#"):
                    continue
                if ":" not in raw or raw[:1].isspace():
                    raise MarkdownParseError(
                        f"unsupported front matter at line {line_number}; use flat 'key: value' pairs"
                    )
                key, value = raw.split(":", 1)
                key = key.strip()
                if not re.fullmatch(r"[a-z][a-z0-9_]*", key):
                    raise MarkdownParseError(f"invalid front matter key at line {line_number}: {key!r}")
                if key in metadata:
                    raise MarkdownParseError(f"duplicate front matter key: {key}")
                metadata[key] = _scalar(value)
            return metadata, end + 1
    raise MarkdownParseError("front matter starts with '---' but has no closing delimiter")


def _load_companion(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise MarkdownParseError(f"cannot load companion metadata {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise MarkdownParseError("companion metadata must be a JSON object")
    return value


def _slug(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).lower().strip()
    text = re.sub(r"[^\w\-\s\u4e00-\u9fff]", "", text, flags=re.UNICODE)
    return re.sub(r"[-\s]+", "-", text).strip("-") or "section"


def parse_markdown(
    path: str | Path,
    *,
    metadata: Optional[Mapping[str, Any]] = None,
    companion_path: Optional[str | Path] = None,
) -> list[KnowledgeUnit]:
    """Parse one unit per heading's direct content.

    Metadata precedence is explicit ``metadata`` > companion JSON > front matter.
    By default, ``name.md`` looks for ``name.metadata.json``. The supported front
    matter subset is deliberately flat ``key: value`` syntax, not general YAML.
    ``<!-- page: N -->`` before a heading records its starting page.
    """
    source = Path(path)
    try:
        raw = source.read_text(encoding="utf-8")
    except OSError as exc:
        raise MarkdownParseError(f"cannot read Markdown document {source}: {exc}") from exc
    lines = raw.splitlines()
    front, body_start = _front_matter(lines)
    companion = source.with_suffix(".metadata.json") if companion_path is None else Path(companion_path)
    sidecar = _load_companion(companion) if companion.is_file() else {}
    merged = {**front, **sidecar, **dict(metadata or {})}
    missing = [key for key in _REQUIRED if not isinstance(merged.get(key), str) or not merged.get(key).strip()]
    if missing:
        raise MarkdownParseError(f"{source}: missing required string metadata: {', '.join(missing)}")
    unknown = set(merged) - set(_REQUIRED) - set(_OPTIONAL)
    if unknown:
        raise MarkdownParseError(f"{source}: unknown metadata fields: {', '.join(sorted(unknown))}")
    if merged.get("effective_date") is not None:
        effective = merged["effective_date"]
        if not isinstance(effective, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", effective):
            raise MarkdownParseError("effective_date must use ISO YYYY-MM-DD format")
        try:
            date.fromisoformat(effective)
        except ValueError as exc:
            raise MarkdownParseError(f"invalid effective_date: {effective}") from exc
    if merged.get("report_period") is not None and (
        not isinstance(merged["report_period"], str) or not merged["report_period"].strip()
    ):
        raise MarkdownParseError("report_period must be a non-empty string when provided")

    page_value = merged.get("page")
    if page_value is not None:
        try:
            page_value = int(page_value)
        except (TypeError, ValueError) as exc:
            raise MarkdownParseError("metadata page must be a positive integer") from exc
        if page_value < 1:
            raise MarkdownParseError("metadata page must be a positive integer")

    doc_id = str(merged["doc_id"]).strip()
    active_page: Optional[int] = page_value
    headings: list[tuple[int, str]] = []
    current_path: list[str] = []
    current_anchor = "document"
    current_page = active_page
    current_lines: list[str] = []
    units: list[KnowledgeUnit] = []
    anchor_counts: dict[str, int] = {}
    in_fence = False
    fence_marker = ""

    def flush() -> None:
        nonlocal current_lines
        text = "\n".join(current_lines).strip()
        current_lines = []
        if not text:
            return
        units.append(
            KnowledgeUnit(
                unit_id=f"{doc_id}#{current_anchor}",
                doc_id=doc_id,
                document_version=str(merged["document_version"]).strip(),
                section_path=tuple(current_path),
                page=current_page,
                anchor=current_anchor,
                text=text,
                content_hash=content_hash(text),
                report_period=(str(merged["report_period"]) if merged.get("report_period") is not None else None),
                effective_date=(str(merged["effective_date"]) if merged.get("effective_date") is not None else None),
                source_uri=str(merged["source_uri"]).strip(),
                license=str(merged["license"]).strip(),
            )
        )

    for raw_line in lines[body_start:]:
        fence = _FENCE.match(raw_line)
        if fence:
            marker = fence.group(1)[0]
            if not in_fence:
                in_fence, fence_marker = True, marker
            elif marker == fence_marker:
                in_fence = False
            current_lines.append(raw_line)
            continue
        if not in_fence:
            page_match = _PAGE.match(raw_line)
            if page_match:
                active_page = int(page_match.group(1))
                if active_page < 1:
                    raise MarkdownParseError("page directive must be a positive integer")
                if not "\n".join(current_lines).strip():
                    current_page = active_page
                continue
            heading = _HEADING.match(raw_line)
            if heading:
                flush()
                level = len(heading.group(1))
                title = heading.group(2).strip()
                while headings and headings[-1][0] >= level:
                    headings.pop()
                headings.append((level, title))
                current_path = [item[1] for item in headings]
                base = _slug(title)
                anchor_counts[base] = anchor_counts.get(base, 0) + 1
                suffix = anchor_counts[base]
                current_anchor = base if suffix == 1 else f"{base}-{suffix}"
                current_page = active_page
                continue
        current_lines.append(raw_line)
    flush()
    return units


def parse_documents(paths: Iterable[str | Path]) -> list[KnowledgeUnit]:
    units: list[KnowledgeUnit] = []
    seen: set[str] = set()
    for path in paths:
        for unit in parse_markdown(path):
            if unit.unit_id in seen:
                raise MarkdownParseError(f"duplicate unit_id across documents: {unit.unit_id}")
            seen.add(unit.unit_id)
            units.append(unit)
    return units
