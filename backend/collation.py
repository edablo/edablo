# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/collation.py
"""Sort keys for user-visible LABELS ordered on the server.

Python's default string comparison is by code point, so L-with-stroke (U+0141)
sorts after Z and a-with-ogonek (U+0105) after z. Any alphabetical list built
with a bare sorted() therefore looks broken to anyone reading names in Polish,
Czech, German, French, Spanish or a Scandinavian language.

WHY ICU, AND NOT THE HAND-ROLLED FOLD THIS MODULE USED TO BE (T1101, 2026-08-22)

The first version folded every letter to a base form and justified itself with:
"no PyICU dependency and no locale.setlocale -- the latter is process-wide,
thread-hostile state". The second half is true. The first half borrowed its
authority from the second: PyICU keeps no global state, a Collator is an object
you create per locale, so the argument against setlocale never applied to it.

The deeper problem is that folding cannot be correct, because there is no
locale-free answer. Measured on this machine, ICU 76.1:

    pl   ... Zawadzka, Zubek, Z-with-dot-ak      its own letter, after every Z
    de   ... Z-with-dot-ak, Zawadzka, Zubek      folds to Z
    sv   Andersson, Zetterberg, A-ring-berg       A-ring sorts AFTER z

Those three orders contradict each other, and each is correct in its language.
One fold table must pick one and be wrong for the rest -- and the people who
notice are precisely those reading names in their own alphabet.

So label order is a function of the READER's locale, and both halves of the app
now compute it with the same engine: Intl.Collator in the browser, ICU here.
Same CLDR tables, same answer, for the same user.

THE LOCALE IS CLIENT INPUT

It arrives in a request header, so it is untrusted. ICU raises on a malformed
tag -- icu.Locale('z' * 40) and icu.Locale('pl; DROP TABLE') both raise
ICUError: Illegal argument -- which, unvalidated, turns one header into a 500 on
every aggregate endpoint. normalize_locale() is the only door in: it caps the
length, whitelists the shape, and falls back instead of raising. The collator
cache is bounded for the same reason: cache keys chosen by a client are a
memory-growth vector, not just a performance detail.

STRENGTH

Default (tertiary), deliberately. At PRIMARY strength -- the old
sensitivity:'base' -- de "Zaeh" vs "Zah", "Stra-sharp-s" vs "Strasse" and
"Zak" vs "Z-with-dot-ak" outside Polish all compare EQUAL, so their order is
decided by whatever sequence the rows happened to arrive in from the database.
The same list could come out differently on two refreshes. Tertiary keeps the
Polish order identical and removes the coin flip.

FALLBACK

A machine without python3-icu -- a CI runner, a fresh container -- still has to
sort something. The fold path below survives as that fallback, with its honest
limitation: it yields the locale-free order, correct for L-with-stroke, wrong
for Z-with-dot. It warns once, so a silently degraded ordering leaves a trace in
the log instead of quietly looking fine.
"""
import logging
import re
import unicodedata
from functools import lru_cache

try:
    import icu as _icu
except ImportError:                      # pragma: no cover - depends on host
    _icu = None

log = logging.getLogger(__name__)

# Used when the reader's locale is absent, malformed or rejected by ICU. Polish
# because that is who reads these panels today; it is a fallback, not a policy.
DEFAULT_LOCALE = "pl"

# BCP-47 shape plus the @key=value form ICU accepts for collation variants
# (de@collation=phonebook). Length capped well under the point where ICU starts
# raising -- this string comes from a browser.
_TAG_RE = re.compile(r"^[A-Za-z0-9_@=-]{1,35}$")

_MAX_COLLATORS = 32

_fallback_warned = False

# Latin letters with no NFKD decomposition: normalize() returns them unchanged,
# so the fallback has to spell the folding out. Values are the base letter(s)
# each one is alphabetised under in the languages that use it.
_FOLD = {
    "\u0141": "L",  "\u0142": "l",     # L/l with stroke      pl
    "\u0110": "D",  "\u0111": "d",     # D/d with stroke      hr, vi
    "\u00d8": "O",  "\u00f8": "o",     # O/o with stroke      da, no
    "\u00c6": "AE", "\u00e6": "ae",    # AE/ae ligature       da, no, is
    "\u0152": "OE", "\u0153": "oe",    # OE/oe ligature       fr
    "\u00df": "ss",                    # sharp s              de
    "\u00de": "TH", "\u00fe": "th",    # thorn                is
    "\u00d0": "D",  "\u00f0": "d",     # eth                  is
    "\u0131": "i",                     # dotless i            tr
}

_DIGITS = re.compile(r"\d+")


def first_language_tag(header):
    """First tag of an Accept-Language header, q-weights ignored.

    'pl-PL,pl;q=0.9,en-US;q=0.8' -> 'pl-PL'. Browsers list their preference
    first, and we only need one.
    """
    if not header:
        return ""
    return str(header).split(",")[0].split(";")[0].strip()


def normalize_locale(tag):
    """A locale tag safe to hand to ICU, or DEFAULT_LOCALE. Never raises.

    This is the ONLY entry point for a locale that came from a client. An
    unknown-but-well-formed tag ('xx-YY') is passed through on purpose: ICU
    resolves it to root collation, which is a reasonable answer, whereas
    guessing on the client's behalf is not.
    """
    if tag is None:
        return DEFAULT_LOCALE
    tag = str(tag).strip()
    if not tag or not _TAG_RE.match(tag):
        return DEFAULT_LOCALE
    return tag


def locale_from_headers(explicit, accept_language=None):
    """Reader's collation locale from request headers.

    `explicit` is the locale the frontend collator actually RESOLVED to, which
    is what makes the two sides agree -- Accept-Language is only the request.
    """
    return normalize_locale(explicit or first_language_tag(accept_language))


@lru_cache(maxsize=_MAX_COLLATORS)
def _collator(tag):
    """Cached ICU collator for a normalized tag, or None if ICU is unavailable
    or rejects the tag. Bounded: the key is client-chosen."""
    if _icu is None:
        return None
    try:
        c = _icu.Collator.createInstance(_icu.Locale(tag))
        # "Zlecenie 2" before "Zlecenie 10", matching numeric:true in the browser.
        c.setAttribute(_icu.UCollAttribute.NUMERIC_COLLATION,
                       _icu.UCollAttributeValue.ON)
        return c
    except Exception:
        log.warning("collation: ICU rejected locale %r, falling back", tag)
        return None


def fold(s):
    """Base-letter form of a label: stroked/ligature letters spelled out,
    combining marks dropped, case folded. Fallback path only."""
    if s is None:
        return ""
    s = "".join(_FOLD.get(ch, ch) for ch in str(s))
    s = unicodedata.normalize("NFKD", s)
    return "".join(ch for ch in s if not unicodedata.combining(ch)).casefold()


def _fold_parts(text):
    """Digit runs as numbers, letter runs as text -- the fallback's stand-in for
    ICU numeric collation."""
    base = fold(text)
    parts = []
    last = 0
    for m in _DIGITS.finditer(base):
        if m.start() > last:
            parts.append((0, base[last:m.start()], 0))
        parts.append((1, "", int(m.group())))
        last = m.end()
    if last < len(base):
        parts.append((0, base[last:], 0))
    return tuple(parts)


def sort_key(s, locale=None):
    """Key for sorted()/list.sort() over labels a person reads as an alphabet.

    Pass the reader's locale. Omitting it is not an error, but it silently means
    DEFAULT_LOCALE, so check_collation.py flags a bare call -- the point of this
    module is that the order follows the reader.

    The leading discriminator keeps ICU keys and fallback keys from ever being
    compared against each other; within one process only one path is live, but a
    mixed list would otherwise raise on a tuple comparison rather than merely
    sort oddly. The original string is the final tiebreaker so two labels that
    collate equal still have a stable, repeatable order.
    """
    text = "" if s is None else str(s)
    c = _collator(normalize_locale(locale))
    if c is None:
        global _fallback_warned
        if not _fallback_warned and _icu is None:
            _fallback_warned = True
            log.warning("collation: python3-icu missing -- labels fall back to "
                        "locale-free ordering (Z-with-dot will sort as Z)")
        return (0, _fold_parts(text), text)
    return (1, c.getSortKey(text), text)

