# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/compose_text.py — T1317: field tokens in short copy, server side.
#
# The MIRROR of frontend/src/utils/composeText.js. `{{Field | fn | fn(arg)}}`
# in a record Text widget's title / description, resolved against ONE row.
# The screen resolves in JS, the record PDF resolves here, and the two are held
# together by ONE fixture -- scripts/compose_text_fixtures.json -- that
# test_compose_text.cjs and test_compose_text.py both run. Every rule below has
# a twin over there; change one without the fixture and the paper stops
# matching the screen (T940).
#
# Fail-soft, identically on both sides: an unknown field is an empty string, an
# unknown function is skipped, nothing here raises on user-authored text.
#
# Item model (T1326): every element is {"raw","text"}. `raw` is the unformatted
# string and drives `sort` (numeric when every raw is a number; ISO dates order
# themselves); `text` is what the reader sees and drives unique / join / lines /
# upper / lower. `lookup(ref)` may return (found, value, fmt) where fmt(scalar)
# is the field's OWN display formatter -- the PDF hands in the same _fmt_num and
# date_display.format_value it prints field widgets with, so a token reads
# exactly like the field beside it.
#
# Role gating is INHERITED, never re-implemented: the caller hands in the row
# it got from get_table_data, which has already stripped every field the real
# role may not read (same contract as pdf_record._render_record_field). A token
# naming a stripped field therefore resolves to '' -- it is not in the dict --
# and never sees the value. Do not pass a raw PG row in here.
import re
import unicodedata
from decimal import Decimal

_TOKEN = re.compile(r"\{\{([^{}]+)\}\}")
_NUM = re.compile(r"^\s*-?\d+(?:[.,]\d+)?\s*$")
_FN = re.compile(r"^([A-Za-z_]+)(?:\s*\(([\s\S]*)\)|\s+(\S[\s\S]*))?$")

# The functions a token may pipe through. The JS side exports the same list and
# both test harnesses assert equality -- a function added on one side only would
# otherwise work on screen and silently vanish on paper.
SUPPORTED_FNS = ["unique", "sort", "join", "lines", "count", "first", "last", "upper", "lower", "default", "replace"]


def _scalar_of(x):
    if isinstance(x, dict):
        for k in ("visible_name", "value", "name", "title", "label", "url"):
            if x.get(k) not in (None, ""):
                return x[k]
        return ""
    return x


def token_items(v, scalar_text=None, fmt=None):
    """One value -> its list of {raw, text} (mirror of tokenItems)."""
    st = scalar_text or (lambda s: str(s))

    def raw_of(x):
        if x is None:
            return ""
        if isinstance(x, bool):
            return "Yes" if x else "No"
        if isinstance(x, (int, float, Decimal)):
            if isinstance(x, float) and x.is_integer():
                return str(int(x))
            return str(x)
        return str(st(x)).strip()

    def one(el):
        sc = _scalar_of(el)
        raw = raw_of(sc)
        if not raw:
            return None
        text = raw
        if fmt is not None and sc is not None and not isinstance(sc, bool):
            t = fmt(sc)
            if t is not None and str(t) != "":
                text = str(t)
        return {"raw": raw, "text": text}

    if v is None:
        return []
    lst = list(v) if isinstance(v, (list, tuple)) else [v]
    return [it for it in (one(x) for x in lst) if it]


def _split_pipes(inner):
    parts, cur, depth, q = [], "", 0, None
    for ch in inner:
        if q:
            cur += ch
            if ch == q:
                q = None
            continue
        if ch in ('"', "'"):
            q = ch
            cur += ch
            continue
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        if ch == "|" and depth == 0:
            parts.append(cur)
            cur = ""
            continue
        cur += ch
    parts.append(cur)
    return [p.strip() for p in parts]


def _unescape(m):
    c = m.group(1)
    return "\n" if c == "n" else "\t" if c == "t" else "\\"


# T1961: a multi-argument function (`replace("szt.", "pcs")`) reads `args`,
# split from the RAW argument text on commas outside quotes, each part then
# unquoted and unescaped exactly like a single `arg` (mirror of _splitArgs).
def _split_args(raw):
    if raw is None:
        return []
    out, cur, q = [], "", None
    for ch in raw:
        if q:
            cur += ch
            if ch == q:
                q = None
            continue
        if ch in ('"', "'"):
            q = ch
            cur += ch
            continue
        if ch == ",":
            out.append(cur)
            cur = ""
            continue
        cur += ch
    out.append(cur)
    res = []
    for a in out:
        s = a.strip()
        if len(s) >= 2 and s[0] in ('"', "'") and s[-1] == s[0]:
            s = s[1:-1]
        res.append(re.sub(r"\\(n|t|\\)", _unescape, s))
    return res


def parse_fn(spec):
    m = _FN.match(spec.strip())
    if not m:
        return None
    arg = m.group(2) if m.group(2) is not None else m.group(3)
    args = _split_args(arg)   # T1961
    if arg is not None:
        arg = arg.strip()
        if len(arg) >= 2 and arg[0] in ('"', "'") and arg[-1] == arg[0]:
            arg = arg[1:-1]
        arg = re.sub(r"\\(n|t|\\)", _unescape, arg)
    return {"name": m.group(1).lower(), "arg": arg, "args": args}


# T2695: what one widget's copy may grow to. Far above anything a record card holds; a step that
# would pass MAX_TOKEN_TEXT is skipped, and after MAX_RESOLVED the further tokens stay empty.
MAX_FNS = 50
MAX_TOKEN_TEXT = 200_000
MAX_RESOLVED = 1_000_000


def parse_token(inner):
    ref, *specs = _split_pipes(inner)
    return {"ref": ref, "fns": [f for f in (parse_fn(s) for s in specs[:MAX_FNS]) if f]}


def _is_num(s):
    return bool(_NUM.match(s))


def _num_of(s):
    return float(s.strip().replace(",", "."))


# Collation WITHOUT a locale -- see the twin comment in composeText.js. Polish
# alphabet order, other Latin diacritics right after their base letter, digits
# before letters, everything else by code point.
_ALPHA = "aąbcćdeęfghijklłmnńoópqrsśtuvwxyzźż"
_RANK = {ch: 100 + i * 2 for i, ch in enumerate(_ALPHA)}


def _char_rank(ch):
    if ch in _RANK:
        return _RANK[ch]
    if "0" <= ch <= "9":
        return ord(ch)
    base = "".join(c for c in unicodedata.normalize("NFD", ch) if not unicodedata.combining(c))
    if base != ch and len(base) == 1 and base in _RANK:
        return _RANK[base] + 1
    return 1000 + ord(ch)


def collation_key(s):
    return [_char_rank(ch) for ch in str(s).lower()]


def sort_items(items, desc=False):
    out = list(items)
    if out and all(_is_num(it["raw"]) for it in out):
        out.sort(key=lambda it: _num_of(it["raw"]))
    else:
        out.sort(key=lambda it: collation_key(it["raw"]))
    return out[::-1] if desc else out


def _lit(t):
    return {"raw": t, "text": t}


def apply_fns(items, fns):
    cur = list(items)
    for f in fns:
        name, arg = f["name"], f["arg"]
        if name == "unique":
            seen, nxt = set(), []
            for it in cur:
                if it["text"] not in seen:
                    seen.add(it["text"])
                    nxt.append(it)
            cur = nxt
        elif name == "sort":
            cur = sort_items(cur, (arg or "").lower() == "desc")
        elif name == "join":
            sep = ", " if arg is None else arg
            if len(sep) > 2 and sum(len(it["text"]) for it in cur) + len(sep) * (len(cur) - 1) > MAX_TOKEN_TEXT:
                sep = ", "
            cur = [_lit(sep.join(it["text"] for it in cur))] if cur else []
        elif name == "lines":
            cur = [_lit("\n".join(it["text"] for it in cur))] if cur else []
        elif name == "count":
            cur = [_lit(str(len(cur)))]
        elif name == "first":
            cur = cur[:1]
        elif name == "last":
            cur = cur[-1:]
        elif name == "upper":
            cur = [{"raw": it["raw"], "text": it["text"].upper()} for it in cur]
        elif name == "lower":
            cur = [{"raw": it["raw"], "text": it["text"].lower()} for it in cur]
        elif name == "default":
            if not cur:
                cur = [_lit("" if arg is None else arg)]
        elif name == "replace":   # T1961: literal, every occurrence, text only (raw keeps sort)
            a = f.get("args") or []
            frm = a[0] if a else ""
            to = a[1] if len(a) > 1 else ""
            grows = (len(to) - len(frm)) * sum(it["text"].count(frm) for it in cur) if frm else 0
            if frm and (grows <= 0 or sum(len(it["text"]) for it in cur) + grows <= MAX_TOKEN_TEXT):
                cur = [{"raw": it["raw"], "text": it["text"].replace(frm, to)} for it in cur]
        # unknown function: skipped, not an error
    return cur


# T1989: block conditionals -- {{if <cond>}} .. {{else}} .. {{end}}, nestable.
# <cond> is `<ref>` (has a value), `not <cond>`, `<ref> = "x"` (any item equals
# x, trimmed, case-insensitive, on text or raw) or `<ref> != "x"`. Keywords are
# LOWERCASE on purpose: a field may be titled "If overdue and days". A tag
# alone on its line takes its line break with it, so a false branch leaves no
# blank line. Fail-soft like tokens: unknown field = empty, an unclosed `if`
# closes at the end, a stray else / end is dropped. Mirror: composeText.js.
# T2695: only ONE part of each pattern may take a run of spaces, or a long run costs its square.
_BLOCK = re.compile(r"\{\{\s*(if\s[^{}]*|(?:else|end)\s*)\}\}")
_BLOCK_INNER = re.compile(r"^\s*(if\s[^{}]*|else|end)\s*$")
_BLOCK_LINE = re.compile(r"^[ \t]*\{\{\s*(?:if\s[^{}]*|(?:else|end)\s*)\}\}[ \t]*$")
_NOT = re.compile(r"^not\s+(.+)$", re.S)
_CMP = re.compile(r"^(.+?)(!=|=)\s*(.+)$", re.S)


def _unquote(v):
    v = v.strip()
    if len(v) >= 2 and v[0] in ('"', "'") and v[-1] == v[0]:
        v = v[1:-1]
    return v


def _parse_cond(body):
    """`[not] <ref> [(=|!=) <value>]` -> (neg, ref, op, value)."""
    b = body.strip()
    neg = False
    m = _NOT.match(b)
    if m:
        neg, b = True, m.group(1).strip()
    m = _CMP.match(b)
    if m:
        return neg, m.group(1).strip(), m.group(2), _unquote(m.group(3))
    return neg, b, None, None


def _cond_true(body, lookup, scalar_text):
    neg, ref, op, want = _parse_cond(body)
    found, value, fmt = lookup(ref)
    items = token_items(value, scalar_text, fmt) if found else []
    if op:
        w = want.lower()
        hit = any(it["text"].strip().lower() == w or it["raw"].lower() == w for it in items)
        res = hit if op == "=" else not hit
    else:
        res = bool(items)
    return (not res) if neg else res


def _standalone(s):
    lines = s.split("\n")
    out = []
    for i, line in enumerate(lines):
        if _BLOCK_LINE.match(line):
            out.append(line.strip())
        else:
            out.append(line if i == len(lines) - 1 else line + "\n")
    return "".join(out)


def apply_blocks(s, lookup, scalar_text=None):
    if not _BLOCK.search(s):
        return s
    s = _standalone(s)
    out, stack, pos, on = [], [], 0, True   # frame: [cond, in_else, parent_on]
    for m in _BLOCK.finditer(s):
        if on:
            out.append(s[pos:m.start()])
        pos = m.end()
        tag = m.group(1).rstrip()
        if tag.startswith("if"):
            cond = _cond_true(tag[2:], lookup, scalar_text) if on else False
            stack.append([cond, False, on])
            on = on and cond
        elif tag == "else":
            if stack and not stack[-1][1]:
                stack[-1][1] = True
                on = stack[-1][2] and not stack[-1][0]
        elif stack:
            on = stack.pop()[2]
    if on:
        out.append(s[pos:])
    return "".join(out)


def make_lookup(record, id_to_title, fmt_by_title=None):
    """record (keyed by field TITLE) + {field_N: title} [+ {title: fmt}] ->
    lookup(ref) -> (found, value, fmt). Resolution order: field id, exact title,
    case-insensitive title."""
    rec = record or {}
    ids = id_to_title or {}
    fmts = fmt_by_title or {}
    lower = {k.lower(): k for k in rec.keys()}

    def hit(t):
        return (True, rec[t], fmts.get(t))

    def lookup(ref):
        r = str(ref or "").strip()
        if not r:
            return (False, None, None)
        if r in ids:
            t = ids[r]
            return hit(t) if t in rec else (False, None, None)
        if r in rec:
            return hit(r)
        lk = lower.get(r.lower())
        if lk is not None:
            return hit(lk)
        return (False, None, None)

    return lookup


def resolve_tokens(text, lookup, escape=None, scalar_text=None):
    s = "" if text is None else str(text)
    if "{{" not in s:
        return s
    esc = escape or (lambda x: x)
    s = apply_blocks(s, lookup, scalar_text)   # T1989

    used = 0

    def sub(m):
        nonlocal used
        if used >= MAX_RESOLVED:
            return ""
        tok = parse_token(m.group(1))
        found, value, fmt = lookup(tok["ref"])
        if not found:
            return ""
        items = token_items(value, scalar_text, fmt)
        text = ", ".join(it["text"] for it in apply_fns(items, tok["fns"]))
        used += len(items) + len(text)
        return esc(text)

    return _TOKEN.sub(sub, s)


def format_duration(v, fmt):
    """Seconds -> the field's duration format. Mirror of columnHelpers.fmtDuration
    (the screen's only duration formatter); paper had none before T1326."""
    if v is None or v == "":
        return ""
    try:
        s = float(v)
    except (TypeError, ValueError):
        return str(v)
    sign = "-" if s < 0 else ""
    a = abs(s)
    days = int(a // 86400)
    h = int((a % 86400) // 3600)
    H = int(a // 3600)
    m = int((a % 3600) // 60)
    sec = a % 60
    mm = "%02d" % m
    ss = "%02d" % int(sec)
    if fmt == "d h":
        return "%s%dd %dh" % (sign, days, h)
    if fmt == "d h:mm":
        return "%s%dd %d:%s" % (sign, days, h, mm)
    if fmt == "d h:mm:ss":
        return "%s%dd %d:%s:%s" % (sign, days, h, mm, ss)
    if fmt == "h:mm":
        return "%s%d:%s" % (sign, H, mm)
    if fmt == "h:mm:ss.s":
        return "%s%d:%s:%s" % (sign, H, mm, ("%.1f" % sec).zfill(4))
    if fmt == "h:mm:ss.ss":
        return "%s%d:%s:%s" % (sign, H, mm, ("%.2f" % sec).zfill(5))
    if fmt == "h:mm:ss.sss":
        return "%s%d:%s:%s" % (sign, H, mm, ("%.3f" % sec).zfill(6))
    return "%s%d:%s:%s" % (sign, H, mm, ss)


def token_refs(text):
    s = "" if text is None else str(text)
    refs = []
    for m in _TOKEN.finditer(s):
        bm = _BLOCK_INNER.match(m.group(1))   # T1989: if -> its field; else / end -> none
        if bm:
            ref = _parse_cond(bm.group(1)[2:])[1] if bm.group(1).startswith("if") else ""
        else:
            ref = parse_token(m.group(1))["ref"]
        if ref and ref not in refs:
            refs.append(ref)
    return refs
