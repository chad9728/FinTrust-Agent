import copy
import json
import tempfile
import unittest
from pathlib import Path

from support import CONFIG, ROOT, load_questions, make_system, unit

from fintrust_agent.config import build_system, evaluate_system, validate_dataset
from fintrust_agent.evaluation.metrics import mrr, recall_at_k, refusal_metrics, retrieval_metrics, run_evaluation


def result(
    answer="ok",
    *,
    evidence=None,
    refused=False,
    status="answered",
    termination="answered",
    traces=None,
):
    return {
        "answer": answer,
        "evidence": copy.deepcopy(evidence if evidence is not None else []),
        "refused": refused,
        "reason": None,
        "tool_traces": copy.deepcopy(traces if traces is not None else []),
        "steps": 1,
        "status": status,
        "termination": termination,
    }


def fact_case(**overrides):
    case = {
        "id": "fact",
        "question": "question",
        "type": "fact",
        "expected_refused": False,
        "relevant_unit_ids": ["gold"],
        "expected_substrings": ["ok"],
    }
    case.update(overrides)
    return case


def calculation_case(**overrides):
    case = fact_case(
        id="calc",
        type="calculation",
        expected_expression="126.0-38.4",
        expected_value=87.6,
        expected_substrings=["87.6"],
    )
    case.update(overrides)
    return case


def calculator_trace(expression="126.0-38.4", value="87.6", status="ok"):
    return {
        "tool": "safe_calculator",
        "status": status,
        "arguments": {"expression": expression},
        "result": value,
    }


class StaticWorkflow:
    mode = "test"

    def __init__(self, output):
        self.output = output

    def answer(self, question):
        if isinstance(self.output, Exception):
            raise self.output
        return copy.deepcopy(self.output)


class MetricTests(unittest.TestCase):
    def test_recall_counts_all_relevant_and_mrr_uses_first_hit(self):
        self.assertEqual(recall_at_k(["a", "x"], ["a", "b"], 2), 0.5)
        self.assertEqual(mrr(["x", "a"], ["a", "b"], 2), 0.5)
        self.assertEqual(mrr(["x", "a"], ["a"], 1), 0.0)
        self.assertIsNone(recall_at_k(["a"], [], 2))
        self.assertIsNone(mrr(["a"], [], 2))
        with self.assertRaises(ValueError):
            recall_at_k([], [], 0)

    def test_unlabeled_refusal_cases_do_not_enter_retrieval_denominator(self):
        cases = [
            {"id": "answer", "relevant_unit_ids": ["a", "b"]},
            {"id": "refuse", "relevant_unit_ids": []},
        ]
        metrics = retrieval_metrics(cases, {"answer": ["x", "a"], "refuse": ["never"]}, 2)
        self.assertEqual(metrics["queries"], 1)
        self.assertEqual(metrics["recall_at_k"], 0.5)
        self.assertEqual(metrics["mrr_at_k"], 0.5)
        self.assertIsNone(retrieval_metrics([cases[1]], {}, 2)["recall_at_k"])

    def test_refusal_confusion_and_separate_error_rates(self):
        metrics = refusal_metrics([True, False, True, False], [True, True, False, False])
        self.assertEqual(metrics["refusal_accuracy"], 0.5)
        self.assertEqual(metrics["should_refuse_but_answered_rate"], 0.5)
        self.assertEqual(metrics["over_refusal_rate"], 0.5)
        self.assertEqual(
            metrics["confusion"],
            {"correct_refusal": 1, "missed_refusal": 1, "over_refusal": 1, "correctly_answered": 1},
        )
        self.assertIsNone(refusal_metrics([], [])["refusal_accuracy"])

    def test_answer_requires_normal_answer_and_nonempty_string_gold(self):
        abnormal = [
            result(status="system_error", termination="system_error", refused=None),
            result(status="limit_exceeded", termination="max_steps", refused=True),
            result(termination="answered", status=None),
            result(refused=None),
            result(answer=None),
        ]
        for output in abnormal:
            with self.subTest(output=output):
                workflow = run_evaluation([fact_case()], {}, StaticWorkflow(output))["workflow"]
                self.assertEqual(workflow["answerable_cases"], 1)
                self.assertEqual(workflow["answer_accuracy"], 0.0)
                self.assertIs(workflow["per_case"][0]["answer_correct"], False)
        for gold in (None, [], [""], ["   "], ["ok", ""], "ok"):
            with self.subTest(gold=gold):
                case = fact_case()
                if gold is None:
                    case.pop("expected_substrings")
                else:
                    case["expected_substrings"] = gold
                workflow = run_evaluation([case], {}, StaticWorkflow(result()))["workflow"]
                self.assertIs(workflow["per_case"][0]["answer_correct"], False)
                self.assertEqual(workflow["answer_accuracy"], 0.0)

    def test_internal_retriever_error_is_not_refusal_or_answer_success(self):
        from fintrust_agent.workflows.qa import FinTrustWorkflow

        class ExplodingRetriever:
            def search(self, query, top_k):
                raise RuntimeError("synthetic retrieval failure")

        workflow = FinTrustWorkflow(ExplodingRetriever(), config={"max_retries": 0})
        case = fact_case(expected_substrings=[])
        report = run_evaluation([case], {}, workflow)["workflow"]
        self.assertEqual(report["system_error_count"], 1)
        self.assertEqual(report["refusal"]["cases"], 0)
        self.assertIsNone(report["refusal"]["refusal_accuracy"])
        self.assertIsNone(report["per_case"][0]["refused"])
        self.assertEqual(report["per_case"][0]["termination"], "system_error")
        self.assertIs(report["per_case"][0]["answer_correct"], False)
        self.assertEqual(report["answer_accuracy"], 0.0)
        self.assertEqual(report["answerable_system_error_count"], 1)
        self.assertEqual(report["answerable_abnormal_count"], 1)

    def test_system_errors_are_not_counted_as_correct_refusals(self):
        class BrokenWorkflow:
            mode = "test"

            def answer(self, question):
                if question == "boom":
                    raise RuntimeError("synthetic failure")
                return result()

        cases = [
            fact_case(id="error", question="boom", type="unanswerable", expected_refused=True, relevant_unit_ids=[]),
            fact_case(id="valid", question="valid"),
        ]
        report = run_evaluation(cases, {}, BrokenWorkflow())["workflow"]
        self.assertEqual(report["system_error_count"], 1)
        self.assertEqual(report["refusal"]["cases"], 1)
        self.assertEqual(report["refusal"]["refusal_accuracy"], 1.0)
        self.assertIsNone(report["per_case"][0]["refusal_correct"])
        self.assertIs(report["per_case"][1]["answer_correct"], True)
        self.assertIs(report["per_case"][1]["supported_answer"], False)

    def test_calculation_requires_one_normal_matching_finite_trace(self):
        valid = result(
            answer="87.6",
            evidence=[{"unit_id": "gold"}],
            traces=[calculator_trace(expression=" 126.0 - 38.4 ")],
        )
        workflow = run_evaluation([calculation_case()], {}, StaticWorkflow(valid))["workflow"]
        self.assertEqual(workflow["calculation_cases"], 1)
        self.assertEqual(workflow["calculation_accuracy"], 1.0)
        self.assertEqual(workflow["calculator_tool_success_rate"], 1.0)
        self.assertIs(workflow["per_case"][0]["supported_answer"], True)

        invalid_outputs = {
            "same_value_wrong_expression": result(
                answer="87.6", traces=[calculator_trace(expression="0+87.6")]
            ),
            "multiple_traces": result(
                answer="87.6", traces=[calculator_trace(), calculator_trace()]
            ),
            "system_error_stale_trace": result(
                answer="87.6",
                refused=None,
                status="system_error",
                termination="system_error",
                traces=[calculator_trace()],
            ),
            "normal_refusal_stale_trace": result(
                answer="87.6",
                refused=True,
                status="refused",
                termination="refused",
                traces=[calculator_trace()],
            ),
            "nan": result(answer="87.6", traces=[calculator_trace(value="nan")]),
            "infinite": result(answer="87.6", traces=[calculator_trace(value="inf")]),
            "boolean": result(answer="87.6", traces=[calculator_trace(value=True)]),
        }
        for name, output in invalid_outputs.items():
            with self.subTest(name=name):
                workflow = run_evaluation([calculation_case()], {}, StaticWorkflow(output))["workflow"]
                self.assertIs(workflow["per_case"][0]["calculation_correct"], False)
                self.assertEqual(workflow["calculation_accuracy"], 0.0)
                self.assertEqual(workflow["calculator_tool_success_rate"], 0.0)
                self.assertIsNone(workflow["per_case"][0]["calculator_value"])

    def test_calculation_tolerance_and_no_commutative_expression_equivalence(self):
        outside = result(answer="87.6", traces=[calculator_trace(value="87.600001")])
        workflow = run_evaluation([calculation_case()], {}, StaticWorkflow(outside))["workflow"]
        self.assertEqual(workflow["calculator_tool_success_rate"], 1.0)
        self.assertEqual(workflow["calculation_accuracy"], 0.0)

        case = calculation_case(expected_expression="1+2", expected_value=3)
        swapped = result(answer="3", traces=[calculator_trace(expression="2 + 1", value="3")])
        workflow = run_evaluation([case], {}, StaticWorkflow(swapped))["workflow"]
        self.assertEqual(workflow["calculation_accuracy"], 0.0)

    def test_supported_answer_also_requires_calculation_correctness(self):
        output = result(
            answer="87.6",
            evidence=[{"unit_id": "gold"}],
            traces=[calculator_trace(expression="0+87.6", value="87.6")],
        )
        workflow = run_evaluation([calculation_case()], {}, StaticWorkflow(output))["workflow"]
        case = workflow["per_case"][0]
        self.assertIs(case["answer_correct"], True)
        self.assertIs(case["evidence_valid"], True)
        self.assertEqual(case["evidence_recall"], 1.0)
        self.assertIs(case["calculation_correct"], False)
        self.assertIs(case["supported_answer"], False)
        self.assertEqual(workflow["supported_answer_accuracy"], 0.0)

    def test_refused_calculation_gold_is_excluded_from_direct_metric_runner(self):
        case = calculation_case(expected_refused=True)
        refused = result(
            refused=True,
            status="refused",
            termination="refused",
            traces=[calculator_trace()],
        )
        workflow = run_evaluation([case], {}, StaticWorkflow(refused))["workflow"]
        self.assertEqual(workflow["calculation_cases"], 0)
        self.assertIsNone(workflow["calculation_accuracy"])
        self.assertIsNone(workflow["calculator_tool_success_rate"])
        self.assertIsNone(workflow["per_case"][0]["calculation_correct"])
        self.assertEqual(workflow["refusal"]["refusal_accuracy"], 1.0)
        self.assertEqual(workflow["evidence_gold_cases"], 0)

    def test_final_evidence_support_and_corpus_hash_validation(self):
        gold = unit("gold", "ok source")
        evidence = [{"unit_id": "gold", "content_hash": gold.content_hash}]
        workflow = run_evaluation(
            [fact_case()], {}, StaticWorkflow(result(evidence=evidence)), corpus_units=[gold]
        )["workflow"]
        case = workflow["per_case"][0]
        self.assertIs(case["evidence_valid"], True)
        self.assertEqual(case["evidence_recall"], 1.0)
        self.assertIs(case["supported_answer"], True)
        self.assertEqual(workflow["evidence_recall"], 1.0)
        self.assertEqual(workflow["evidence_hit_rate"], 1.0)
        self.assertEqual(workflow["supported_answer_accuracy"], 1.0)
        self.assertEqual(workflow["invalid_evidence_cases"], 0)

        for bad_evidence in (
            [{"unit_id": "gold", "content_hash": "sha256:wrong"}],
            [{"unit_id": "unknown", "content_hash": gold.content_hash}],
            [{"unit_id": "gold"}],
            ["not-an-object"],
        ):
            with self.subTest(bad_evidence=bad_evidence):
                workflow = run_evaluation(
                    [fact_case()],
                    {},
                    StaticWorkflow(result(evidence=bad_evidence)),
                    corpus_units=[gold],
                )["workflow"]
                self.assertIs(workflow["per_case"][0]["evidence_valid"], False)
                self.assertIs(workflow["per_case"][0]["supported_answer"], False)
                self.assertEqual(workflow["supported_answer_accuracy"], 0.0)
                self.assertEqual(workflow["invalid_evidence_cases"], 1)

    def test_partial_evidence_and_no_corpus_contract(self):
        first, second = unit("gold", "ok"), unit("other", "other")
        case = fact_case(relevant_unit_ids=["gold", "other"])
        evidence = [{"unit_id": "gold", "content_hash": first.content_hash}]
        workflow = run_evaluation(
            [case], {}, StaticWorkflow(result(evidence=evidence)), corpus_units=[first, second]
        )["workflow"]
        self.assertEqual(workflow["evidence_recall"], 0.5)
        self.assertEqual(workflow["evidence_hit_rate"], 1.0)
        self.assertIs(workflow["per_case"][0]["supported_answer"], False)

        # Without a corpus, only structural IDs and gold coverage are knowable.
        workflow = run_evaluation(
            [fact_case()], {}, StaticWorkflow(result(evidence=[{"unit_id": "gold"}]))
        )["workflow"]
        self.assertIs(workflow["per_case"][0]["evidence_valid"], True)
        self.assertIs(workflow["per_case"][0]["supported_answer"], True)
        self.assertEqual(workflow["supported_answer_accuracy"], 1.0)


class EvaluationIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.system = make_system()
        cls.cases = load_questions()

    def test_gold_references_exist(self):
        validate_dataset(self.cases, self.system.units)
        broken = copy.deepcopy(self.cases)
        broken[0]["relevant_unit_ids"] = ["not-a-real-unit"]
        with self.assertRaisesRegex(ValueError, "missing units"):
            validate_dataset(broken, self.system.units)

    def test_duplicate_case_id_is_data_error(self):
        broken = copy.deepcopy(self.cases)
        broken[1]["id"] = broken[0]["id"]
        with self.assertRaisesRegex(ValueError, "duplicate evaluation case"):
            validate_dataset(broken, self.system.units)

    def test_strict_gold_validation(self):
        variants = {}

        def add(name, mutate):
            case = copy.deepcopy(self.cases[0])
            mutate(case)
            variants[name] = case

        add("missing_substrings", lambda case: case.pop("expected_substrings"))
        add("empty_substrings", lambda case: case.update(expected_substrings=[]))
        add("empty_substring", lambda case: case.update(expected_substrings=[""]))
        add("blank_substring", lambda case: case.update(expected_substrings=[" "]))
        add("empty_type", lambda case: case.update(type=" "))
        add("duplicate_references", lambda case: case.update(relevant_unit_ids=[case["relevant_unit_ids"][0]] * 2))
        add("boolean_value", lambda case: case.update(expected_value=True, expected_expression="1"))
        add("nan_value", lambda case: case.update(expected_value=float("nan"), expected_expression="1"))
        add("infinite_value", lambda case: case.update(expected_value=float("inf"), expected_expression="1"))
        add("string_value", lambda case: case.update(expected_value="1", expected_expression="1"))
        add("value_without_expression", lambda case: case.update(expected_value=1))
        add("expression_without_value", lambda case: case.update(expected_expression="1"))
        add("blank_expression", lambda case: case.update(expected_value=1, expected_expression=" "))
        add(
            "refused_calculation_gold",
            lambda case: case.update(
                expected_refused=True,
                expected_substrings=[],
                expected_value=1,
                expected_expression="1",
            ),
        )
        add("refused_answer_gold", lambda case: case.update(expected_refused=True, expected_substrings=["x"]))
        for name, broken in variants.items():
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    validate_dataset([broken], self.system.units)

    def test_expected_refusal_can_have_independent_retrieval_gold(self):
        case = copy.deepcopy(self.cases[0])
        case.update(expected_refused=True, expected_substrings=[])
        validate_dataset([case], self.system.units)

    def test_real_evaluation_is_serializable_derived_and_supported(self):
        report = evaluate_system(self.system, k=5)
        workflow = report["workflow"]
        answerable = sum(case["expected_refused"] is False for case in self.cases)
        labeled = sum(bool(case["relevant_unit_ids"]) for case in self.cases)
        calculations = sum(
            case["expected_refused"] is False
            and "expected_value" in case
            and "expected_expression" in case
            for case in self.cases
        )
        self.assertEqual(report["dataset_cases"], len(self.cases))
        self.assertEqual(workflow["system_error_count"], 0)
        self.assertEqual(report["retrieval"]["hybrid_rrf"]["queries"], labeled)
        self.assertEqual(workflow["refusal"]["cases"], len(self.cases))
        self.assertEqual(workflow["answerable_cases"], answerable)
        self.assertEqual(workflow["calculation_cases"], calculations)
        self.assertEqual(workflow["answerable_abnormal_count"], 0)
        self.assertEqual(workflow["invalid_evidence_cases"], 0)
        for case in workflow["per_case"]:
            if not case["expected_refused"]:
                self.assertIs(case["answer_correct"], True)
                self.assertIs(case["supported_answer"], True)
                self.assertEqual(case["evidence_recall"], 1.0)
        json.dumps(report, allow_nan=False)
        for metrics in report["retrieval"].values():
            self.assertGreaterEqual(metrics["recall_at_k"], 0.0)
            self.assertLessEqual(metrics["recall_at_k"], 1.0)

    def test_reproducibility_metadata_and_document_order_invariance(self):
        first = evaluate_system(self.system, k=5)
        metadata = first["reproducibility"]
        self.assertEqual(metadata["package_version"], "0.1.0")
        self.assertEqual(metadata["k"], 5)
        self.assertEqual(metadata["case_count"], len(self.cases))
        self.assertEqual(metadata["unit_count"], len(self.system.units))
        self.assertEqual(metadata["document_count"], len(self.system.config["document_paths"]))
        for key in ("config_sha256", "dataset_sha256", "corpus_sha256"):
            self.assertRegex(metadata[key], r"^sha256:[0-9a-f]{64}$")
        self.assertIn("top_k", metadata["effective_retrieval"])
        self.assertIn("max_steps", metadata["effective_workflow"])
        self.assertNotIn(str(ROOT), json.dumps(metadata, ensure_ascii=False))

        config = json.loads(CONFIG.read_text(encoding="utf-8"))
        config["document_paths"] = [str(ROOT / item) for item in reversed(config["document_paths"])]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            path.write_text(json.dumps(config), encoding="utf-8")
            reversed_system = build_system(path)
        second = evaluate_system(reversed_system, dataset=ROOT / "evals/data/questions.json", k=5)
        self.assertEqual(first, second)


if __name__ == "__main__":
    unittest.main()
