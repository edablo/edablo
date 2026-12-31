# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2733 -- the address of an "Open URL" action of a Baserow button.

Baserow hands that action to the browser as a FORMULA. This is the small part of its
language an address is built with: text, numbers, get(), concat(), upper(), lower(),
strip(), encode_uri(), encode_uri_component(). Anything else is Unsupported, and known
BEFORE the button runs (parse), so a press never does half of its work first."""
import re
from urllib.parse import quote

_TOKEN = re.compile(r"""\s*(?:(?P<str>'(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*")|(?P<num>-?\d+(?:\.\d+)?)"""
                    r"""|(?P<name>[A-Za-z_]\w*)|(?P<op>[(),]))""", re.S)
_COMPONENT = "!'()*~-_."
_CALLS = {
    "concat": (1, None, lambda a: "".join(a)),
    "upper": (1, 1, lambda a: a[0].upper()),
    "lower": (1, 1, lambda a: a[0].lower()),
    "strip": (1, 1, lambda a: a[0].strip()),
    "encode_uri": (1, 1, lambda a: quote(a[0], safe=_COMPONENT + ";,/?:@&=+$#")),
    "encode_uri_component": (1, 1, lambda a: quote(a[0], safe=_COMPONENT)),
}
_MAX = 20000


class Unsupported(ValueError):
    """edablo cannot work this formula out."""


class NoValue(ValueError):
    """The formula is fine, this record (or an earlier action) has no such value."""


def _tokens(text):
    pos, out, text = 0, [], text.rstrip()
    while pos < len(text):
        m = _TOKEN.match(text, pos)
        if not m:
            raise Unsupported("unreadable")
        out.append((m.lastgroup, m.group(m.lastgroup)))
        pos = m.end()
    return out


def parse(stored):
    """The tree of a stored formula: ("text", s) | ("get", path) | (function, [trees])."""
    if isinstance(stored, dict):
        text, raw = str(stored.get("formula") or ""), stored.get("mode") == "raw"
    else:
        text, raw = str(stored or ""), False
    if raw or not text.strip():
        return "text", text
    if len(text) > _MAX:
        raise Unsupported("too long")
    toks = _tokens(text)
    tree, at = _expr(toks, 0, 0)
    if at != len(toks):
        raise Unsupported("operator")
    return tree


def _expr(toks, at, depth):
    if at >= len(toks) or depth > 50:
        raise Unsupported("unfinished")
    kind, val = toks[at]
    if kind == "str":
        return ("text", re.sub(r"\\(.)", r"\1", val[1:-1], flags=re.S)), at + 1
    if kind == "num":
        return ("text", val), at + 1
    if kind != "name" or at + 1 >= len(toks) or toks[at + 1][1] != "(":
        raise Unsupported("syntax")
    args, at = [], at + 2
    while True:
        if at < len(toks) and toks[at] == ("op", ")") and not args:
            break
        arg, at = _expr(toks, at, depth + 1)
        args.append(arg)
        if at >= len(toks) or toks[at] not in (("op", ","), ("op", ")")):
            raise Unsupported("syntax")
        if toks[at][1] == ")":
            break
        at += 1
    at += 1
    if val == "get":
        if len(args) != 1 or args[0][0] != "text":
            raise Unsupported("get")
        path = args[0][1].split(".")
        if len(path) < 2 or path[0] not in ("fields", "row", "previous_action"):
            raise Unsupported("get " + path[0])
        return ("get", path), at
    if val not in _CALLS or len(args) < _CALLS[val][0] or (_CALLS[val][1] and len(args) > _CALLS[val][1]):
        raise Unsupported(val)
    return (val, args), at


def as_text(v):
    """A cell as Baserow writes it into an address; a date stays 2026-12-31."""
    if v is None:
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    if isinstance(v, dict):
        return as_text(next((v[k] for k in ("value", "visible_name", "name", "title") if v.get(k) is not None), None))
    if isinstance(v, (list, tuple)):
        return ", ".join(filter(None, map(as_text, v)))
    return str(v)


def _get(path, record, results):
    """record: {"id": .., "field_<id>": cell}; results: {action id: answer of Baserow}."""
    if path[0] in ("fields", "row"):
        if path[1] not in record or len(path) > 2:
            raise NoValue(path[1])
        return as_text(record[path[1]])
    done = results.get(path[1])
    if done is None:
        raise NoValue(path[1])
    val, names = done.get("data"), done.get("field_names") or {}
    for seg in path[2:]:
        if isinstance(val, dict) and (seg in val or names.get(seg) in val):
            val = val[seg] if seg in val else val[names[seg]]
        elif isinstance(val, list) and seg.isdigit() and int(seg) < len(val):
            val = val[int(seg)]
        else:
            raise NoValue(seg)
    if isinstance(val, (dict, list)):
        raise NoValue(path[-1])       # a whole object is not a piece of an address
    return as_text(val)


def evaluate(tree, record, results):
    head, rest = tree
    if head == "text":
        return rest
    if head == "get":
        return _get(rest, record, results)
    return _CALLS[head][2]([evaluate(a, record, results) for a in rest])


def address(tree, record, results):
    """A link a browser may open: web, mail or phone. NoValue for anything else."""
    url = re.sub(r"\s", "%20", re.sub(r"[\x00-\x1f\x7f]", "", evaluate(tree, record, results).strip()))
    if url.startswith("//"):
        url = "https:" + url
    if re.match(r"(?i)(https?://[^/]|mailto:.|tel:.)", url):
        return url
    if re.match(r"(?i)[a-z0-9-]+(\.[a-z0-9-]+)+([/?#:]|$)", url):
        return "https://" + url
    raise NoValue("address")
