import copy
import json
import tempfile
import time
import unittest
from pathlib import Path
from support import CONFIG, ROOT, make_system

from fintrust_agent.config import build_system
from fintrust_agent.retrieval.reranker import CoverageReranker
from fintrust_agent.workflows.qa import FinTrustWorkflow, route_question


class WorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.system = make_system()

    def ask(self, question):
        return self.system.workflow.answer(question)

    def test_fact_is_extractive_with_correct_period_and_provenance(self):
        result = self.ask("北辰银行2024年的营业收入是多少？")
        self.assertFalse(result["refused"])
        self.assertIn("126.0", result["answer"])
        self.assertNotIn("118.0", result["answer"])
        self.assertEqual(result["evidence"][0]["unit_id"], "beichen-bank-2024#2024-年度主要指标")
        self.assertEqual(result["evidence"][0]["page"], 2)
        self.assertEqual(result["evidence"][0]["source_uri"], "synthetic://fintrust-agent/beichen-bank-2024")
        self.assertEqual(result["mode"], "offline-extractive-template-no-llm")

    def test_comparative_year_does_not_use_current_year_row(self):
        result = self.ask("北辰银行2023年的不良贷款率是多少？")
        self.assertFalse(result["refused"])
        self.assertIn("1.12", result["answer"])
        self.assertNotIn("1.08", result["answer"])

    def test_effective_date_metadata_query_regression(self):
        result = self.ask("明远资产当前估值政策的生效日期是什么？")
        self.assertFalse(result["refused"])
        self.assertIn("2024-03-01", result["answer"])
        self.assertTrue(result["evidence"])

    def test_calculation_uses_safe_tool_and_expression_trace(self):
        result = self.ask("计算北辰银行2024年营业收入与净利润之差。")
        self.assertFalse(result["refused"])
        self.assertIn("87.6", result["answer"])
        trace = next(item for item in result["tool_traces"] if item["tool"] == "safe_calculator")
        self.assertEqual(trace["arguments"], {"expression": "126.0-38.4"})
        self.assertEqual(trace["status"], "ok")
        self.assertEqual(float(trace["result"]), 87.6)

    def test_calculator_failure_is_system_error_not_refusal(self):
        from fintrust_agent.tools.calculator import CalculationError

        class BrokenCalculator:
            name = "safe_calculator"

            def call(self, arguments):
                raise CalculationError("synthetic calculator failure")

        workflow = FinTrustWorkflow(
            self.system.retrievers["hybrid_rrf"], reranker=CoverageReranker(), calculator=BrokenCalculator()
        )
        result = workflow.answer("计算北辰银行2024年营业收入与净利润之差。")
        self.assertEqual(result["status"], "system_error")
        self.assertEqual(result["termination"], "system_error")
        self.assertIsNone(result["refused"])
        self.assertEqual(result["tool_traces"][-1]["status"], "error")

    def test_multi_step_retrieves_both_periods_and_calculates(self):
        result = self.ask("比较2023年和2024年北辰银行净利润，并计算增长额。")
        self.assertFalse(result["refused"], result)
        self.assertIn("6.4", result["answer"])
        self.assertEqual(
            {item["unit_id"] for item in result["evidence"]},
            {"beichen-bank-2024#2023-年度可比指标", "beichen-bank-2024#2024-年度主要指标"},
        )
        self.assertGreaterEqual(len(result["tool_traces"]), 3)

    def test_multi_step_sum(self):
        result = self.ask("计算北辰银行2023年与2024年净利润的总和。")
        self.assertFalse(result["refused"], result)
        self.assertIn("70.4", result["answer"])

    def test_absent_and_not_disclosed_questions_are_explicit_refusals(self):
        for question in ("北辰银行2024年的现金股息是多少？", "星港证券2024年的净利润是多少？"):
            with self.subTest(question=question):
                result = self.ask(question)
                self.assertTrue(result["refused"])
                self.assertIn("拒答", result["answer"])
                self.assertEqual(result["evidence"], [])
                self.assertIsNotNone(result["reason"])

    def test_unavailable_future_period_is_not_answered_from_current_data(self):
        for question in ("北辰银行2025年的净利润是多少？", "明远资产2025年生效的估值政策版本是什么？"):
            with self.subTest(question=question):
                result = self.ask(question)
                self.assertTrue(result["refused"], result)

    def test_repeated_query_loop_is_detected_without_recalling_tool(self):
        result = self.ask("zzzz")
        self.assertTrue(result["refused"])
        self.assertEqual(result["termination"], "loop_detected")
        self.assertLessEqual(result["steps"], 2)
        self.assertIn("loop_detected", [trace["status"] for trace in result["tool_traces"]])

    def test_step_limit_is_enforced(self):
        workflow = FinTrustWorkflow(
            self.system.retrievers["hybrid_rrf"],
            reranker=CoverageReranker(),
            config={"top_k": 4, "max_steps": 1, "max_retries": 1},
        )
        result = workflow.answer("北辰银行2024年的现金股息是多少？")
        self.assertTrue(result["refused"])
        self.assertEqual(result["termination"], "max_steps")
        self.assertEqual(result["steps"], 2)

    def test_timeout_is_structured(self):
        class SlowRetriever:
            def search(self, query, top_k):
                time.sleep(0.005)
                return []

        workflow = FinTrustWorkflow(SlowRetriever(), config={"max_retries": 0, "tool_timeout_seconds": 0.0001})
        result = workflow.answer("anything")
        self.assertIsNone(result["refused"])
        self.assertEqual(result["status"], "system_error")
        self.assertEqual(result["termination"], "system_error")
        self.assertEqual(result["tool_traces"][0]["status"], "timeout")

    def test_routing_and_json_structure(self):
        self.assertEqual(route_question("净利润是多少"), "fact")
        self.assertEqual(route_question("计算净利润之差"), "calculation")
        self.assertEqual(route_question("比较2023和2024并计算增长额"), "multi_step")
        json.dumps(self.ask("北辰银行2024年的营业收入是多少？"), ensure_ascii=False, allow_nan=False)
        with self.assertRaises(ValueError):
            self.system.workflow.answer("")

    def test_document_order_does_not_change_answer_or_evidence(self):
        config = json.loads(CONFIG.read_text(encoding="utf-8"))
        config["document_paths"] = [str(ROOT / item) for item in reversed(config["document_paths"])]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            path.write_text(json.dumps(config), encoding="utf-8")
            reversed_system = build_system(path)
        first = self.ask("比较2023年和2024年北辰银行净利润，并计算增长额。")
        second = reversed_system.workflow.answer(first["question"])
        self.assertEqual(first["answer"], second["answer"])
        self.assertEqual(first["evidence"], second["evidence"])


if __name__ == "__main__":
    unittest.main()
