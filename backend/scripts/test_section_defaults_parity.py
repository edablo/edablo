#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""
T1485: the section/PDF defaults that exist on BOTH sides stay equal, and the ones
that are deliberately different say so here rather than in nobody's memory.

Why a test and not a reading. The class this belongs to had already cost five
weeks once: a number was copied into the backend, the front moved, and a comment
promising equality is what stopped anyone from checking. `default_section_pdf()`
carries the same kind of promise in prose -- "this default mirrors it key for
key" -- with nothing enforcing it, and the frontend canon has gained keys twice
(title/filename in T763, visibleTo/ownerOnly in T824).

The second job matters as much as the first. Two of the three "broken mirrors"
reported by the 2026-09-06 audit turned out to be DELIBERATE differences, and a
ticket that only fixes things leaves the next reader to rediscover that the hard
way. Each one is pinned below with the reason it is not a bug, so the next audit
reads an answer instead of refiling the question.

Text-parsed on both sides: no app config, no DB, no imports (the same constraint
check_palette_sync.py works under). Stdlib only.
"""
import ast
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gate_root   # noqa: E402  (T1561)

ROOT = Path(gate_root.root_from_argv(Path(__file__).resolve().parents[2]))
FE = ROOT / 'frontend' / 'src'
BE = ROOT / 'backend'

_pass = _fail = 0


def ok(label, cond, extra=""):
    global _pass, _fail
    if cond:
        _pass += 1
        print("PASS  " + label)
    else:
        _fail += 1
        print("FAIL  " + label + ("  => " + str(extra)[:300] if extra else ""))


def js_value(raw):
    """One JS literal -> its Python twin. Anything exotic comes back as the raw
    text, which will simply fail the comparison instead of passing by accident."""
    v = raw.strip().rstrip(',').strip()
    return {'true': True, 'false': False, 'null': None, "''": '', '""': '',
            '[]': [], '{}': {}}.get(v, v[1:-1] if len(v) > 1 and v[0] in "'\"" and v[-1] == v[0] else v)


def js_object(path, opener):
    """The `key: value` pairs of one JS object literal, comments stripped."""
    text = (FE / path).read_text(encoding='utf-8')
    if opener not in text:
        sys.exit(f"FAIL: {opener!r} not found in {path} -- the anchor moved, fix the gate")
    body = text.split(opener, 1)[1].split('\n};', 1)[0]
    out = {}
    for line in body.split('\n'):
        line = re.sub(r'\s*//.*$', '', line)
        m = re.match(r"\s*(\w+):\s*(.+?),?\s*$", line)
        if m:
            out[m.group(1)] = js_value(m.group(2))
    return out


def py_dict_from_return(path, func):
    """The dict a zero-argument default_* function returns, read without running it.

    Key by key rather than literal_eval on the whole dict: default_section_header
    embeds a CALL (`default_section_pdf()`), so whole-dict evaluation fails on a
    file that is perfectly readable. A non-literal value is skipped, not fatal --
    the keys this test compares are all plain literals, and a gate that dies on a
    neighbouring key would be reporting its own parser, not a drift."""
    tree = ast.parse((BE / path).read_text(encoding='utf-8'))
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == func:
            for sub in ast.walk(node):
                if isinstance(sub, ast.Return) and isinstance(sub.value, ast.Dict):
                    out = {}
                    for k, v in zip(sub.value.keys, sub.value.values):
                        if not isinstance(k, ast.Constant):
                            continue
                        try:
                            out[k.value] = ast.literal_eval(v)
                        except ValueError:
                            continue          # a call/name: not this test's business
                    if out:
                        return out
    sys.exit(f"FAIL: could not read a dict out of {func}() in {path}")


def js_inline_object(path, anchor):
    """A `header: { ... }` object written inline on one line."""
    text = (FE / path).read_text(encoding='utf-8')
    i = text.find(anchor)
    if i < 0:
        sys.exit(f"FAIL: anchor {anchor!r} not found in {path} -- fix the gate, not the assertion")
    seg = text[i + len(anchor):]
    depth, end = 1, 0
    for j, ch in enumerate(seg):
        depth += (ch == '{') - (ch == '}')
        if depth == 0:
            end = j
            break
    out = {}
    for m in re.finditer(r"(\w+):\s*('[^']*'|\"[^\"]*\"|true|false|null|\[\])", seg[:end]):
        out[m.group(1)] = js_value(m.group(2))
    return out


def main():
    # ── 1. the PDF canon, key for key (the promise in default_section_pdf's docstring)
    fe_pdf = js_object('utils/pdfConfig.js', 'export const PDF_DEFAULTS = {')
    be_pdf = py_dict_from_return('pageconfig_schema.py', 'default_section_pdf')
    ok('PDF defaults exist on both sides', bool(fe_pdf) and bool(be_pdf), (fe_pdf, be_pdf))
    ok('PDF defaults mirror KEY FOR KEY, as the backend docstring promises',
       sorted(fe_pdf) == sorted(be_pdf),
       f"only front: {sorted(set(fe_pdf) - set(be_pdf))}  only back: {sorted(set(be_pdf) - set(fe_pdf))}")

    # `header` is the ONE deliberate difference, and it is not a drift: the front
    # writes null meaning "let the server decide per scope" (pdfConfig.js says so
    # two lines from the value), and False is the server deciding for a SECTION.
    # pdfFromToolbar maps the same null to true, because the record toolbar always
    # prints the whole record -- a third scope, not a contradiction.
    DELIBERATE = {'header'}
    for k in sorted(set(fe_pdf) & set(be_pdf)):
        if k in DELIBERATE:
            continue
        ok(f'PDF default {k!r} agrees on both sides', fe_pdf[k] == be_pdf[k],
           f"front={fe_pdf[k]!r} back={be_pdf[k]!r}")
    ok("the deliberate exception is still the one we documented: front header is null",
       fe_pdf.get('header') is None, fe_pdf.get('header'))
    ok("...and the section-scope server answer is still False",
       be_pdf.get('header') is False, be_pdf.get('header'))
    resolver = (FE / 'utils' / 'pdfConfig.js').read_text(encoding='utf-8')
    ok("...and the toolbar scope still turns that null into true, on purpose",
       re.search(r"header:\s*cfg\.header === null \? true", resolver) is not None,
       'pdfFromToolbar no longer maps null -> true; the three scopes have collapsed')

    # ── 2. PAGE sections: a real mirror, and it must be equal
    fe_page = js_inline_object('hooks/usePageEditor.js', 'header: {')
    be_page = py_dict_from_return('pageconfig_schema.py', 'default_section_header')
    for k in ('frameStyle', 'bgColor', 'visible', 'title'):
        if k in fe_page and k in be_page:
            ok(f'page section header {k!r} agrees front/back', fe_page[k] == be_page[k],
               f"front={fe_page[k]!r} back={be_page[k]!r}")

    # ── 3. RECORD designer: the two front creators must agree with EACH OTHER
    fe_form = js_inline_object('components/RecordFormModal.jsx', 'header: {')
    fe_panel = js_inline_object('components/RecordLayoutsPanel.jsx', 'header: {')
    ok('the two record-designer section creators agree on frameStyle',
       fe_form.get('frameStyle') == fe_panel.get('frameStyle'),
       f"RecordFormModal={fe_form.get('frameStyle')!r} RecordLayoutsPanel={fe_panel.get('frameStyle')!r}")
    ok("a NEW record-designer section is still bordered (the maintainer's 468d0274, 2026-07-28)",
       fe_form.get('frameStyle') == 'border', fe_form.get('frameStyle'))

    # ── 4. the record ROOT section is deliberately UNframed, and that is not the
    # same question as 3. The audit read these two as one broken mirror; they are
    # a frame around the parts versus a frame around the whole. Pinned so the
    # difference is an answer rather than a rediscovery -- if either side moves,
    # this fails and the reason above has to be revisited on purpose.
    rl = (BE / 'recordlayout_schema.py').read_text(encoding='utf-8')
    m = re.search(r'"layoutId":\s*"rl_default".*?"frameStyle":\s*"(\w+)"', rl, re.S)
    ok('the auto-created record ROOT section is still unframed',
       m is not None and m.group(1) == 'none', m.group(1) if m else 'not found')
    m2 = re.search(r'hdr\["frameStyle"\]\s*=.*?else\s*"(\w+)"', rl)
    ok('the normalizer fallback for a header with no frameStyle is still "none" '
       '(legacy sections must not gain a border retroactively)',
       m2 is not None and m2.group(1) == 'none', m2.group(1) if m2 else 'not found')

    print(f"\n{_pass} passed, {_fail} failed")
    return 1 if _fail else 0


if __name__ == '__main__':
    sys.exit(main())
