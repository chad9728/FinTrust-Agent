"""A deliberately tiny AST calculator; arbitrary Python evaluation is impossible."""

from __future__ import annotations

import ast
import math
import re
from typing import Any, Mapping

_ALLOWED_CHARACTERS = re.compile(r"^[0-9+\-*/(). \t\r\n]+$")


class CalculationError(ValueError):
    """A safe, user-facing calculation failure."""


def calculate(expression: str) -> float:
    """Evaluate only finite decimal numbers, + - * /, parentheses, and unary +/-."""
    if not isinstance(expression, str):
        raise CalculationError("expression must be a string")
    if not expression.strip():
        raise CalculationError("expression must not be empty")
    if len(expression) > 200:
        raise CalculationError("expression exceeds the 200-character limit")
    if not _ALLOWED_CHARACTERS.fullmatch(expression):
        raise CalculationError("expression contains characters outside decimal arithmetic")
    try:
        tree = ast.parse(expression, mode="eval")
    except (SyntaxError, ValueError) as exc:
        raise CalculationError("invalid arithmetic syntax") from exc
    nodes = list(ast.walk(tree))
    if len(nodes) > 64:
        raise CalculationError("expression has too many syntax nodes")

    def visit(node: ast.AST, depth: int = 0) -> float:
        if depth > 24:
            raise CalculationError("expression nesting is too deep")
        if isinstance(node, ast.Expression):
            return visit(node.body, depth + 1)
        if isinstance(node, ast.Constant):
            if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
                raise CalculationError("only numeric constants are allowed")
            value = float(node.value)
            if not math.isfinite(value):
                raise CalculationError("numeric constants must be finite")
            return value
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            value = visit(node.operand, depth + 1)
            return value if isinstance(node.op, ast.UAdd) else -value
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div)):
            left = visit(node.left, depth + 1)
            right = visit(node.right, depth + 1)
            try:
                if isinstance(node.op, ast.Add):
                    value = left + right
                elif isinstance(node.op, ast.Sub):
                    value = left - right
                elif isinstance(node.op, ast.Mult):
                    value = left * right
                else:
                    if right == 0.0:
                        raise CalculationError("division by zero")
                    value = left / right
            except OverflowError as exc:
                raise CalculationError("arithmetic overflow") from exc
            if not math.isfinite(value):
                raise CalculationError("calculation result must be finite")
            return value
        raise CalculationError(f"unsupported syntax node: {type(node).__name__}")

    return visit(tree)


class CalculatorTool:
    """Function-calling-style adapter with a closed argument schema."""

    name = "safe_calculator"
    arguments_schema = {
        "type": "object",
        "properties": {"expression": {"type": "string", "maxLength": 200}},
        "required": ["expression"],
        "additionalProperties": False,
    }

    def call(self, arguments: Mapping[str, Any]) -> float:
        if not isinstance(arguments, Mapping):
            raise CalculationError("calculator arguments must be an object")
        if set(arguments) != {"expression"}:
            raise CalculationError("calculator requires exactly one 'expression' argument")
        return calculate(arguments["expression"])
