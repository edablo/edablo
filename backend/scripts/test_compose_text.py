#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_compose_text.py — T1317: the Python half of the token
# parity guard. Runs every case in compose_text_fixtures.json against
# backend/compose_text.py -- the same file frontend/scripts/test_compose_text.cjs
# runs against utils/composeText.js. One fixture, two runtimes.
#
# Also asserts SUPPORTED_FNS equals the JS list (read from the module source),
# so a function added on one side only turns this red instead of shipping a
# token that works on screen and vanishes on paper.
import json
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend.compose_text import (  # noqa: E402
    SUPPORTED_FNS, make_lookup, resolve_tokens, token_refs,
)

with open(os.path.join(ROOT, "backend", "scripts", "compose_text_fixtures.json"), encoding="utf-8") as f:
    FX = json.load(f)


def _mk_fmt(spec):
    # T1326: stand-in formatters declared by the fixture (see its _readme).
    if spec.startswith("prefix:"):
        # A JSON 12.0 is 12 in JS and 12.0 here; the real number formatters take
        # the native value and print decimals by the FIELD's format, so the
        # stand-in normalises whole floats the way raw_of does.
        def pf(x, p=spec[7:]):
            return p + (str(int(x)) if isinstance(x, float) and x.is_integer() else str(x))
        return pf
    if spec == "dmy_dot":
        def f(x):
            m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", str(x))
            return "%s.%s.%s" % (m.group(3), m.group(2), m.group(1)) if m else str(x)
        return f
    return lambda x: str(x)


def _fmts():
    return {t: _mk_fmt(spec) for t, spec in (FX.get("formats") or {}).items()}


class ComposeTextParity(unittest.TestCase):
    def test_fixture_cases(self):
        lookup = make_lookup(FX["record"], FX["idToTitle"], _fmts())
        for c in FX["cases"]:
            with self.subTest(c["label"]):
                self.assertEqual(resolve_tokens(c["in"], lookup), c["out"])

    def test_refs(self):
        for r in FX["refs"]:
            with self.subTest(r["in"]):
                self.assertEqual(token_refs(r["in"]), r["out"])

    def test_supported_fns_match_js(self):
        with open(os.path.join(ROOT, "frontend", "src", "utils", "composeText.js"), encoding="utf-8") as f:
            js = f.read()
        m = re.search(r"SUPPORTED_FNS\s*=\s*\[([^\]]*)\]", js)
        self.assertIsNotNone(m, "SUPPORTED_FNS missing from composeText.js")
        js_fns = [s.strip().strip("'\"") for s in m.group(1).split(",") if s.strip()]
        self.assertEqual(SUPPORTED_FNS, js_fns)

    def test_stripped_field_is_empty(self):
        # Role gating is inherited: a field the row does not carry resolves to ''.
        lookup = make_lookup({"Widoczne": "ok"}, {"field_1": "Widoczne", "field_2": "Tajne"})
        self.assertEqual(resolve_tokens("[{{field_2}}][{{Tajne}}][{{field_1}}]", lookup), "[][][ok]")


if __name__ == "__main__":
    unittest.main(verbosity=1)
