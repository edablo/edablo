#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_ai_output_parity.py
# T1753 S2 -- PARITY: ai_output must answer exactly what the five parser copies
# it replaced answered. Pure, DB-free, model-free. Run from repo root:
#   python3 backend/scripts/test_ai_output_parity.py
#
# The five originals are pasted below VERBATIM from the commit before this one
# (94f72f92), bodies unchanged, only renamed. That is the whole idea: this file
# is the last place the old code exists, so "the parser still behaves" is a
# claim something can check rather than something a reviewer has to take on
# trust. Do NOT "clean up" the copies -- a tidied copy proves nothing.
#
#   _orig_assist    router_ai._parse_assist_json          (formula assist x2)
#   _orig_nlfilter  router_ai_nlfilter.nl_filter, inline  (nl-filter)
#   _orig_fill      router_ai_fill._fill_extract_json     (fill-fields)
#   _orig_suggest   router_ai_article._parse_suggest_json (article-suggest)
#   _orig_autom     router_automations.generate, inline   (automations)
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend.ai_output import (                 # noqa: E402
    parse_json, parse_json_object, strip_fence, validate, SchemaError,
)

FAILS = []


def check(name, cond):
    print(('PASS ' if cond else 'FAIL ') + name)
    if not cond:
        FAILS.append(name)


# ════════════════════════════════════════════════════════════════
# The five originals, verbatim.
# ════════════════════════════════════════════════════════════════
def _orig_assist(text):
    if text.startswith("```"):
        text = text.strip("`")
        if text[:4].lower() == "json":
            text = text[4:]
        text = text.strip()
    try:
        parsed = json.loads(text)
    except Exception:
        a, b = text.find("{"), text.rfind("}")
        try:
            parsed = json.loads(text[a:b + 1]) if a != -1 and b != -1 else {}
        except Exception:
            parsed = {}
    return parsed


def _orig_nlfilter(text):
    if text.startswith("```"):
        text = text.strip("`")
        if text[:4].lower() == "json":
            text = text[4:]
        text = text.strip()
    try:
        parsed = json.loads(text)
    except Exception:
        a, b = text.find("{"), text.rfind("}")
        try:
            parsed = json.loads(text[a:b + 1]) if a != -1 and b != -1 else {}
        except Exception:
            parsed = {}
    return parsed


def _orig_fill(text):
    t = (text or "").strip()
    if t.startswith("```"):
        t = t.strip("`")
        nl = t.find("\n")
        if nl != -1 and t[:nl].strip().lower() in ("json", ""):
            t = t[nl + 1:]
        t = t.strip()
    try:
        p = json.loads(t)
    except Exception:
        a, b = t.find("{"), t.rfind("}")
        try:
            p = json.loads(t[a:b + 1]) if a != -1 and b != -1 else {}
        except Exception:
            p = {}
    return p if isinstance(p, dict) else {}


def _orig_suggest(text):
    t = (text or "").strip()
    if t.startswith("```"):
        t = t.strip("`")
        if t.lower().startswith("json"):
            t = t[4:]
        t = t.strip()
    try:
        return json.loads(t)
    except Exception:
        a, b = t.find("{"), t.rfind("}")
        if a != -1 and b > a:
            try:
                return json.loads(t[a:b + 1])
            # This is a VERBATIM copy of the retired original (see the file
            # header): it is evidence, and editing it would destroy the proof.
            # silent-ok: frozen copy of removed code, kept as a parity fixture
            except Exception:
                return {}
        return {}


def _orig_autom(text):
    if text.startswith("```"):
        text = text.strip("`")
        if text[:4].lower() == "json":
            text = text[4:]
        text = text.strip()
    try:
        raw = json.loads(text)
    except Exception:
        a, b = text.find("{"), text.rfind("}")
        try:
            raw = json.loads(text[a:b + 1]) if a != -1 and b != -1 else None
        except Exception:
            raw = None
    return raw


# ════════════════════════════════════════════════════════════════
# Fixtures: every shape a model has actually produced for these endpoints,
# plus the malformed ones each copy had its own answer for.
# ════════════════════════════════════════════════════════════════
FIXTURES = [
    ('plain object',        '{"a": 1}'),
    ('minified',            '{"formula":"field(\'A\')+1","explanation":"adds one"}'),
    ('fenced json',         '```json\n{"a": 1}\n```'),
    ('fenced bare',         '```\n{"a": 1}\n```'),
    ('fenced no newline',   '```json{"a": 1}```'),
    ('prose before',        'Sure! {"a": 1}'),
    ('prose both sides',    'Here you go: {"a": 1} hope it helps'),
    ('nested braces',       '{"a": {"b": [1, 2]}, "c": "x}y"}'),
    ('nl-filter shape',
     '{"logicalOperator":"and","mode":"replace","conditions":'
     '[{"field":"field_12","operator":"equal","value":"Done"}]}'),
    ('automation shape',    '{"name":"X","trigger":{"type":"row_created"},"nodes":[]}'),
    ('empty string',        ''),
    ('whitespace only',     '   \n  '),
    ('garbage',             'nope, cannot do that'),
    ('top-level array',     '[1,2]'),
    ('array fenced',        '```json\n[1,2]\n```'),
    ('unclosed brace',      '{"a": 1'),
    ('reversed braces',     '} not json {'),
    ('null literal',        'null'),
    ('number literal',      '42'),
    ('two objects',         '{"a":1} and {"b":2}'),
    ('polish text + json',  'Oto filtr: {"conditions": [], "note": "zażółć"}'),
]

# Each row: the original, the ai_output call that must equal it, and how the
# original's "nothing usable" sentinel is spelled -- {} for four of them, None
# for the automations one.
CASES = [
    ('router_ai._parse_assist_json',   _orig_assist,   lambda t: parse_json(t, default={})),
    ('nl_filter inline',               _orig_nlfilter, lambda t: parse_json(t, default={})),
    ('_fill_extract_json',             _orig_fill,     parse_json_object),
    ('_parse_suggest_json',            _orig_suggest,  lambda t: _as_orig_suggest(t)),
    ('automations inline',             _orig_autom,    lambda t: parse_json(t, default=None)),
]


def _as_orig_suggest(t):
    """article-suggest's original returned whatever json.loads gave -- including
    a top-level list -- and {} only when nothing parsed. parse_json with
    default={} is that exact contract."""
    return parse_json(t, default={})


for label, original, replacement in CASES:
    for fixture_name, text in FIXTURES:
        try:
            want = original(text)
        except Exception as e:                  # an original that raises is also a result
            want = ('RAISED', type(e).__name__)
        try:
            got = replacement(text)
        except Exception as e:
            got = ('RAISED', type(e).__name__)
        check('%s == ai_output [%s]' % (label, fixture_name), want == got)

# The one difference between old and new, stated rather than hidden: the
# originals tested startswith("```") on the RAW text, so a fence behind leading
# whitespace was not stripped -- they then recovered via the brace slice and
# reached the same object. ai_output strips first. Same answer, fewer steps.
check('leading-space fence: same object either way',
      _orig_assist('  ```json\n{"a": 1}\n```') == parse_json('  ```json\n{"a": 1}\n```', default={}))

# ---- strip_fence ------------------------------------------------------------
check('strip_fence: no fence is untouched', strip_fence('{"a":1}') == '{"a":1}')
check('strip_fence: json fence', strip_fence('```json\n{"a":1}\n```') == '{"a":1}')
check('strip_fence: None -> empty', strip_fence(None) == '')

# ---- validate ---------------------------------------------------------------
SCHEMA = {
    "type": "object",
    "required": ["conditions"],
    "additionalProperties": False,
    "properties": {
        "logicalOperator": {"type": "string", "enum": ["and", "or"]},
        "conditions": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["field", "operator"],
                "properties": {"field": {"type": "string"},
                               "operator": {"type": "string"},
                               "value": {}},
            },
        },
    },
}
check('validate: good payload', validate(
    {"logicalOperator": "and", "conditions": [{"field": "field_1", "operator": "equal"}]},
    SCHEMA) == [])
check('validate: missing required',
      any('conditions' in e for e in validate({"logicalOperator": "and"}, SCHEMA)))
check('validate: bad enum',
      any('logicalOperator' in e for e in validate(
          {"logicalOperator": "maybe", "conditions": []}, SCHEMA)))
check('validate: unknown key refused',
      any('surprise' in e for e in validate({"conditions": [], "surprise": 1}, SCHEMA)))
check('validate: wrong type inside array',
      validate({"conditions": [{"field": 5, "operator": "equal"}]}, SCHEMA) != [])
check('validate: nested required',
      any('operator' in e for e in validate({"conditions": [{"field": "f"}]}, SCHEMA)))
check('validate: bool is not a number',
      validate(True, {"type": "number"}) != [])
check('validate: int satisfies number',
      validate(3, {"type": "number"}) == [])
check('validate: string bounds',
      validate("ab", {"type": "string", "minLength": 3}) != [])

raised = False
try:
    validate({"logicalOperator": "maybe", "conditions": []}, SCHEMA, raise_on_error=True)
except SchemaError as e:
    raised = bool(e.errors)
check('validate: raise_on_error carries the errors', raised)

print()
if FAILS:
    print('FAILED %d:' % len(FAILS))
    for f in FAILS:
        print('  - ' + f)
    sys.exit(1)
print('all parity checks passed')
