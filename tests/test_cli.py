import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from support import ROOT, load_questions


def without_latency(value):
    if isinstance(value, dict):
        return {key: without_latency(item) for key, item in value.items() if key != "latency_seconds"}
    if isinstance(value, list):
        return [without_latency(item) for item in value]
    return value


class CLITests(unittest.TestCase):
    def run_cli(self, seed, *arguments):
        env = dict(
            os.environ,
            PYTHONPATH=str(ROOT / "src"),
            PYTHONHASHSEED=seed,
            PYTHONDONTWRITEBYTECODE="1",
        )
        completed = subprocess.run(
            [sys.executable, "-m", "fintrust_agent.cli", *arguments],
            cwd=ROOT,
            env=env,
            check=True,
            capture_output=True,
            text=True,
        )
        return json.loads(completed.stdout)

    def test_ask_is_deterministic_across_hash_seeds(self):
        arguments = ("ask", "计算北辰银行2024年营业收入与净利润之差。")
        first = without_latency(self.run_cli("1", *arguments))
        second = without_latency(self.run_cli("999", *arguments))
        self.assertEqual(first, second)
        self.assertIn("87.6", first["answer"])

    def test_demo_and_evaluate_emit_json(self):
        demo = self.run_cli("7", "demo")
        self.assertEqual(len(demo["results"]), 4)
        report = self.run_cli("7", "evaluate", "--k", "3")
        self.assertEqual(report["dataset_cases"], len(load_questions()))
        self.assertIn("refusal", report["workflow"])
        self.assertEqual(report["reproducibility"]["k"], 3)

    def test_full_evaluation_is_deterministic_across_hash_seeds(self):
        first = self.run_cli("1", "evaluate", "--k", "5")
        second = self.run_cli("999", "evaluate", "--k", "5")
        self.assertEqual(first, second)

    def test_evaluation_output_passes_release_check_script(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "report.json"
            report = self.run_cli("7", "evaluate", "--k", "5", "--output", str(output))
            self.assertEqual(json.loads(output.read_text(encoding="utf-8")), report)
            baseline = Path(directory) / "baseline.json"
            baseline_report = json.loads(output.read_text(encoding="utf-8"))
            baseline_report["reproducibility"]["python_version"] = "matrix-dependent"
            baseline.write_text(json.dumps(baseline_report), encoding="utf-8")
            completed = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "scripts" / "check_evaluation.py"),
                    str(output),
                    "--baseline",
                    str(baseline),
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn("evaluation checks passed", completed.stdout)
        self.assertIn("normalized baseline matches", completed.stdout)


if __name__ == "__main__":
    unittest.main()
