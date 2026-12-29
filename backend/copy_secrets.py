# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2636 -- what looks like a secret inside a TEXT of an automation step, for the copies and
snapshots (copy_automations.py says which setting is cleaned how).

A text is a Baserow formula ('fixed' or concat('fixed', get('...'))) or plain. Only the fixed
parts are read and changed; neighbours in one concat() are read TOGETHER, so a key cut in two
is still a key. Taken out:

  known shapes    edablok_, sk_live_ / sk-, whsec_, xoxb-, ghp_, glpat-, AKIA, AIza, SG., JWT,
                  a Telegram bot token, "Bearer ...", a private key
  named values    "pin_token": 12345, token=abc, "password": "...", <password>...</password>,
                  {"name": "X-Api-Key", "value": "..."}
  addresses       user:password@; the whole address of a known webhook host or path; a part of
                  the path that looks like a key or follows /key/ or /token/; query values
  random text     a run of 20 or more letters and digits that is not made of words, dates and
                  numbers (an IBAN and a UUID outside an address stay)

IT CANNOT KNOW EVERYTHING. A short secret under an ordinary name ({"code": "1234"}, "ask for
Rex at the door") looks like any other text and STAYS. README.txt, the manual and the screen
say so; do not write there that nothing secret can be left.

When in doubt a value goes: an id in an address that looks like a key is typed in again by
the owner, a key that stays is a leak.
"""
from __future__ import annotations

import re
from urllib.parse import unquote

# What a setting is called when it holds a secret. "author", "keyword" are ordinary words.
_N = (r"(?:key(?!word|board|stone|note)|token|secret|passw|passphrase|passcode|pwd|auth(?!or(?!i[sz]))|signature"
      r"|credential|session_?id|cookie|jwt|has[lł]o|klucz|kennwort|schl(?:ü|ue)ssel|contrase|clave|chiave|parola"
      r"|(?<![A-Za-z])(?:pass|pin|sig|otp)(?![A-Za-z]))")
SECRET_NAME = re.compile(_N + r"|session", re.I)
_LOOKS = re.compile(r"[A-Za-z0-9_\-.~+/=]{16,}")
_UUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", re.I)
_KNOWN = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)"
    r"|edablok_[A-Za-z0-9_-]+"
    r"|(?<![A-Za-z0-9])(?:(?:sk|pk|rk)_(?:live|test)_[A-Za-z0-9_-]{6,}|(?:sk|pk|rk)-[A-Za-z0-9_-]{16,}"
    r"|(?:whsec|sbp|npm|hf|ntn|glpat|github_pat|lin_api|dop_v1|xapp|shp(?:at|ss|ca|pa))[_-][A-Za-z0-9_+/=-]{16,}"
    r"|xox[a-z]-[A-Za-z0-9-]{10,}|gh[pousr]_[A-Za-z0-9]{20,}|A[KS]IA[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{30,}"
    r"|SG\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}|ya29\.[A-Za-z0-9_-]{10,}|\d{6,12}:[A-Za-z0-9_-]{30,})", re.S)
# A signed web token. Looked for once per run of its characters, not once per "eyJ" inside
# a run: that costs the square of the run (T2695).
_RUN = re.compile(r"(?<![A-Za-z0-9_-])[A-Za-z0-9_-]+(?=\.[A-Za-z0-9_-]{5})")
_EYJ = re.compile(r"\beyJ(?=[A-Za-z0-9_-]{5})")
_JWT_TAIL = re.compile(r"\.[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]*")
# "Bearer abc...": only when what follows is no ordinary word ("Basic information" stays)
_SCHEME = re.compile(r"\b(Bearer|Basic|Token)(\s+)([A-Za-z0-9._~+/=-]{8,})", re.I)
# At most 80 signs on each side: a longer run is no name, and the search stays quick.
_NAME = r"(?<![\w.-])[\w.-]{0,80}?" + _N + r"[\w.-]{0,80}"
_PAIR = re.compile(r'((?<!\\)\\*"(?:name|key|header)\\*"\s*:\s*\\*"[^"\\]{0,80}?' + _N + r'[^"\\]{0,80}\\*"\s*,\s*\\*"value\\*"\s*:\s*)'
                   r'(\\+"[^"\\]*|"(?:[^"\\]|\\.)*|[\w.+-]+)', re.I | re.S)
_QUOTED = re.compile(r"(" + _NAME + r"\\*[\"']?\s*[:=]\s*)(\\+\"[^\"\\]+|\"(?:[^\"\\]|\\.)+|'[^']+)", re.I | re.S)
_LIST = re.compile(r'(' + _NAME + r'\\*"\s*:\s*)\[[^\[\]{}]*\]', re.I)
_NUMBER = re.compile(r'(' + _NAME + r')(\\*")(\s*:\s*)(-?\d[\w.+-]*)', re.I)
_BARE = re.compile(r"(" + _NAME + r")(=|\s*:\s*|\s+=\s*)([^\s\"'\\,;&<>{}\[\]()]+)", re.I)
_XML_OPEN = r"(<(?:[\w-]{1,80}:)?[\w.-]{0,80}?" + _N + r"[\w.-]{0,80}(?:\s[^<>]*)?>)"
_XML = re.compile(_XML_OPEN + r"(<!\[CDATA\[.*?\]\]>|[^<>]+)(?=</)", re.I | re.S)
_XML_PLAIN = re.compile(_XML_OPEN + r"([^<>]+)(?=</)", re.I | re.S)
_URL = re.compile(r"[a-z][a-z0-9+.-]{1,20}:(?:\\?/){2}(?:\\/|[^\s\"'<>\\])+", re.I)
_USERINFO = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*://[^/?#]*@")
# Addresses that work like a password as a whole: a host or a folder called hook / webhook,
# and services whose addresses do not say so.
HOOK = re.compile(r"/(?:web)?hooks?(?:-test|b2)?/|//(?:[\w-]+\.)*(?:web)?hooks?\.|/sendwebhookdata/"
                  r"|//(?:[\w-]+\.)*(?:hc-ping\.com|ntfy\.sh|pipedream\.net|maker\.ifttt\.com|logic\.azure\.com|powerplatform\.com)(?:[:/]|$)",
                  re.I)
_FOLDER = re.compile(r"(?:api[_-]?)?key|(?:access|api|auth)?[_-]?token|secret|password|sig|signature", re.I)
_RANDOM = re.compile(r"data:image/[\w.+-]+;base64,[A-Za-z0-9+/=]+|[A-Za-z0-9_\-.~+/=]{20,}")


def looks_like_key(text):
    """The strict question, for a value that stands alone in a query or form field."""
    text = unquote(text or "")
    return bool(_LOOKS.fullmatch(text) and re.search(r"\d", text) and re.search(r"[A-Za-z]", text))


def _iban(text):
    if not re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{11,30}", text):
        return False
    return int("".join(str(int(c, 36)) for c in text[4:] + text[:4])) % 97 == 1


def is_random(text):
    """No words, dates or plain numbers: '4f9a81c2be77d0' yes, 'create-invoice-2026' no."""
    parts = [p for p in re.split(r"[-_.~+=:/]+", text) if p]
    light = heavy = longest = 0
    for p in parts:
        if p.isdigit():
            continue
        if p.isalpha():
            caps = sum(c.isupper() for c in p)
            if len(p) <= 8 or (len(p) <= 24 and caps in (0, len(p))) or (len(p) <= 40 and caps and caps <= 0.35 * len(p)):
                continue
        elif len(p) <= 5 or re.fullmatch(r"[A-Za-z]{1,16}\d{1,4}|\d{1,14}[A-Za-z]{1,3}|\d{1,8}T\d{1,6}Z?", p):
            light += 1
            continue
        heavy += len(p)
        longest = max(longest, len(p))
    return (heavy >= 8 and len(text) >= 16) or longest >= 12 or (light >= 4 and light * 2 > len(parts) and len(text) >= 16)


def _segment(seg, before):
    """One part of a path, without what looks like a key."""
    plain = unquote(seg)
    m = re.match(r"(bot)\d{5,}:", plain)
    if m:
        return m.group(1)
    runs = re.findall(r"[A-Za-z0-9_\-.~+=:]{12,}", plain)
    if any(is_random(r) or _UUID.search(r) for r in runs):
        return ""
    if _FOLDER.fullmatch(before) and re.search(r"\d", plain) and not re.fullmatch(r"v\d+|[A-Za-z]+\d", plain):
        return ""
    return seg


def _path(text):
    out, before = [], ""
    for seg in text.split("/"):
        out.append(_segment(seg, before))
        before = seg
    return "/".join(out)


def _query(text):
    out = []
    for part in re.split(r"([&;])", text):
        name, eq, value = part.partition("=")
        if eq and value and (SECRET_NAME.search(unquote(name)) or looks_like_key(value)):
            part = name + "="
        elif not eq and looks_like_key(name):
            part = ""
        out.append(part)
    return "".join(out)


def _tail(text, in_query=False):
    """An address from its path on."""
    m = re.match(r"([^?#]*)(.*)", text, re.S)
    path, rest = (("", text) if in_query else m.groups())
    out = _path(path)
    for mark, piece in re.findall(r"([?#]?)([^?#]*)", rest):
        out += mark + _query(piece)
    return out


def clean_url(url):
    """'' for an address that is a secret as a whole, else the address without its keys."""
    if _USERINFO.match(url) or HOOK.search(url):
        return ""
    m = re.match(r"([A-Za-z][A-Za-z0-9+.-]*://[^/?#]*)(.*)", url, re.S)
    if not m:
        return _tail(url)
    start, tail = m.groups()
    if re.search(r"//api\.telegram\.org(?::\d+)?$", start, re.I):
        tail = re.sub(r"^((?:/file)?/bot)[^/?#]+", r"\1", tail)
    return start + _tail(tail)


def _url_in_text(m):
    url = m.group(0)
    if "\\/" in url:
        return clean_url(url.replace("\\/", "/")).replace("/", "\\/")
    return clean_url(url)


def _number(m):
    if re.search(r"tokens$", m.group(1), re.I) and re.fullmatch(r"\d{1,7}", m.group(4)):
        return m.group(0)                       # "max_tokens": 1000 is a limit
    return m.group(1) + m.group(2) + m.group(3) + m.group(2) * 2


def _bare(m):
    name, sep, value = m.groups()
    if value.lower() in ("true", "false", "null", "none") or (
            re.search(r"tokens$", name, re.I) and re.fullmatch(r"\d{1,7}", value)):
        return m.group(0)
    if sep == "=" or (len(value) >= 4 and re.search(r"[^A-Za-z.!?:]", value)):
        return name + sep
    return m.group(0)                           # "Password: ask Anna"


def _opened(m):
    """The value goes, the quote that opens it stays."""
    return m.group(1) + (re.match(r"\\*[\"']?", m.group(2)).group(0) or '""')


def _random(m):
    t = m.group(0)
    return t if t.startswith("data:") or _UUID.fullmatch(t) or _iban(t) or not is_random(t) else ""


def _no_tokens(text):
    out, done = [], 0
    for run in _RUN.finditer(text):
        if run.start() < done:
            continue
        start = _EYJ.search(text, run.start(), run.end())
        tail = start and _JWT_TAIL.match(text, run.end())
        if tail:
            out.append(text[done:start.start()])
            done = tail.end()
    out.append(text[done:])
    return "".join(out)


def _no_xml(text):
    """A CDATA block is searched for only where one can still end; a block that never ends
    would otherwise be read to the end of the text once per opening tag (T2695)."""
    end = text.rfind("]]></")
    cut = end + 5 if end >= 0 else 0
    return _XML.sub(r"\1", text[:cut]) + _XML_PLAIN.sub(r"\1", text[cut:])


def clean_text(text):
    """A plain text without what looks like a secret."""
    text = _URL.sub(_url_in_text, text)
    text = _no_tokens(_KNOWN.sub("", text))
    text = _SCHEME.sub(lambda m: m.group(1) + m.group(2) if re.search(r"\d|=$", m.group(3)) or len(m.group(3)) >= 20
                       else m.group(0), text)
    text = _PAIR.sub(_opened, text)
    text = _QUOTED.sub(_opened, text)
    text = _LIST.sub(r"\1[]", text)
    text = _NUMBER.sub(_number, text)
    text = _BARE.sub(_bare, text)
    text = _no_xml(text)
    return _RANDOM.sub(_random, text)


# ── formulas ─────────────────────────────────────────────────────────────────

_FIXED = re.compile(r"'(?:[^'\\]|\\.)*'|\"(?:[^\"\\]|\\.)*\"", re.S)
# a text whose end is missing runs to the end of the formula, in one step
_TOKEN = re.compile(r"'(?:[^'\\]|\\.)*(?:'|\\?\Z)|\"(?:[^\"\\]|\\.)*(?:\"|\\?\Z)|[A-Za-z_]\w*\s*\(|[(),]|\s+|[A-Za-z_]\w*|.", re.S)


def _groups(formula):
    """(tokens, [[numbers of the fixed texts that end up next to each other]]), or None
    when this is no formula: then the whole of it is plain text."""
    tokens, groups, frames, last, before = _TOKEN.findall(formula), [], [], None, "("
    for i, t in enumerate(tokens):
        if t.isspace():
            continue
        if t[0] in "'\"":
            if not _FIXED.fullmatch(t) or before not in ("(", ","):
                return None
            name = frames[-1] if frames else ""
            if name != "get":
                if last is not None and name == "concat":
                    groups[-1].append(i)
                else:
                    groups.append([i])
                last = i
        elif t[-1] == "(":
            frames.append(t[:-1].strip().lower())
            last = None
        elif t == ")":
            if not frames:
                return None
            frames.pop()
            last = None
        elif t != ",":
            last = None
        before = "(" if t[-1] == "(" else "," if t == "," else "x"
    return (tokens, groups) if groups and not frames else None


def _inner(token):
    return token[1:-1].replace("\\" + token[0], token[0])


def fixed_texts(value):
    """The fixed texts of a value, neighbours joined."""
    raw = isinstance(value, dict) and (value.get("mode") or "simple") == "raw"
    text = str((value.get("formula") if isinstance(value, dict) else value) or "")
    parsed = None if raw else _groups(text)
    if parsed is None:
        return [text]
    return ["".join(_inner(parsed[0][i]) for i in g) for g in parsed[1]]


def _rewrite(value, clean):
    """`value` with clean(text, number of the text) applied to each fixed text."""
    raw = isinstance(value, dict) and (value.get("mode") or "simple") == "raw"
    text = str((value.get("formula") if isinstance(value, dict) else value) or "")
    parsed = None if raw else _groups(text)
    if parsed is None:
        out = clean(text, 0)
    else:
        tokens, groups = parsed
        for n, g in enumerate(groups):
            old = "".join(_inner(tokens[i]) for i in g)
            new = clean(old, n)
            if new != old:
                q = tokens[g[0]][0]
                tokens[g[0]] = q + new.replace(q, "\\" + q) + q
                for i in g[1:]:
                    tokens[i] = q + q
        out = "".join(tokens)
    if out == text:
        return value, False
    return ({**value, "formula": out} if isinstance(value, dict) else out), True


def clean_formula(value):
    """(a value -- formula or raw text -- without what looks like a secret, changed?)."""
    return _rewrite(value, lambda text, n: clean_text(text))


def clean_address(value):
    """(the address of an HTTP step without its keys, changed?). '' when the whole address
    works like a password."""
    texts = fixed_texts(value)
    if texts and any(_USERINFO.match(t.strip()) or HOOK.search(t) for t in texts):
        return ({**value, "formula": ""} if isinstance(value, dict) else ""), True

    def clean(text, n):
        if n == 0 or "://" in text:
            out = clean_url(text)
        else:                                    # what follows a value from the data
            out = _tail(text, in_query=any("?" in t for t in texts[:n]))
        return clean_text(out)
    return _rewrite(value, clean)


__all__ = ["SECRET_NAME", "HOOK", "looks_like_key", "is_random", "clean_text", "clean_url", "clean_formula",
           "clean_address", "fixed_texts"]
