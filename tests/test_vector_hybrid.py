import json
import math
import os
import subprocess
import sys
import unittest
from pathlib import Path
from support import ROOT, unit

from fintrust_agent.models import SearchResult
from fintrust_agent.retrieval.hybrid import reciprocal_rank_fusion
from fintrust_agent.retrieval.vector import HashingEmbedder, VectorRetriever


class VectorTests(unittest.TestCase):
    def test_hashing_is_explicitly_nonsemantic_and_normalized(self):
        embedder = HashingEmbedder(64)
        self.assertFalse(embedder.is_semantic)
        self.assertIn("non-semantic", embedder.description)
        vector = embedder.embed("净利润 2024")
        self.assertEqual(len(vector), 64)
        self.assertAlmostEqual(math.sqrt(sum(value * value for value in vector)), 1.0)
        self.assertTrue(all(value == 0 for value in embedder.embed("")))

    def test_hashing_is_stable_across_python_hash_seeds(self):
        outputs = []
        code = "from fintrust_agent.retrieval.vector import HashingEmbedder; import json; print(json.dumps(HashingEmbedder(32).embed('净利润 Bank')))"
        for seed in ("1", "98765"):
            env = dict(os.environ, PYTHONPATH=str(ROOT / "src"), PYTHONHASHSEED=seed)
            output = subprocess.check_output([sys.executable, "-c", code], env=env, text=True)
            outputs.append(json.loads(output))
        self.assertEqual(outputs[0], outputs[1])

    def test_vector_retrieval_exact_lexical_match(self):
        units = [unit("a#profit", "净利润 38.4"), unit("b#liquid", "流动性覆盖率 138.5")]
        results = VectorRetriever(units, embedder=HashingEmbedder(64)).search("流动性覆盖率", 2)
        self.assertEqual(results[0].unit.unit_id, "b#liquid")
        self.assertEqual(VectorRetriever(units).search("zzzz", 2), [])
        with self.assertRaises(ValueError):
            HashingEmbedder(2)


class RRFTests(unittest.TestCase):
    def test_rank_starts_at_one_and_raw_score_scale_is_not_fused(self):
        a, b, c = unit("a#x", "a"), unit("b#x", "b"), unit("c#x", "c")
        first = reciprocal_rank_fusion(
            {
                "one": [SearchResult(a, 9999.0, "one"), SearchResult(b, 1.0, "one")],
                "two": [SearchResult(c, 0.001, "two"), SearchResult(a, 0.0001, "two")],
            },
            top_k=3,
            rrf_k=60,
        )
        self.assertEqual(first[0].unit.unit_id, "a#x")
        self.assertAlmostEqual(first[0].score, 1 / 61 + 1 / 62)
        self.assertEqual(first[0].components["one"]["rank"], 1)
        self.assertEqual(first[0].components["two"]["rank"], 2)
        second = reciprocal_rank_fusion(
            {
                "one": [SearchResult(a, 1.0, "one"), SearchResult(b, 0.5, "one")],
                "two": [SearchResult(c, 9000.0, "two"), SearchResult(a, 8000.0, "two")],
            },
            top_k=3,
            rrf_k=60,
        )
        self.assertEqual([item.unit.unit_id for item in first], [item.unit.unit_id for item in second])
        self.assertAlmostEqual(first[0].score, second[0].score)

    def test_weights_and_parameters_are_validated(self):
        a = unit("a#x", "a")
        ranking = {"one": [SearchResult(a, 1.0, "one")]}
        weighted = reciprocal_rank_fusion(ranking, weights={"one": 2.0}, rrf_k=10)
        self.assertAlmostEqual(weighted[0].score, 2 / 11)
        with self.assertRaises(ValueError):
            reciprocal_rank_fusion(ranking, weights={"one": -1})
        with self.assertRaises(ValueError):
            reciprocal_rank_fusion(ranking, rrf_k=0)


if __name__ == "__main__":
    unittest.main()
