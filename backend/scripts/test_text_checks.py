#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2672 -- text checks: the answers for ordinary text, the time for long text, and the
length limit of public forms.
    python3 backend/scripts/test_text_checks.py
"""
import os
import random
import re
import sys
import time
from html import unescape

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend.scripts.skip_policy import skip_import   # noqa: E402

try:
    from fastapi import HTTPException
    from backend import automation_formula_check as AF, automation_row_refs as AR, mail_smtp as MS
    from backend import public_form_guard as G, router_export as EX, router_import_presets as IP
    from backend import router_public_form as PF
except ImportError as e:
    skip_import("test_text_checks", e)

FAILS = []


def ok(name, cond, detail=""):
    print(("  ok   " if cond else "  FAIL ") + name + ("" if cond else "  " + repr(detail)[:300]))
    if not cond:
        FAILS.append(name)


def suffix(path, alone=False):
    return ".value"


print("1. ordinary text")
for text, want in (("+48 000 100 200", "+48 000 100 200"), ("-5", "-5"), ("+48 (12) 345-67/8", "+48 (12) 345-67/8"),
                   ("-1,234.50", "-1,234.50"), ("+", "'+"), ("- ()", "'- ()"), ("+48 600 x", "'+48 600 x"),
                   ("-1+1", "'-1+1"), ("=1+1", "'=1+1"), ("@a", "'@a"), ("\ta", "'\ta"), ("plain", "plain"), ("", ""), (5, 5)):
    ok("csv %r" % (text,), EX._csv_safe(text) == want, EX._csv_safe(text))
for key, want in ((7, "field_7"), ("7", "field_7"), ("field_7", "field_7"), ("field_7x", ""), ("", ""), (None, "")):
    ok("key %r" % (key,), IP._key_col(key) == want, IP._key_col(key))
for f, want in (("concat('a', get('x'))", []), ("equalget('x')", ["equalget"]), ("nope (1)", ["nope"]),
                ("concat('nope(1)', 'b')", []), ("1nope(2)", ["nope"]), ("(1)", []), ("CONCAT('a')", [])):
    ok("formula %r" % f, AF.unknown_functions(f) == want, AF.unknown_functions(f))
for f, want in (("equal(get('a.field_9'), 'Done')", "equal(get('a.field_9.value'), 'Done')"),
                ("get('a.field_9') = 'Done'", "get('a.field_9.value') = 'Done'"),
                ("'Done' = get('a.field_9')", "'Done' = get('a.field_9.value')"),
                ("1 >= get('a.field_9')", None), ("to_json(get('a.field_9'))", None),
                ("contains(get('a.field_9'), '\"Done\"')", None)):
    ok("option text %r" % f, AR.option_text(f, suffix) == (want or f), AR.option_text(f, suffix))
ok("mail text", MS._as_text("<style>p{}</style><p>Hi &amp; bye</p><br>1 < 2<SCRIPT>x</script> end") ==
   "Hi & bye\n\n1 < 2 end", MS._as_text("<style>p{}</style><p>Hi &amp; bye</p><br>1 < 2<SCRIPT>x</script> end"))

print("2. the same answers as the plain patterns, on short random text")
NUM = re.compile(r"^[+-]?[\d\s().,/-]*\d[\d\s().,/-]*$")
KEY = re.compile(r"(\d+)$")
CALL = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)\s*\(")
JSON = re.compile(r"""["'](?:id|value|color|order)["']|\bcontains\(.*,\s*'[^']*"[^']*'\)""")
BEFORE = re.compile(r"[^<>]=\s*$")


def plain_mail(html):
    s = re.sub(r"(?is)<(style|script)\b.*?</\1>", "", html)
    s = re.sub(r"(?i)<br\s*/?>|</(p|div|tr|li|h\d)>", "\n", s)
    s = unescape(re.sub(r"<[^>]+>", "", s))
    return re.sub(r"\n\s*\n+", "\n\n", s).strip()


def plain_calls(f):
    names = [m.group(1).lower() for m in CALL.finditer(AF._strip_strings(f))]
    return list(dict.fromkeys(n for n in names if n not in AF.KNOWN))


rnd = random.Random(2672)


def text_of(parts, most=9):
    return "".join(rnd.choice(parts) for _ in range(rnd.randint(0, most)))


SETS = (
    ("csv", ["+", "-", "1", "23", " ", "(", ")", ".", ",", "/", "a", "\n", "\u0663", "=", "\u00a0"], EX._csv_safe,
     lambda t: t if t[:1] not in EX._FORMULA_LEAD or (t[:1] in ("+", "-") and NUM.match(t)) else "'" + t),
    ("key", ["field_", "1", "23", "x", "\n", "\u0663", " ", "-"], IP._key_col,
     lambda t: "field_" + KEY.search(t).group(1) if KEY.search(t) else ""),
    ("formula", ["get", "concat", "a", "_", "1", " ", "(", ")", "'", "\u00e9", ","], AF.unknown_functions,
     lambda t: plain_calls(t) if "(" in t else []),
    ("json", ["contains(", ",", " ", "'", '"', ")", "\n", "id", "a"], lambda t: AR._uses_json(t),
     lambda t: bool(JSON.search(t))),
    ("field ids", ["previous_node.", "5", ".", "field_", "9", "12", "'", '"', "a"], lambda t: AR._field_ids(t),
     lambda t: {int(i) for i in re.findall(r"previous_node\.[^'\"]*?field_(\d+)['\"]", t)}),
    ("equals", ["=", "<", ">", " ", "\n", "a"], lambda t: AR._after_equals(t, len(t)), lambda t: bool(BEFORE.search(t))),
    ("mail", ["<style>", "</style>", "<script a>", "</SCRIPT>", "<br/>", "</p>", "<", ">", "a", "\n", " ", "&lt;"],
     MS._as_text, plain_mail),
)
for name, parts, new, plain in SETS:
    diff = next((t for t in (text_of(parts) for _ in range(20000)) if new(t) != plain(t)), None)
    ok(name, diff is None, (diff, diff is not None and (new(diff), plain(diff))))

print("3. long text takes a moment")
N = 20_000
LIMIT = 0.5          # seconds of this process; each takes a few milliseconds
LONG = (
    ("csv digits", EX._csv_safe, "+" + "1" * N + "a"), ("csv spaces", EX._csv_safe, "-" + " " * N + "a"),
    ("csv signs", EX._csv_safe, "+" * N), ("key", IP._key_col, "1" * N + "a"), ("key digits", IP._key_col, "1" * N),
    ("name", AF.unknown_functions, "(" + "a" * N), ("name and spaces", AF.unknown_functions, "(a" + " " * N),
    ("names", AF.unknown_functions, "(" + "a " * (N // 2)),
    ("reference: name", lambda t: AR.option_text(t, suffix), "get(" + "a" * N),
    ("reference: spaces", lambda t: AR.option_text(t, suffix), "get('x')" + "a" + " " * N),
    ("reference: open", lambda t: AR.option_text(t, suffix), "get(" + " " * N),
    ("reference: many", lambda t: AR.option_text(t, suffix), "get('a')" * (N // 8)),
    ("reference: equals", lambda t: AR.option_text(t, suffix), "=" + " " * N + "get('a')"),
    ("reference: contains", lambda t: AR.option_text(t, suffix), "get(" + "contains(,'\"" * (N // 12)),
    ("reference: arguments", lambda t: AR.option_text(t, suffix),
     "get(" + "contains(" * (N // 27) + ",'\"" * (N // 5)),
    ("reference: lines", lambda t: AR.option_text(t, suffix), "get(" + "contains(\n" * (N // 10) + ",'\"')"),
    ("reference: quotes", lambda t: AR.option_text(t, suffix), "get(contains(,'" + '"' * N + "'"),
    ("reference: steps", lambda t: AR.with_option_text(t, list, lambda *a: ({}, {})), "previous_node." * (N // 4)),
    ("reference: fields", lambda t: AR.with_option_text(t, list, lambda *a: ({}, {})),
     "get('" + "previous_node.field_1" * (N // 6) + "')"),
    ("mail: brackets", MS._as_text, "<" * N), ("mail: style", MS._as_text, "<style>" * (N // 7)),
    ("mail: both", MS._as_text, "<style><script>" * (N // 15)), ("mail: lines", MS._as_text, "\n " * (N // 2) + "a"),
    ("mail: break", MS._as_text, "<br" + " " * N),
)
for name, fn, text in LONG:
    start = time.process_time()
    fn(text)
    took = time.process_time() - start
    ok("%s" % name, took < LIMIT, "%.2f s" % took)

print("4. automations: the length of the formulas of a step")


def saved_step(service):
    try:
        return AR.repair_service(service, {}, list)
    except HTTPException as exc:
        return exc.status_code


half = "a" * (AR.MAX_FORMULA_TEXT // 2 - 10)
step = {"url": {"formula": half, "mode": "simple"}, "rows": [{"value": half}]}
ok("up to the limit it is saved", saved_step(step) == step)
ok("over the limit it is refused", saved_step({**step, "more": "a" * 40}) == 422)
plain = {"body": {"formula": half * 3, "mode": "raw"}, "schema": {"a": half * 3}}
ok("plain text and what Baserow sends back do not count", saved_step(plain) == plain)

print("5. public forms: the length of an answer")


def answer(values):
    try:
        G.refuse_long_text(values)
        return None
    except HTTPException as exc:
        return exc.status_code, exc.detail


ok("an ordinary letter passes", answer({"Text": "a" * G.MAX_TEXT, "N": 5, "B": True, "E": None, "L": ["a", "b"]}) is None)
got = answer({"Name": "x", "Text": "a" * (G.MAX_TEXT + 1)})
ok("a longer one is refused and named", got == (422, {"Text": {"code": "text_too_long", "params": {
    "max": G.MAX_TEXT, "length": G.MAX_TEXT + 1}}}), got)
ok("also inside a list", (answer({"L": [{"value": "a" * (G.MAX_TEXT + 1)}]}) or [0])[0] == 422)
PF._rate_limit = PF._guard_public = lambda *a: None
PF._guard.spend = lambda *a: None
PF._login_gate = lambda *a: None
PF._load_link = lambda token: {"id": 1, "tenant_id": "t", "table_id": 1, "form_id": None, "editable_fields": ["Text"]}
saved = []
PF._save_submission = lambda link, proj, values, viewer: saved.append(values) or {"ok": True}


class Today:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


PF._uses.one_today = lambda link: Today()


def send(text):
    try:
        return PF.submit_public_form("x", None, {"values": {"Text": text}})
    except HTTPException as exc:
        return exc.status_code


ok("the form saves an ordinary answer", send("Hello") == {"ok": True} and saved == [{"Text": "Hello"}], saved)
ok("the form refuses a long one before saving", send("a" * (G.MAX_TEXT + 1)) == 422 and len(saved) == 1, len(saved))

# -- T2695: patterns over long saved text ---------------------------------------
from backend import builder_stored_errors as BE, compose_text as CT, copy_secrets as CS   # noqa: E402


def quick(name, fn, limit=1.0):
    started = time.perf_counter()
    fn()
    spent = time.perf_counter() - started
    ok("quick: " + name, spent < limit, "%.2f s" % spent)


LONG = " " * 200_000
look = CT.make_lookup({"A": "x"}, {})
quick("a condition", lambda: CT.resolve_tokens("{{if a" + LONG + "b}}y{{end}}", look))
quick("an open tag", lambda: CT.resolve_tokens("{{end}}\n{{if " + LONG + "x", look))
quick("many unknown names", lambda: AF.unknown_functions("".join("zz%d(" % i for i in range(100_000))))
quick("one long name", lambda: AF.describe_problems({"v": {"formula": "a" * 1_000_000 + "("}}))
quick("dashes around a token start", lambda: CS.clean_text("eyJaaaaa-" * 100_000), 3.0)
quick("open CDATA blocks", lambda: CS.clean_text("<key><![CDATA[" * 20_000), 3.0)
quick("a long stored message", lambda: BE._is_kind_error("p: field " + " needs a a field, " * 50_000))
ok("a stored field-kind message is still read", BE._is_kind_error("a.b: value needs a number field, 'X' is text"))
ok("else and end with spaces", CT.resolve_tokens("{{if Nope }}a{{ else  }}b{{ end }}", look) == "b")
ok("an unknown name is still named once", AF.unknown_functions("nope(nope(1), upper(2))") == ["nope"])
ok("glued names are still recognised", AF._split_glued("equalget") == ("equal", "get"))
nested = {"x": {"mode": "raw", "y": {"formula": "a" * (AR.MAX_FORMULA_TEXT + 1)}}}
ok("text inside a raw value counts", AR._formula_length(nested) > AR.MAX_FORMULA_TEXT)
ok("a raw text itself does not", AR._formula_length({"body": {"mode": "raw", "formula": "a" * 999}}) == 0)
JWT = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.sig-part_1"
for before in ("", "a ", "id-", "x.", "key=", "eyJab-"):
    cleaned = CS.clean_text(before + JWT + " end")
    ok("a signed token goes after %r" % before, "eyJhbGci" not in cleaned and cleaned.endswith(" end"), cleaned)
ok("a secret in CDATA goes", "hunter2" not in CS.clean_text("<password><![CDATA[hunter2]]></password>"))
ok("and in plain XML after it", "hunter3" not in CS.clean_text("<a><![CDATA[x]]></a><password>hunter3</password>"))

print("FAILED: %d" % len(FAILS) if FAILS else "all ok")
sys.exit(1 if FAILS else 0)
