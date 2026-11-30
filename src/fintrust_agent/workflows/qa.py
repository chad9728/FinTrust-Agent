"""A finite, extractive/template-only QA workflow with evidence and tool traces."""

from __future__ import annotations

import json
import math
import re
import time
from dataclasses import dataclass
from typing import Any, Callable, Optional, Sequence

from ..models import SearchResult
from ..retrieval.reranker import CoverageReranker, Reranker
from ..tokenizer import query_tokens
from ..tools.calculator import CalculatorTool

_CALC_WORDS = re.compile(r"计算|之差|差额|增长额|增加额|减少额|总和|合计|之和|calculate|difference|sum|total", re.I)
_COMPARE_WORDS = re.compile(r"比较|对比|增长|增加|减少|compare|increase|decrease", re.I)
_NEGATIVE = re.compile(r"没有披露|未披露|没有提供|未提供|没有记录|不对应|不构成|不是真实|全部数字|均为虚构")
_TABLE_SEPARATOR = re.compile(r"^\|?\s*:?-+")


@dataclass(frozen=True)
class NumericFact:
    label: str
    literal: str
    value: float
    unit: str
    line: str
    result: SearchResult


def route_question(question: str) -> str:
    years = set(re.findall(r"(?<!\d)(?:19|20)\d{2}(?!\d)", question))
    if _CALC_WORDS.search(question):
        return "multi_step" if len(years) >= 2 else "calculation"
    if len(years) >= 2 and _COMPARE_WORDS.search(question):
        return "multi_step"
    return "fact"


def _number(value: float) -> str:
    rounded = round(value, 10)
    return f"{rounded:.10f}".rstrip("0").rstrip(".") or "0"


def _table_cells(line: str) -> list[str]:
    stripped = line.strip()
    if not (stripped.startswith("|") and stripped.endswith("|")):
        return []
    return [cell.strip() for cell in stripped[1:-1].split("|")]


class FinTrustWorkflow:
    """A reliable-by-refusal MVP, not an LLM and not a general reasoning engine."""

    mode = "offline-extractive-template-no-llm"

    def __init__(
        self,
        retriever: Any,
        *,
        reranker: Optional[Reranker] = None,
        calculator: Optional[CalculatorTool] = None,
        config: Optional[dict[str, Any]] = None,
    ) -> None:
        self.retriever = retriever
        self.reranker = reranker or CoverageReranker()
        self.calculator = calculator or CalculatorTool()
        values = dict(config or {})
        self.top_k = int(values.get("top_k", 4))
        self.max_steps = int(values.get("max_steps", 6))
        self.max_retries = int(values.get("max_retries", 1))
        self.min_coverage = float(values.get("min_coverage", 0.7))
        self.timeout = float(values.get("tool_timeout_seconds", 5.0))
        if min(self.top_k, self.max_steps) < 1 or self.max_retries < 0:
            raise ValueError("top_k/max_steps must be positive and max_retries non-negative")
        if not 0 <= self.min_coverage <= 1 or not math.isfinite(self.timeout) or self.timeout <= 0:
            raise ValueError("min_coverage must be in [0,1] and timeout must be finite and positive")

    def answer(self, question: str) -> dict[str, Any]:
        if not isinstance(question, str) or not question.strip():
            raise ValueError("question must be a non-empty string")
        if len(question) > 1000:
            raise ValueError("question exceeds the 1000-character limit")
        question = question.strip()
        state: dict[str, Any] = {
            "traces": [],
            "steps": 0,
            "seen": set(),
            "termination": "running",
            "loop_detected": False,
            "system_error": None,
        }
        route = route_question(question)
        years = sorted(set(re.findall(r"(?<!\d)(?:19|20)\d{2}(?!\d)", question)))
        if len(years) > 2:
            # The MVP supports exactly two periods for comparisons/calculations.
            # Never discard a requested period merely because it is missing.
            answer, evidence, refused, reason = self._base_result("too_many_periods")
        elif len(years) > 1 and route == "fact":
            answer, evidence, refused, reason = self._base_result("unsupported_multi_period_question")
        elif route == "multi_step" and len(years) == 2:
            answer, evidence, refused, reason = self._multi_step(question, years, state)
        elif route == "calculation":
            answer, evidence, refused, reason = self._single_period_calculation(question, years, state)
        else:
            answer, evidence, refused, reason = self._fact(question, years, state)
        if state["termination"] == "running":
            state["termination"] = "refused" if refused else "answered"
        if state["termination"] == "system_error":
            status = "system_error"
            refused = None
            answer = "检索或计算工具执行失败，无法可靠回答。"
            evidence = []
        elif state["termination"] in {"max_steps", "loop_detected"}:
            status = "limit_exceeded"
        else:
            status = "refused" if refused else "answered"
        return {
            "question": question,
            "route": route,
            "mode": self.mode,
            "status": status,
            "answer": answer,
            "evidence": evidence,
            "refused": refused,
            "reason": reason,
            "tool_traces": state["traces"],
            "steps": state["steps"],
            "termination": state["termination"],
            "limits": {"max_steps": self.max_steps, "max_retries": self.max_retries},
        }

    def _base_result(self, reason: str) -> tuple[str, list[Any], bool, str]:
        return "无法根据当前离线文档可靠回答，因此拒答。", [], True, reason

    def _retrieve(
        self,
        query: str,
        state: dict[str, Any],
        *,
        required_year: Optional[str] = None,
    ) -> list[SearchResult]:
        arguments = {"query": query, "top_k": self.top_k, "required_year": required_year}
        signature = "retrieve:" + json.dumps(arguments, ensure_ascii=False, sort_keys=True)
        state["steps"] += 1
        trace: dict[str, Any] = {
            "step": state["steps"],
            "tool": "hybrid_retrieval",
            "arguments": arguments,
            "status": "ok",
            "error": None,
        }
        state["traces"].append(trace)
        if state["steps"] > self.max_steps:
            trace.update(status="limit_exceeded", error="max_steps exceeded")
            state["termination"] = "max_steps"
            return []
        if signature in state["seen"]:
            trace.update(status="loop_detected", error="identical retrieval arguments already executed")
            state["loop_detected"] = True
            state["termination"] = "loop_detected"
            return []
        state["seen"].add(signature)
        started = time.monotonic()
        try:
            results = self.retriever.search(query, self.top_k)
            results = self.reranker.rerank(query, results, self.top_k)
        except Exception as exc:  # tool boundary: errors become explicit, inspectable failures
            message = f"{type(exc).__name__}: {exc}"
            trace.update(status="error", error=message, result=[])
            state["termination"] = "system_error"
            state["system_error"] = message
            return []
        elapsed = time.monotonic() - started
        trace["latency_seconds"] = round(elapsed, 6)
        if elapsed > self.timeout:
            message = f"retrieval exceeded {self.timeout} seconds"
            trace.update(status="timeout", error=message, result=[])
            state["termination"] = "system_error"
            state["system_error"] = message
            return []
        trace["result"] = [
            {
                "unit_id": item.unit.unit_id,
                "score": round(item.score, 12),
                "coverage": item.components.get("lexical_coverage", {}).get("coverage"),
            }
            for item in results
        ]
        return results

    @staticmethod
    def _rewrite_query(query: str) -> str:
        rewritten = re.sub(
            r"请问|根据|按照|截至|是什么|是多少|多少|什么|如何|分别|计算|比较|情况|信息|数据|"
            r"请|的|了|吗|呢|在|中|为|是|有|并|？|\?",
            " ",
            query,
        )
        return " ".join(rewritten.split())

    def _retrieve_with_retry(
        self,
        query: str,
        state: dict[str, Any],
        *,
        required_year: Optional[str],
        validator: Callable[[Sequence[SearchResult]], bool],
    ) -> list[SearchResult]:
        results: list[SearchResult] = []
        for attempt in range(self.max_retries + 1):
            results = self._retrieve(query, state, required_year=required_year)
            state["traces"][-1]["attempt"] = attempt
            if validator(results) or state["termination"] != "running":
                break
            if attempt < self.max_retries:
                query = self._rewrite_query(query)
        return list(results)

    @staticmethod
    def _coverage(query: str, result: SearchResult) -> float:
        stored = result.components.get("lexical_coverage", {}).get("coverage")
        return float(stored) if stored is not None else CoverageReranker.coverage(query, result.unit.search_text)

    @staticmethod
    def _candidate_lines(text: str) -> list[str]:
        candidates: list[str] = []
        for raw_line in text.splitlines():
            for sentence in re.split(r"(?<=[。！？；])\s*", raw_line):
                line = sentence.strip()
                if not line or _NEGATIVE.search(line) or _TABLE_SEPARATOR.match(line):
                    continue
                cells = _table_cells(line)
                if cells and cells[0] in {"指标", "项目"}:
                    continue
                candidates.append(line)
        return candidates

    def _fact_candidate(
        self,
        question: str,
        results: Sequence[SearchResult],
        required_year: Optional[str],
    ) -> Optional[tuple[SearchResult, str, str]]:
        effective_query = bool(re.search(r"生效日期|什么时候生效|何时生效|effective date", question, re.I))
        for result in results:
            local_text = " ".join(result.unit.section_path[1:]) + "\n" + result.unit.text
            if required_year and required_year not in local_text:
                continue
            if self._coverage(question, result) < self.min_coverage:
                continue
            lines = self._candidate_lines(result.unit.text)
            if effective_query and result.unit.effective_date:
                # A document mentioning a requested year is not evidence that its
                # effective date belongs to that year.
                if required_year and not result.unit.effective_date.startswith(f"{required_year}-"):
                    continue
                snippet = lines[0] if lines else result.unit.text.strip()
                detail = f"生效日期为 {result.unit.effective_date}。"
                return result, snippet, detail
            best_line = ""
            best_coverage = -1.0
            for line in lines:
                coverage = CoverageReranker.coverage(question, " ".join(result.unit.section_path) + " " + line)
                if coverage > best_coverage:
                    best_line, best_coverage = line, coverage
            if not best_line:
                continue
            cells = _table_cells(best_line)
            if len(cells) >= 2 and re.fullmatch(r"-?\d+(?:\.\d+)?%?", cells[1]):
                detail = f"{cells[0]}：{cells[1]}"
                if len(cells) >= 3:
                    detail += f" {cells[2]}"
                detail += "。"
            else:
                detail = best_line
            return result, best_line, detail
        return None

    def _fact(
        self, question: str, years: list[str], state: dict[str, Any]
    ) -> tuple[Optional[str], list[Any], bool, Optional[str]]:
        required_year = years[0] if len(years) == 1 else None
        validator = lambda results: self._fact_candidate(question, results, required_year) is not None
        results = self._retrieve_with_retry(
            question, state, required_year=required_year, validator=validator
        )
        selected = self._fact_candidate(question, results, required_year)

        # A single line must not masquerade as a complete answer to a request
        # for several metrics. Numeric labels also let us detect missing-period
        # ambiguity without pretending to infer the user's intended period.
        numeric_facts = self._numeric_facts(question, results, required_year=required_year)
        if len({fact.label for fact in numeric_facts}) > 1:
            return self._base_result("unsupported_multi_metric_question")
        if required_year is None and numeric_facts:
            distinct_values = {(fact.label, fact.value, fact.unit) for fact in numeric_facts}
            periods = {self._numeric_period(fact) or "unknown" for fact in numeric_facts}
            if len(distinct_values) > 1 and len(periods) > 1:
                return self._base_result("ambiguous_report_period")

        if selected is None:
            effective_query = bool(re.search(r"生效日期|什么时候生效|何时生效|effective date", question, re.I))
            mismatched_date = required_year and any(
                item.unit.effective_date and not item.unit.effective_date.startswith(f"{required_year}-")
                for item in results
            )
            if effective_query and mismatched_date:
                return self._base_result("effective_date_year_mismatch")
            reason = state["termination"] if state["termination"] != "running" else "insufficient_positive_evidence"
            return self._base_result(reason)
        result, snippet, detail = selected
        unit = result.unit
        answer = f"根据 {unit.doc_id}（版本 {unit.document_version}），{detail}"
        return answer, [result.to_dict(snippet=snippet)], False, None

    def _numeric_facts(
        self,
        question: str,
        results: Sequence[SearchResult],
        *,
        required_year: Optional[str],
    ) -> list[NumericFact]:
        facts: list[NumericFact] = []
        for result in results:
            # The document title/report metadata may mention several periods. Numeric
            # extraction therefore requires the requested year in a non-root heading.
            path_text = " ".join(result.unit.section_path[1:])
            if required_year and required_year not in path_text:
                continue
            for line in self._candidate_lines(result.unit.text):
                cells = _table_cells(line)
                if len(cells) < 2 or cells[0] not in question:
                    continue
                if not re.fullmatch(r"-?\d+(?:\.\d+)?", cells[1]):
                    continue
                unit = cells[2] if len(cells) >= 3 else ""
                facts.append(
                    NumericFact(
                        label=cells[0],
                        literal=cells[1],
                        value=float(cells[1]),
                        unit=unit,
                        line=line,
                        result=result,
                    )
                )
        return facts

    @staticmethod
    def _numeric_period(fact: NumericFact) -> Optional[str]:
        """Return the single explicit year in a non-root section path."""
        years = set(re.findall(r"(?<!\d)(?:19|20)\d{2}(?!\d)", " ".join(fact.result.unit.section_path[1:])))
        return next(iter(years)) if len(years) == 1 else None

    def _select_numeric_fact(
        self,
        question: str,
        facts: Sequence[NumericFact],
        label: str,
    ) -> tuple[Optional[NumericFact], Optional[str]]:
        """Select only among best lexical matches; never pick an arbitrary value.

        Equal-relevance candidates with different values or units are ambiguous.
        Identical values are deduplicated to tolerate overlapping chunks.
        """
        candidates = [fact for fact in facts if fact.label == label]
        if not candidates:
            return None, "missing_calculation_operand"
        scored = [(self._coverage(question, fact.result), fact) for fact in candidates]
        best_score = max(score for score, _ in scored)
        best = [fact for score, fact in scored if math.isclose(score, best_score, abs_tol=1e-12)]
        distinct_values = {(fact.value, fact.unit) for fact in best}
        if len(distinct_values) > 1:
            return None, "ambiguous_operand"
        best.sort(key=lambda fact: (fact.result.unit.doc_id, fact.result.unit.unit_id, fact.line))
        return best[0], None

    def _single_period_calculation(
        self, question: str, years: list[str], state: dict[str, Any]
    ) -> tuple[Optional[str], list[Any], bool, Optional[str]]:
        required_year = years[0] if len(years) == 1 else None
        validator = lambda results: len(self._numeric_facts(question, results, required_year=required_year)) >= 2
        results = self._retrieve_with_retry(
            question, state, required_year=required_year, validator=validator
        )
        facts = self._numeric_facts(question, results, required_year=required_year)
        labels = sorted({fact.label for fact in facts}, key=lambda label: question.find(label))
        if len(labels) < 2:
            reason = state["termination"] if state["termination"] != "running" else "missing_calculation_operands"
            return self._base_result(reason)
        if len(labels) != 2:
            return self._base_result("unsupported_operand_count")
        chosen: list[NumericFact] = []
        for label in labels:
            selected, error = self._select_numeric_fact(question, facts, label)
            if error:
                return self._base_result(error)
            chosen.append(selected)
        if re.search(r"总和|合计|之和|sum|total", question, re.I):
            operator = "+"
        elif re.search(r"之差|差额|差|difference|minus", question, re.I):
            operator = "-"
        else:
            return self._base_result("unsupported_calculation_operation")
        return self._finish_calculation(chosen, operator, state)

    def _multi_step(
        self, question: str, years: list[str], state: dict[str, Any]
    ) -> tuple[Optional[str], list[Any], bool, Optional[str]]:
        if len(years) != 2:
            return self._base_result("too_many_periods" if len(years) > 2 else "missing_report_periods")
        all_facts: list[NumericFact] = []
        selected_label: Optional[str] = None
        for year in years:
            base = re.sub(r"(?<!\d)(?:19|20)\d{2}(?!\d)", " ", question)
            query = f"{year} {' '.join(base.split())}"
            validator = lambda results, y=year: bool(self._numeric_facts(question, results, required_year=y))
            results = self._retrieve_with_retry(query, state, required_year=year, validator=validator)
            facts = self._numeric_facts(question, results, required_year=year)
            if not facts:
                reason = state["termination"] if state["termination"] != "running" else f"missing_evidence_for_{year}"
                return self._base_result(reason)
            labels = {fact.label for fact in facts}
            if len(labels) != 1:
                return self._base_result("unsupported_multi_metric_question")
            label = next(iter(labels))
            if selected_label is not None and label != selected_label:
                return self._base_result("multi_step_metric_mismatch")
            selected_label = label
            selected, error = self._select_numeric_fact(question, facts, label)
            if error:
                return self._base_result(error)
            all_facts.append(selected)
        if re.search(r"总和|合计|之和|sum|total", question, re.I):
            operator = "+"
        elif re.search(r"增长额|增加额|提升额|increase", question, re.I):
            operator = "-"
            all_facts.reverse()  # chronological list -> later minus earlier
        elif re.search(r"减少额|下降额|decrease", question, re.I):
            operator = "-"
        else:
            return self._base_result("unsupported_multi_step_operation")
        if all_facts[0].label != all_facts[1].label:
            return self._base_result("multi_step_metric_mismatch")
        return self._finish_calculation(all_facts, operator, state)

    def _finish_calculation(
        self, facts: list[NumericFact], operator: str, state: dict[str, Any]
    ) -> tuple[Optional[str], list[Any], bool, Optional[str]]:
        if len(facts) != 2:
            return self._base_result("unsupported_operand_count")
        units = {fact.unit.strip() for fact in facts}
        if len(units) != 1:
            return self._base_result("incompatible_units")
        unit = next(iter(units))
        expression = f"{facts[0].literal}{operator}{facts[1].literal}"
        arguments = {"expression": expression}
        signature = "calculate:" + expression
        state["steps"] += 1
        trace: dict[str, Any] = {
            "step": state["steps"],
            "tool": self.calculator.name,
            "arguments": arguments,
            "status": "ok",
            "error": None,
        }
        state["traces"].append(trace)
        if state["steps"] > self.max_steps or signature in state["seen"]:
            trace.update(status="limit_exceeded", error="calculation blocked by step/loop guard")
            state["termination"] = "loop_detected" if signature in state["seen"] else "max_steps"
            return self._base_result(state["termination"])
        state["seen"].add(signature)
        started = time.monotonic()
        try:
            value = self.calculator.call(arguments)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)):
                raise ValueError("calculator result must be a finite number")
            value = float(value)
        except Exception as exc:
            trace.update(status="error", error=f"{type(exc).__name__}: {exc}")
            state["termination"] = "system_error"
            state["system_error"] = str(exc)
            return self._base_result("calculator_error")
        elapsed = time.monotonic() - started
        trace.update(result=_number(value), latency_seconds=round(elapsed, 6))
        if elapsed > self.timeout:
            message = f"calculator exceeded {self.timeout} seconds"
            trace.update(status="timeout", error=message)
            state["termination"] = "system_error"
            state["system_error"] = message
            return self._base_result("tool_timeout")
        if unit == "%" and operator == "-":
            unit = "百分点"
        answer = (
            f"按证据中的 {facts[0].label} 抽取值计算：{facts[0].literal} {operator} "
            f"{facts[1].literal} = {_number(value)}{(' ' + unit) if unit else ''}。"
            "该结果由安全 AST 计算器产生。"
        )
        grouped: dict[str, dict[str, Any]] = {}
        lines: dict[str, list[str]] = {}
        for fact in facts:
            unit_id = fact.result.unit.unit_id
            grouped.setdefault(unit_id, fact.result)
            lines.setdefault(unit_id, [])
            if fact.line not in lines[unit_id]:
                lines[unit_id].append(fact.line)
        evidence = [result.to_dict(snippet="\n".join(lines[unit_id])) for unit_id, result in grouped.items()]
        return answer, evidence, False, None
