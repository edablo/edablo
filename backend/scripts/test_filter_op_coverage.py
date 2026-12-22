#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_filter_op_coverage.py

T1173. The question this file exists to answer: **can the backend actually run
every filter the designer is offered?**

Nobody could ask that before. The SQL compiler was an 801-line if/elif ladder,
and a ladder has no inventory -- you cannot enumerate what it matches, so an
operator the UI offered and no branch claimed compiled to an EMPTY WHERE and the
filter silently did nothing. That exact failure was filed five separate times
(T874, T883, T1031 S14, T1153, T1155) and each was found months later by someone
counting rows by hand. Since T1173 the compiler is a registry keyed on
(field kind, operator), so the inventory exists and this test reads it.

The UI side is read from the SOURCE, not transcribed: `OPERATORS` and
`OP_TO_BACKEND` are parsed out of `frontend/src/components/FilterControl/utils.js`.
A transcription would age exactly the way the ten operator dictionaries this
ticket merged aged -- silently, in the direction of the thing it was meant to
guard.

Four independent claims, because one of them alone would have passed while K-1
was live:

  1. REACHABLE -- every operator FilterControl offers for a field kind has a
     builder in the registry that compiles that kind.
  2. NAMED -- every name any of the three vocabularies can produce is either
     canonical or aliased in `filter_ops`. A name that is neither is the shape
     every one of the five bugs above had.
  3. MIRRORED -- `config_integrity._ALLOWED_OPS` still matches utils.js. That
     table decides whether a saved filter is reported to the owner as
     "type_incompatible", so when it drifts it accuses a WORKING filter of being
     broken, which is worse than saying nothing.
  4. EVALUABLE -- every canonical operator is either decidable by
     `router_stat._eval_cond` or listed in its UNSUPPORTED_OPS as a deliberate
     gap. That is the K-1 half: the tile and the grid answer one question.

Pure python, zero DB. Exit 0 = all pass.
"""
import os
import re
import sys

# KL-184: load through the PACKAGE -- these modules use relative imports and
# have no second life as scripts.
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, _ROOT)

from backend import filter_ops as FO                      # noqa: E402
from backend import filters_sql as FS                     # noqa: E402
from backend import router_stat as RS                     # noqa: E402
from backend import config_integrity as CI                # noqa: E402
from backend import form_visibility as FV                 # noqa: E402
from backend import router_ai_nlfilter as NL              # noqa: E402
from backend import ai_data_tools as AD                   # noqa: E402

_UTILS = os.path.join(_ROOT, "frontend", "src", "components", "FilterControl", "utils.js")

PASS = FAIL = 0


def chk(label, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("PASS  " + label)
    else:
        FAIL += 1
        print("FAIL  " + label + "  " + str(detail))


# ── Read the UI's operator table out of utils.js ─────────────────
def _block(src, name):
    """The {...} literal assigned to `name`, by brace balance (a regex cannot
    count braces and this object is three levels deep)."""
    i = src.index(name)
    i = src.index("{", i)
    depth, j = 0, i
    while j < len(src):
        if src[j] == "{":
            depth += 1
        elif src[j] == "}":
            depth -= 1
            if depth == 0:
                return src[i:j + 1]
        j += 1
    raise AssertionError("unbalanced braces after " + name)



# T1654: the harness follows the MODULE, not one of its files. utils.js stands at
# 974 of a 974-line cap with five siblings already beside it, so its exports can
# only move outward -- and a re-export seam (`export { X } from './y'`) leaves
# this harness without X and red on a refactor that changed no behaviour.
# Measured: moving OPERATORS to a sibling turned this file red; reading every
# .js in the directory turns it green again without touching a single rule.
# Only .js -- the directory also holds .jsx, which this harness cannot parse.
_DIR = os.path.dirname(_UTILS)
_SRC = "\n".join(open(os.path.join(_DIR, _f), encoding="utf-8").read()
                 for _f in sorted(os.listdir(_DIR)) if _f.endswith(".js"))
_KIND_RE = re.compile(r"^\s{2}(\w+):\s*\[", re.M)
_VALUE_RE = re.compile(r"value:\s*'([^']+)'")

_OPS_BLOCK = _block(_SRC, "export const OPERATORS")
UI_OPS = {}
_starts = [(m.group(1), m.end()) for m in _KIND_RE.finditer(_OPS_BLOCK)]
for idx, (kind, pos) in enumerate(_starts):
    end = _starts[idx + 1][1] if idx + 1 < len(_starts) else len(_OPS_BLOCK)
    UI_OPS[kind] = sorted({m.group(1) for m in _VALUE_RE.finditer(_OPS_BLOCK[pos:end])})

UI_BACKEND = dict(re.findall(r"^\s+([A-Za-z_][\w]*):\s*'([^']+)',",
                             _block(_SRC, "const OP_TO_BACKEND"), re.M))

chk("utils.js parsed: OPERATORS has every documented kind",
    len(UI_OPS) >= 18 and "text" in UI_OPS and "lookup_select" in UI_OPS,
    sorted(UI_OPS))
chk("utils.js parsed: OP_TO_BACKEND is non-trivial", len(UI_BACKEND) >= 40, len(UI_BACKEND))


# ── 1. REACHABLE: kind -> the registries that compile it ─────────
# A FilterControl kind maps onto the field MODELS the compiler dispatches on.
# Where a kind can fall through to the generic text registry, both are listed --
# that fall-through is the ladder's own behaviour, not a loophole.
KIND_REGISTRIES = {
    "text":           (FS._OPS_TEXT,),
    "number":         (FS._OPS_NUMBER,),
    "date":           (FS._OPS_DATE,),
    "boolean":        (FS._OPS_BOOLEAN,),
    "singleSelect":   (FS._OPS_SELECT,),
    "multiSelect":    (FS._OPS_MULTISELECT, FS._OPS_TEXT),
    "links":          (FS._OPS_LINK,),
    "rating":         (FS._OPS_NUMBER,),
    "uuid":           (FS._OPS_TEXT,),
    "autonumber":     (FS._OPS_NUMBER,),
    "password":       (FS._OPS_TEXT,),
    "formula_text":   (FS._OPS_TEXT,),
    "formula_number": (FS._OPS_NUMBER, FS._OPS_TEXT),
    # A formula shown as a select only reaches _OPS_STYLE when the field carries
    # a T981 selectStyle overlay -- which is also the ONLY condition under which
    # the UI reports this kind, so the two are the same precondition.
    "formula_select": (FS._OPS_STYLE, FS._OPS_TEXT),
    "lookup":         (FS._OPS_LOOKUP, FS._OPS_LOOKUP_SELECT),
    "lookup_select":  (FS._OPS_LOOKUP, FS._OPS_LOOKUP_SELECT),
    "file":           (FS._OPS_FILE,),
    "collaborators":  (FS._OPS_USER,),
    "userSingle":     (FS._OPS_USER,),
}

chk("every UI kind is mapped to a registry",
    not sorted(set(UI_OPS) - set(KIND_REGISTRIES)),
    sorted(set(UI_OPS) - set(KIND_REGISTRIES)))

unreachable = []
for kind, ops in UI_OPS.items():
    known = set()
    for reg in KIND_REGISTRIES.get(kind, ()):
        known |= set(reg)
    for op in ops:
        canon = FO.canonical_op(UI_BACKEND.get(op, op))
        if canon not in known:
            unreachable.append("%s.%s (-> %s)" % (kind, op, canon))
chk("every offered operator has a builder for its field kind",
    not unreachable, unreachable)


# ── 2. NAMED: no vocabulary can produce an unknown name ──────────
def _known(op):
    return op in FO.CANONICAL_OPS or op in FO.OP_ALIASES or op in FO.NAME_CARRIES_VALUE


unnamed = sorted({op for ops in UI_OPS.values() for op in ops if not _known(op)})
chk("every FilterControl operator name is canonical or aliased", not unnamed, unnamed)

unnamed_wire = sorted({v for v in UI_BACKEND.values() if not _known(v)})
chk("every toWhereString wire name is canonical or aliased", not unnamed_wire, unnamed_wire)

# An alias must land ON a canonical name, or the rename just moves the problem.
bad_targets = sorted({v for v in FO.OP_ALIASES.values() if v not in FO.CANONICAL_OPS})
chk("every alias target is canonical", not bad_targets, bad_targets)

# Nothing may be BOTH canonical and aliased away -- that reads as two answers.
both = sorted(set(FO.OP_ALIASES) & FO.CANONICAL_OPS)
chk("no name is both canonical and aliased", not both, both)

# T1341: the record PDF is the ELEVENTH reader of this vocabulary, and T1173 did
# not merge it because its map was private (`_OP_TO_BACKEND`, 28 of utils.js's 52
# rows). It had drifted the same way the other ten did: multiple_select_has_not
# -> 'unlike', which compiles to NOT(... ILIKE '%A,B%') for a two-option "has none
# of" -- no option label contains the glued pattern, so the NOT held for every row
# and the printout showed rows the widget on screen hides. Claims 1 and 2 above
# could not see it: it was a THIRD vocabulary nobody had told this file about.
#
# Two assertions, because the map could come back in either of two ways.
import backend.pdf_common as PDFC                                     # noqa: E402

pdf_unknown = sorted({op for ops in UI_OPS.values() for op in ops
                      if _known(op) != PDFC._known_op(op)})
chk("the record PDF's gate agrees with this file's, name for name",
    not pdf_unknown, pdf_unknown)

chk("the record PDF holds no private operator map",
    PDFC._OP_TO_BACKEND is FO.OP_ALIASES,
    "pdf_common._OP_TO_BACKEND is a separate object again")


# ── 3. MIRRORED: config_integrity still matches the UI ───────────
drift = []
for kind, ops in UI_OPS.items():
    allowed = CI._ALLOWED_OPS.get(kind)
    if allowed is None:
        # A kind config_integrity deliberately does not domain-check is fine;
        # a kind it checks with the WRONG set is not.
        continue
    missing = sorted(set(ops) - set(allowed))
    extra = sorted(set(allowed) - set(ops))
    if missing or extra:
        drift.append("%s: missing=%s extra=%s" % (kind, missing, extra))
chk("config_integrity._ALLOWED_OPS mirrors utils.js OPERATORS", not drift, drift)


# ── 3b. The two remaining per-consumer operator lists ────────────
# Neither is an alias table, so neither was merged: `router_ai_nlfilter._OPS` is
# a deliberately CURATED subset (the model is offered ten operators it can pick
# sensibly, not thirty), and `form_visibility` whitelists what its own evaluator
# executes. What both must not do is invent a name -- a key that matches nothing
# in utils.js reaches the LLM as a suggestion, or silently disables a rule.
nl_invented = []
for kind, ops in NL._OPS.items():
    known = set(UI_OPS.get(kind, ()))
    nl_invented += ["%s.%s" % (kind, op) for op in ops if op not in known]
chk("router_ai_nlfilter._OPS invents no operator name", not nl_invented, nl_invented)

_all_ui = {op for ops in UI_OPS.values() for op in ops}
fv_invented = sorted(set(FV.SECTION_VISIBILITY_OPS) - _all_ui)
chk("form_visibility whitelists only real FilterControl operators",
    not fv_invented, fv_invented)


# ── 4. EVALUABLE: the Python evaluator keeps up ──────────────────
# `router_stat` answers the SAME tile the SQL compiler answers. An operator it
# can neither decide nor name as a deliberate gap is the K-1 state exactly.
def _accounted(op):
    return op in RS.CANONICAL_OPS or op in RS.UNSUPPORTED_OPS or op in FO.NAME_CARRIES_VALUE


unaccounted = sorted({op for op in FO.CANONICAL_OPS
                      if not _accounted(op) and op not in ("always_true", "always_false")})
chk("every canonical operator is decidable or a named gap in router_stat",
    not unaccounted, unaccounted)

overlap = sorted(RS.CANONICAL_OPS & RS.UNSUPPORTED_OPS)
chk("router_stat: decidable and unsupported are disjoint", not overlap, overlap)


# ── The control run: the guard must be able to FAIL ──────────────
# Verify step 4 of the ticket asks for this explicitly, and it is the point:
# ...and the fourth dictionary (T2133, added here by T2148): ai_data_tools.KIND_OPS,
# what the assistant's and the connector's data tools send. It sat outside this file,
# and its failure is the quiet one: filters_sql DROPS a pair it cannot compile, so a
# bad entry answers a narrower question with a wider list of rows.
AD_REGISTRIES = {
    "text": (FS._OPS_TEXT,), "num": (FS._OPS_NUMBER,), "bool": (FS._OPS_BOOLEAN,),
    "date": (FS._OPS_DATE,), "select": (FS._OPS_SELECT,), "multi": (FS._OPS_MULTISELECT,),
    "link": (FS._OPS_LINK,), "lookup": (FS._OPS_LOOKUP, FS._OPS_LOOKUP_SELECT),
    "lookup_bool": (FS._OPS_LOOKUP,), "file": (FS._OPS_FILE,), "user": (FS._OPS_USER,),
}


def _ad_dropped(table):
    out = []
    for kind, ops in table.items():
        known = set()
        for reg in AD_REGISTRIES.get(kind, ()):
            known |= set(reg)
        out += ["%s.%s -> %s" % (kind, op, api) for op, api in ops.items()
                if FO.canonical_op(api) not in known]
    return out


chk("every ai_data_tools.KIND_OPS kind is mapped to a registry",
    not sorted(set(AD.KIND_OPS) - set(AD_REGISTRIES)), sorted(set(AD.KIND_OPS) - set(AD_REGISTRIES)))
chk("every ai_data_tools.KIND_OPS pair compiles: none is silently dropped",
    not _ad_dropped(AD.KIND_OPS), _ad_dropped(AD.KIND_OPS))
_bad = dict(AD.KIND_OPS, text=dict(AD.KIND_OPS["text"], probe="t2148_not_an_operator"))
chk("control run: a KIND_OPS pair nothing compiles is DETECTED", bool(_ad_dropped(_bad)))

# a coverage test that cannot go red is measuring silence. A dummy operator is
# injected into the parsed UI table exactly as adding one to utils.js would, and
# claims 1 and 2 must both notice.
_dummy = "t1173_dummy_operator"
UI_OPS.setdefault("text", []).append(_dummy)
_saw_unreachable = FO.canonical_op(UI_BACKEND.get(_dummy, _dummy)) not in set(FS._OPS_TEXT)
_saw_unnamed = not _known(_dummy)
chk("control run: an operator the backend does not know is DETECTED",
    _saw_unreachable and _saw_unnamed,
    "unreachable=%s unnamed=%s" % (_saw_unreachable, _saw_unnamed))
UI_OPS["text"].remove(_dummy)


print()
print("%d passed, %d failed" % (PASS, FAIL))
sys.exit(1 if FAIL else 0)
