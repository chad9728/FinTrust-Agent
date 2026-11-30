import unittest
import support  # Adds src/ for the documented plain unittest command.

from fintrust_agent.tokenizer import query_tokens, tokenize


class TokenizerTests(unittest.TestCase):
    def test_english_numbers_case_and_nfkc(self):
        self.assertEqual(tokenize("ＦＯＯ Bar_2 １２.５%"), ["foo", "bar_2", "12.5%"])

    def test_chinese_unigrams_and_bigrams(self):
        self.assertEqual(tokenize("净利润"), ["净", "利", "润", "净利", "利润"])
        self.assertEqual(tokenize(""), [])

    def test_mixed_chinese_and_english(self):
        tokens = tokenize("Bank 银行 2024")
        self.assertIn("bank", tokens)
        self.assertIn("银行", tokens)
        self.assertIn("2024", tokens)

    def test_query_coverage_removes_question_boilerplate(self):
        terms = query_tokens("请问北辰银行2024年的净利润是多少？")
        self.assertIn("净利", terms)
        self.assertIn("2024", terms)
        self.assertNotIn("多少", terms)
        self.assertNotIn("净", terms)
        effective_terms = query_tokens("明远资产当前估值政策的生效日期是什么？")
        self.assertNotIn("当前", effective_terms)
        self.assertNotIn("产当", effective_terms)

    def test_type_validation(self):
        with self.assertRaises(TypeError):
            tokenize(None)


if __name__ == "__main__":
    unittest.main()
