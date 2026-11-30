import unittest
from support import unit

from fintrust_agent.models import SearchResult
from fintrust_agent.retrieval.reranker import CoverageReranker, Reranker


class ReverseReranker(Reranker):
    def rerank(self, query, results, top_k=5):
        return list(reversed(results))[:top_k]


class RerankerTests(unittest.TestCase):
    def test_coverage_improves_exact_label_match(self):
        unrelated = SearchResult(unit("a#other", "营业收入 100"), 0.1, "test")
        matching = SearchResult(unit("b#profit", "净利润 38.4"), 0.1, "test")
        results = CoverageReranker(weight=0.5).rerank("净利润是多少", [unrelated, matching], 2)
        self.assertEqual(results[0].unit.unit_id, "b#profit")
        self.assertEqual(results[0].components["lexical_coverage"]["coverage"], 1.0)

    def test_interface_is_pluggable(self):
        values = [SearchResult(unit("a#1", "a"), 2.0, "test"), SearchResult(unit("b#2", "b"), 1.0, "test")]
        self.assertEqual(ReverseReranker().rerank("x", values)[0].unit.unit_id, "b#2")

    def test_empty_query_and_validation(self):
        result = SearchResult(unit("a#1", "a"), 1.0, "test")
        reranker = CoverageReranker()
        self.assertEqual(reranker.rerank("", [result])[0].score, 1.0)
        with self.assertRaises(ValueError):
            CoverageReranker(-1)
        with self.assertRaises(ValueError):
            reranker.rerank("x", [result], 0)


if __name__ == "__main__":
    unittest.main()
