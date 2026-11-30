"""Regression tests for defects found during the MVP self-review."""

import math
import unittest

from fintrust_agent.config import build_system
from fintrust_agent.models import SearchResult
from fintrust_agent.retrieval.bm25 import BM25Retriever
from fintrust_agent.retrieval.hybrid import reciprocal_rank_fusion
from fintrust_agent.retrieval.reranker import CoverageReranker
from fintrust_agent.workflows.qa import FinTrustWorkflow
from support import CONFIG, unit


class StaticRetriever:
    def __init__(self, units):
        self.units = units

    def search(self, query, top_k):
        return [SearchResult(item, 1.0, "static") for item in self.units[:top_k]]


class AnswerReliabilityRegressionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.workflow = build_system(CONFIG).workflow

    def test_effective_date_must_match_requested_year(self):
        result = self.workflow.answer("明远资产2025年的生效日期是什么？")
        self.assertEqual(result["status"], "refused")
        self.assertEqual(result["reason"], "effective_date_year_mismatch")
        self.assertEqual(result["evidence"], [])

    def test_incompatible_units_are_not_subtracted(self):
        result = self.workflow.answer("计算北辰银行2024年营业收入与不良贷款率之差。")
        self.assertEqual(result["status"], "refused")
        self.assertEqual(result["reason"], "incompatible_units")
        self.assertFalse(any(t["tool"] == "safe_calculator" for t in result["tool_traces"]))

    def test_multi_period_fact_is_not_answered_with_only_one_period(self):
        result = self.workflow.answer("北辰银行2023年和2024年的净利润分别是多少？")
        self.assertEqual(result["status"], "refused")
        self.assertEqual(result["reason"], "unsupported_multi_period_question")

    def test_multi_metric_fact_is_not_answered_with_only_one_metric(self):
        result = self.workflow.answer("北辰银行2024年的净利润和营业收入分别是多少？")
        self.assertEqual(result["status"], "refused")
        self.assertEqual(result["reason"], "unsupported_multi_metric_question")

    def test_missing_period_is_refused_when_values_differ(self):
        result = self.workflow.answer("北辰银行的净利润是多少？")
        self.assertEqual(result["status"], "refused")
        self.assertEqual(result["reason"], "ambiguous_report_period")

    def test_ambiguous_operands_are_not_arbitrarily_selected(self):
        def make_unit(doc_id, company, revenue, profit):
            return unit(
                doc_id,
                f"{company} 2024 年度指标\n"
                "| 指标 | 数值 | 单位 |\n|---|---:|---|\n"
                f"| 营业收入 | {revenue} | 亿元 |\n"
                f"| 净利润 | {profit} | 亿元 |",
                ("根文档", f"{company} 2024 年度指标"),
            )

        units = [
            make_unit("a#main", "甲公司", "10.0", "2.0"),
            make_unit("b#main", "乙公司", "20.0", "4.0"),
        ]
        workflow = FinTrustWorkflow(
            StaticRetriever(units),
            reranker=CoverageReranker(),
            config={"top_k": 4, "max_retries": 0, "min_coverage": 0.0},
        )
        result = workflow.answer("计算2024年营业收入与净利润之差。")
        self.assertEqual(result["status"], "refused")
        self.assertEqual(result["reason"], "ambiguous_operand")
        self.assertEqual(result["evidence"], [])

        explicit = workflow.answer("计算甲公司2024年营业收入与净利润之差。")
        self.assertEqual(explicit["status"], "answered")
        self.assertIn("8 亿元", explicit["answer"])
        self.assertEqual([e["unit_id"] for e in explicit["evidence"]], ["a#main"])

    def test_more_than_two_periods_are_not_silently_truncated(self):
        result = self.workflow.answer("计算北辰银行2023年、2024年和2025年净利润的总和。")
        self.assertEqual(result["status"], "refused")
        self.assertEqual(result["reason"], "too_many_periods")

    def test_more_than_two_operands_are_not_silently_truncated(self):
        result = self.workflow.answer("计算北辰银行2024年营业收入、净利润与总资产的总和。")
        self.assertEqual(result["status"], "refused")
        self.assertEqual(result["reason"], "unsupported_operand_count")

    def test_unexpected_calculator_exception_is_structured(self):
        class BrokenCalculator:
            name = "safe_calculator"

            def call(self, arguments):
                raise RuntimeError("synthetic calculator failure")

        workflow = FinTrustWorkflow(
            build_system(CONFIG).retrievers["hybrid_rrf"],
            calculator=BrokenCalculator(),
            config={"max_retries": 0},
        )
        result = workflow.answer("计算北辰银行2024年营业收入与净利润之差。")
        self.assertEqual(result["status"], "system_error")
        self.assertIsNone(result["refused"])

    def test_nonfinite_custom_calculator_result_is_system_error(self):
        class NonFiniteCalculator:
            name = "safe_calculator"

            def call(self, arguments):
                return math.nan

        workflow = FinTrustWorkflow(
            build_system(CONFIG).retrievers["hybrid_rrf"],
            calculator=NonFiniteCalculator(),
            config={"max_retries": 0},
        )
        result = workflow.answer("计算北辰银行2024年营业收入与净利润之差。")
        self.assertEqual(result["status"], "system_error")
        self.assertIsNone(result["refused"])
        self.assertEqual(result["tool_traces"][-1]["status"], "error")


class ConfigurationRegressionTests(unittest.TestCase):
    def test_nonfinite_parameters_are_rejected(self):
        sample = unit("a#x", "净利润 1.0", ("根文档", "2024 指标"))
        constructors = [
            lambda: BM25Retriever([sample], k1=math.inf),
            lambda: BM25Retriever([sample], b=math.nan),
            lambda: CoverageReranker(math.nan),
            lambda: FinTrustWorkflow(None, config={"tool_timeout_seconds": math.nan}),
        ]
        for constructor in constructors:
            with self.subTest(constructor=constructor), self.assertRaises(ValueError):
                constructor()

    def test_all_zero_active_rrf_weights_are_rejected(self):
        sample = unit("a#x", "净利润 1.0", ("根文档", "2024 指标"))
        with self.assertRaises(ValueError):
            reciprocal_rank_fusion(
                {"zero": [SearchResult(sample, 1.0, "zero")]},
                weights={"zero": 0.0},
            )


if __name__ == "__main__":
    unittest.main()
