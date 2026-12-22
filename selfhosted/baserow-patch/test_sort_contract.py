# SPDX-License-Identifier: AGPL-3.0-or-later
"""Build-time check of patch p4: the formulas the EDABLO panel generates for a sorted
join (sort_contract.json) give the order they ask for. Runs Baserow's own parser,
typing and expression generator; needs no database."""

import json
import os
import sys

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "baserow.config.settings.base")
os.environ.setdefault("SECRET_KEY", "build-check")
os.environ.setdefault("BASEROW_JWT_SIGNING_KEY", "build-check")
os.environ.setdefault("DATABASE_PASSWORD", "build-check")
os.environ.setdefault("REDIS_PASSWORD", "build-check")

import django  # noqa: E402

django.setup()

from django.db.models import F  # noqa: E402

from baserow.contrib.database.formula.ast import function_defs as fd  # noqa: E402
from baserow.contrib.database.formula.ast.tree import (  # noqa: E402
    BaserowFieldReference,
    BaserowFunctionCall,
)
from baserow.contrib.database.formula.expression_generator import (  # noqa: E402
    generator as gen,
)
from baserow.contrib.database.formula.parser.ast_mapper import (  # noqa: E402
    raw_formula_to_untyped_expression,
)
from baserow.contrib.database.formula.types import formula_types as ft  # noqa: E402
from baserow.contrib.database.formula.types.visitors import (  # noqa: E402
    FormulaTypingVisitor,
)

TYPES = {
    "text": lambda: ft.BaserowFormulaTextType(nullable=True),
    "number": lambda: ft.BaserowFormulaNumberType(2, nullable=True),
    "boolean": lambda: ft.BaserowFormulaBooleanType(nullable=True),
    "single_select": lambda: ft.BaserowFormulaSingleSelectType(nullable=True),
    "date": lambda: ft.BaserowFormulaDateType("EU", False, "24", nullable=True),
}


class Typing(FormulaTypingVisitor):
    """Types the lookups from the contract instead of real fields."""

    def __init__(self, types):
        self.types = types

    def visit_field_reference(self, ref):
        return BaserowFieldReference(
            ref.referenced_field_name, ref.target_field, TYPES[self.types[ref.target_field]]()
        )


class Generator(gen.BaserowExpressionToDjangoExpressionGenerator):
    def __init__(self):
        self.model = self.model_instance = self.context = None

    def visit_field_reference(self, ref):
        return gen.WrappedExpressionWithMetadata(F("link__" + ref.target_field))


def columns(expression):
    if isinstance(expression, F):
        return [expression.name]
    return [c for s in fd._edablo_sources(expression) for c in columns(s)]


def find(expression, name):
    """The first call of a function in an untyped formula."""
    if isinstance(expression, BaserowFunctionCall):
        if expression.function_def.type == name:
            return expression
        for arg in expression.args:
            hit = find(arg, name)
            if hit:
                return hit
    return None


def main(path):
    fd.collate_expression = lambda e: e  # asks the database for its collations
    contract = json.load(open(path, encoding="utf-8"))
    failed = 0
    for case in contract["cases"]:
        call = find(raw_formula_to_untyped_expression(case["formula"]), "filter")
        condition = call.args[1].accept(Typing(case["fields"]))
        compiled = condition.accept(Generator()).expression
        got = []
        for o in fd._edablo_marker_orders([compiled]):
            assert o.nulls_last, "empty keys must go last"
            names = set(columns(o.expression))
            assert len(names) == 1, names
            got.append(
                [
                    names.pop().split("__", 1)[1],
                    "desc" if o.descending else "asc",
                    type(o.expression).__name__ == "NullIf",
                ]
            )
        ok = got == case["order"]
        failed += not ok
        print("OK  " if ok else "FAIL", got, "" if ok else f"expected {case['order']}")
    probe = raw_formula_to_untyped_expression(contract["probe"]).accept(Typing({}))
    ok = probe.expression_type.is_valid
    failed += not ok
    print("OK  " if ok else "FAIL", "probe", contract["probe"])
    return failed


if __name__ == "__main__":
    sys.exit(1 if main(sys.argv[1]) else 0)
