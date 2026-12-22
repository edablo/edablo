# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/ai_output.py -- T1753 S2: ONE parser/validator for model output.
#
# Until this module there were FIVE copies of "strip the ``` fence, json.loads,
# fall back to the outermost {...}": router_ai._parse_assist_json,
# router_ai_nlfilter.nl_filter (inline), router_ai_fill._fill_extract_json,
# router_ai_article._parse_suggest_json and router_automations (inline). They
# were not identical, and the differences were accidents of who copied whom:
#
#   fence strip   A/B/E: text[:4].lower() == "json"      -> drop 4 chars
#                 C:     first line is "json" or ""      -> drop that line
#                 D:     text.lower().startswith("json") -> drop 4 chars
#   brace slice   A/B/C/E: a != -1 and b != -1
#                 D:       a != -1 and b > a
#
# Both differences are cosmetic on real model output and are proved so by
# backend/scripts/test_ai_output_parity.py, which runs the five ORIGINAL bodies
# (kept verbatim in the test) and this module against the same fixtures and
# asserts equal results. The parity test is the contract: change this file and
# it tells you which of the nine AI endpoints you just moved.
#
# Deliberately NOT here: every per-endpoint fallback that runs AFTER parsing --
# formula-assist treating a bare formula as the answer, article-suggest
# degrading to heuristic ranking. Those are product decisions of one endpoint,
# not parsing, and folding them in here is how a shared helper starts growing a
# caller-shaped `if`.

import json

__all__ = ["strip_fence", "parse_json", "parse_json_object", "validate", "SchemaError"]


class SchemaError(ValueError):
    """Raised by validate(..., raise_on_error=True); carries every path that failed."""

    def __init__(self, errors):
        self.errors = list(errors)
        super().__init__("; ".join(self.errors) or "schema validation failed")


def strip_fence(text):
    """Model text -> the JSON payload inside a markdown code fence, if any.

    Tolerates a leading newline/space before the fence (the old copies tested
    `startswith` on the RAW string, so a leading space made them skip the strip
    and lean on the brace slice below -- same end result, one step later)."""
    t = (text or "").strip()
    if not t.startswith("```"):
        return t
    t = t.strip("`")
    if t[:4].lower() == "json":
        t = t[4:]
    return t.strip()


def parse_json(text, default=None):
    """Model text -> parsed JSON, or `default` when nothing parses.

    Two attempts, in the order the five copies used: the whole (de-fenced) text,
    then the outermost {...} slice, which rescues a reply wrapped in prose.
    Note it is BRACE-only: a bare top-level [...] array does not survive the
    second attempt. That is the behaviour all five copies had and no caller
    asks for an array at top level; widening it is a change, not a cleanup."""
    t = strip_fence(text)
    try:
        return json.loads(t)
    # A reply that is not bare JSON is the NORMAL case here; the brace slice
    # below is the second half of one parser, not a swallowed error.
    # silent-ok: first of two parse attempts, the second one reports the outcome
    except Exception:
        pass
    a, b = t.find("{"), t.rfind("}")
    if a != -1 and b > a:
        try:
            return json.loads(t[a:b + 1])
        # `default` IS the reported outcome and every caller acts on it: 502 in
        # automations, {} elsewhere, the heuristic ranking in article-suggest.
        # silent-ok: unparseable model output is a result, not an error
        except Exception:
            pass
    return default


def parse_json_object(text):
    """parse_json() narrowed to a dict -- {} for anything else (list, scalar,
    unparseable). The shape four of the five call sites actually wanted."""
    p = parse_json(text)
    return p if isinstance(p, dict) else {}


# ---- schema validation ------------------------------------------------------
# A deliberately SMALL JSON-Schema subset: type, properties, required, items,
# enum, additionalProperties, minimum/maximum, minLength/maxLength. It exists so
# call_structured() can refuse a malformed answer on OUR side too -- the API's
# structured-output mode already constrains the model, and this is the check
# that the constraint actually held (and the only check at all for the models /
# code paths that do not use it).
#
# It is NOT a general JSON-Schema implementation and must not grow into one: no
# $ref, no allOf/anyOf/oneOf, no format, no patternProperties. If a caller needs
# those, the answer is the `jsonschema` package as a declared dependency, not
# another 200 lines here.

_TYPES = {
    "object": dict, "array": list, "string": str, "boolean": bool,
    "number": (int, float), "integer": int, "null": type(None),
}


def _type_ok(value, want):
    if want == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if want == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if want == "boolean":
        return isinstance(value, bool)
    py = _TYPES.get(want)
    return isinstance(value, py) if py else True


def _walk(value, schema, path, errors):
    if not isinstance(schema, dict):
        return
    want = schema.get("type")
    if want:
        wants = want if isinstance(want, list) else [want]
        if not any(_type_ok(value, w) for w in wants):
            errors.append("%s: expected %s, got %s" % (path, "/".join(wants), type(value).__name__))
            return
    if "enum" in schema and value not in schema["enum"]:
        errors.append("%s: %r is not one of %r" % (path, value, schema["enum"]))
        return
    if isinstance(value, dict):
        props = schema.get("properties") or {}
        for key in (schema.get("required") or []):
            if key not in value:
                errors.append("%s.%s: required" % (path, key))
        if schema.get("additionalProperties") is False:
            for key in value:
                if key not in props:
                    errors.append("%s.%s: not allowed" % (path, key))
        for key, sub in props.items():
            if key in value:
                _walk(value[key], sub, "%s.%s" % (path, key), errors)
    elif isinstance(value, list):
        item = schema.get("items")
        if isinstance(item, dict):
            for i, el in enumerate(value):
                _walk(el, item, "%s[%d]" % (path, i), errors)
    elif isinstance(value, str):
        if "minLength" in schema and len(value) < schema["minLength"]:
            errors.append("%s: shorter than %d" % (path, schema["minLength"]))
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            errors.append("%s: longer than %d" % (path, schema["maxLength"]))
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            errors.append("%s: below minimum %r" % (path, schema["minimum"]))
        if "maximum" in schema and value > schema["maximum"]:
            errors.append("%s: above maximum %r" % (path, schema["maximum"]))


def validate(value, schema, raise_on_error=False):
    """Return a list of human-readable violations ([] == valid).

    `raise_on_error=True` turns a non-empty list into SchemaError instead, for
    the caller that wants the failure to travel as an exception."""
    errors = []
    _walk(value, schema or {}, "$", errors)
    if errors and raise_on_error:
        raise SchemaError(errors)
    return errors
