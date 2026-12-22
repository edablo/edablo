# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_calc.py -- T1310: the What-if calculator's evaluator.
#
# The widget holds named inputs (a price, a quantity, a margin) and formulas
# written in the panel's own formula language (formula_eval, the same
# evaluator the Raw Data preview uses), with field('Name') reading an INPUT
# instead of a column. Nothing is persisted and no table is involved: the
# body carries the inputs and the formulas, the answer carries one value or
# one error per formula. Any signed-in user may evaluate -- the formulas are
# the designer's, the numbers are the viewer's own.

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, StringConstraints

from .deps import get_current_user
from .formula_eval import MAX_VALUE_LEN, eval_formula

router = APIRouter()

MAX_FORMULAS = 40
MAX_INPUTS = 60
MAX_INPUT_KEY = 200
MAX_INPUTS_BODY = 500   # evaluate() reads the first MAX_INPUTS; this only bounds what is parsed

# T1340 (audit 2026-09-02, K-2): the chain's accumulated row, across formulas.
# formula_eval caps every single VALUE (MAX_VALUE_LEN); this caps the SUM, which
# is what a concatenation chain grows -- each result rejoins the row as an input
# to the next formula. 40 formulas x 10 000 chars (value + its label copy) plus
# the inputs still lands under a megabyte, so nothing a designer builds reaches
# it; a growth bug does, on its second link instead of its fourth.
MAX_ROW_CHARS = 1_000_000

# An input value is a number or a short select value. Bounding the STRING arm to
# the same ceiling as a result means no input can seed the chain with more than
# one legitimate cell value -- and the key is bounded too, because a dict key is
# just as much attacker-chosen text as its value.
_CalcKey = Annotated[str, StringConstraints(max_length=MAX_INPUT_KEY)]
_CalcValue = float | int | Annotated[str, StringConstraints(max_length=MAX_VALUE_LEN)] | bool | None


class CalcFormula(BaseModel):
    key: str = Field(..., min_length=1, max_length=64)
    formula: str = Field("", max_length=2000)
    label: str = Field("", max_length=120)   # what a later formula names it by: field('Net')


class CalcBody(BaseModel):
    inputs: dict[_CalcKey, _CalcValue] = Field(default_factory=dict, max_length=MAX_INPUTS_BODY)   # T2426 p6: bounded when parsed, not only in evaluate()
    formulas: list[CalcFormula] = Field(default_factory=list, max_length=MAX_FORMULAS)


def _entry_chars(key, value):
    return len(str(key)) + len(str(value))


def evaluate(inputs, formulas):
    """{key: {value, error}} -- pure, so the test can call it without a server.
    Formulas evaluate in order and each result joins the row under its key,
    so a later formula may read an earlier one with field('Key')."""
    row = {str(k): v for k, v in list(inputs.items())[:MAX_INPUTS]}
    budget = MAX_ROW_CHARS - sum(_entry_chars(k, v) for k, v in row.items())
    out = {}
    for f in formulas:
        value, error, unsupported = eval_formula(f.formula, row)
        if unsupported and not error:
            error = "Not supported in the calculator"
        if error is None:
            val = _num_or_text(value)
            cost = _entry_chars(f.key, val) + (_entry_chars(f.label, val) if f.label else 0)
            if cost > budget:
                # T1340: named, because the widget prints this next to that one
                # output row -- "which formula" is the only actionable half.
                out[f.key] = {"value": None,
                              "error": "'%s' makes this calculation too large to continue"
                                       % (f.label or f.key)}
                continue
            budget -= cost
            row[f.key] = val
            if f.label:
                row[f.label] = val   # the designer writes field('Net'), the widget keys it 'net'
        out[f.key] = {"value": value, "error": error}
    return out


def _num_or_text(display):
    """A result that reads as a number feeds the next formula as one."""
    if display is None:
        return None
    s = str(display).replace(" ", "").replace(" ", "").replace(",", ".")
    try:
        return float(s) if "." in s else int(s)
    except ValueError:
        return display


@router.post("/calc/eval")
def calc_eval(body: CalcBody, current=Depends(get_current_user)):
    return {"results": evaluate(body.inputs, body.formulas)}
