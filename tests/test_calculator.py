import unittest
import support  # Adds src/ for the documented plain unittest command.

from fintrust_agent.tools.calculator import CalculationError, CalculatorTool, calculate


class CalculatorTests(unittest.TestCase):
    def test_precedence_parentheses_and_unary_signs(self):
        self.assertAlmostEqual(calculate("126.0 - 38.4"), 87.6)
        self.assertEqual(calculate("-(2 + 3) * +4"), -20.0)
        self.assertEqual(calculate("8 / (2 * 2)"), 2.0)

    def test_arbitrary_python_and_unsupported_operators_are_rejected(self):
        attacks = [
            "__import__('os').system('echo unsafe')",
            "open('README.md')",
            "nan", "inf", "1e309", "2**3", "(1).__class__", "[1][0]", "True + 1", "1 if 1 else 2",
        ]
        for expression in attacks:
            with self.subTest(expression=expression), self.assertRaises(CalculationError):
                calculate(expression)

    def test_input_limits_and_nonfinite_syntax(self):
        for expression in ("", "   ", "1/0", "1 +", "1" * 201, "1+" * 40 + "1", "-" * 30 + "1"):
            with self.subTest(expression=expression[:30]), self.assertRaises(CalculationError):
                calculate(expression)
        with self.assertRaises(CalculationError):
            calculate(None)

    def test_closed_function_calling_schema(self):
        tool = CalculatorTool()
        self.assertEqual(tool.arguments_schema["additionalProperties"], False)
        self.assertEqual(tool.call({"expression": "2+3"}), 5.0)
        for arguments in ({}, {"expression": "2+3", "extra": 1}, {"other": "2+3"}, None):
            with self.subTest(arguments=arguments), self.assertRaises(CalculationError):
                tool.call(arguments)


if __name__ == "__main__":
    unittest.main()
