# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/stat_formula.py -- the arithmetic of the multi-source formula tile
# (POST /api/widget-aggregate/multi), moved out of router_stat.py in T2429 when
# the request caps were added. Pure: no DB, no FastAPI state.
import ast as _ast

from fastapi import HTTPException

FORMULA_BINOPS = {
    _ast.Add:  lambda a, b: a + b,
    _ast.Sub:  lambda a, b: a - b,
    _ast.Mult: lambda a, b: a * b,
    _ast.Div:  lambda a, b: a / b if b else 0.0,
}

# T2429 (audit part 23): one request could queue any number of full-table
# aggregations and send a formula of any length. A tile names its sources A..Z,
# and a real formula is a short arithmetic line.
MULTI_MAX_SOURCES = 26
MULTI_MAX_FORMULA = 500


def check_multi_limits(sources, formula):
    """400 past the caps, with a sentence the tile can show."""
    if not isinstance(sources, dict) or len(sources) > MULTI_MAX_SOURCES:
        raise HTTPException(400, f"A formula tile takes at most {MULTI_MAX_SOURCES} sources")
    if not all(isinstance(s, dict) for s in sources.values()):   # T2659: was a 500
        raise HTTPException(422, "Every source of a formula tile must be an object")
    if len(formula or "") > MULTI_MAX_FORMULA:
        raise HTTPException(400, f"The formula is longer than {MULTI_MAX_FORMULA} characters")


def safe_formula_eval(expr, ns):
    """Evaluate an arithmetic formula over the source values in ns.
    Only + - * / , parentheses, unary +/-, numeric literals and the source
    variable names are allowed; anything else raises ValueError. Replaces a
    previous eval() that was unsafe on user-supplied input."""
    tree = _ast.parse(expr, mode="eval")

    def _ev(node):
        if isinstance(node, _ast.Expression):
            return _ev(node.body)
        if isinstance(node, _ast.BinOp) and type(node.op) in FORMULA_BINOPS:
            return FORMULA_BINOPS[type(node.op)](_ev(node.left), _ev(node.right))
        if isinstance(node, _ast.UnaryOp) and isinstance(node.op, (_ast.UAdd, _ast.USub)):
            v = _ev(node.operand)
            return v if isinstance(node.op, _ast.UAdd) else -v
        if isinstance(node, _ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            return node.value
        if isinstance(node, _ast.Name):
            if node.id in ns:
                return ns[node.id]
            raise ValueError("unknown variable: " + node.id)
        raise ValueError("unsupported expression in formula")
    return _ev(tree)
