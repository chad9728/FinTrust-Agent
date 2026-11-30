import unittest
from support import unit

from fintrust_agent.retrieval.bm25 import BM25Retriever


class BM25Tests(unittest.TestCase):
    def setUp(self):
        self.units = [
            unit("a#one", "净利润 38.4 亿元"),
            unit("b#two", "流动性覆盖率 138.5%"),
            unit("c#three", "净利润为 32.0 亿元，另有净利润说明"),
        ]

    def test_relevant_document_ranks_first(self):
        results = BM25Retriever(self.units).search("流动性覆盖率", 3)
        self.assertEqual(results[0].unit.unit_id, "b#two")
        self.assertTrue(all(item.score > 0 for item in results))

    def test_empty_index_empty_query_and_oov(self):
        self.assertEqual(BM25Retriever([]).search("anything"), [])
        index = BM25Retriever(self.units)
        self.assertEqual(index.search(""), [])
        self.assertEqual(index.search("？？？"), [])
        self.assertEqual(index.search("zzzz-unseen"), [])

    def test_ties_are_stable_by_unit_id(self):
        units = [unit("z#last", "相同文本"), unit("a#first", "相同文本")]
        first = BM25Retriever(units).search("相同文本", 2)
        second = BM25Retriever(list(reversed(units))).search("相同文本", 2)
        self.assertEqual([item.unit.unit_id for item in first], ["a#first", "z#last"])
        self.assertEqual([item.unit.unit_id for item in first], [item.unit.unit_id for item in second])

    def test_invalid_parameters(self):
        for kwargs in ({"k1": 0}, {"b": -0.1}, {"b": 1.1}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                BM25Retriever(self.units, **kwargs)
        index = BM25Retriever(self.units)
        for top_k in (0, -1, 1.5, True):
            with self.subTest(top_k=top_k), self.assertRaises(ValueError):
                index.search("净利润", top_k)


if __name__ == "__main__":
    unittest.main()
