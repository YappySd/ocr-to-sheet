"""Перехресні перевірки полів: безпечне обчислення виразів на кшталт «net * 0.2»."""

from __future__ import annotations

import ast
import operator
from decimal import Decimal

_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
        ast.Div: operator.truediv}


def _parse(expr: str) -> ast.AST:
    try:
        tree = ast.parse(expr, mode="eval")
    except SyntaxError as exc:
        raise ValueError(f"не вдалося розібрати вираз {expr!r}") from exc
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Expression, ast.BinOp, ast.UnaryOp, ast.USub, ast.Name,
                                 ast.Load, ast.Constant, *_OPS)):
            raise ValueError(f"у виразі {expr!r} дозволені лише поля, числа і + - * /")
        if isinstance(node, ast.Constant) and not isinstance(node.value, (int, float)):
            raise ValueError(f"у виразі {expr!r} дозволені лише числа")
    return tree


def names_in(expr: str) -> set[str]:
    return {n.id for n in ast.walk(_parse(expr)) if isinstance(n, ast.Name)}


def evaluate(expr: str, values: dict[str, Decimal]) -> Decimal:
    def ev(node):
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant):
            return Decimal(str(node.value))
        if isinstance(node, ast.Name):
            return Decimal(values[node.id])
        if isinstance(node, ast.UnaryOp):
            return -ev(node.operand)
        return _OPS[type(node.op)](ev(node.left), ev(node.right))

    return ev(_parse(expr)).quantize(Decimal("0.01"))
