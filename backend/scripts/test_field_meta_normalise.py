#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""_norm_field_meta_entry: the SHAPE of what it returns (T1574 p3).

`backend/scripts/test_field_meta.py` (108 assertions, green) is a net over the
RULES this overlay expresses -- opaque role slots, permissions, the envelope.
It is not a net over the normaliser's output shape, and measuring said so: of
the 18 keys the normaliser handles, ELEVEN are not mentioned in that file even
once (addLinkedFormId, addRoles, allowAddLinked, allowAddOptions, defaultValue,
displayAsUrl, displayFieldId, linkFilter, location, render_mode, webhookSilent).
A split of this function could have lost any of their rules and stayed green.

That matters more here than in most modules: `permissions.py` builds roleAccess
and editRoles out of this dict, so a change to the shape of the result is a
change to permissions -- and the failure is silent, because a dropped rule
simply lets a value through or discards one, and nothing raises.

So this file asserts the OUTPUT, key by key, for the eleven with no cover, plus
the two properties the T1574 split rests on:

  * the rules are INDEPENDENT -- the order of _ENTRY_RULES does not change any
    answer. The one real ordering dependency (addLinkedFormId needs
    allowAddLinked already decided) lives INSIDE one rule, and is asserted here
    as behaviour so that splitting it into two would fail rather than pass.
  * every key any rule touches is NAMED by a test. Derived from the source, not
    from a list typed here: a nineteenth property added tomorrow fails this on
    the day it is written, which is exactly what did not happen for the eleven.

Pure stdlib, no database, no tenant files: the normaliser takes a dict and the
one thing it consults (ROLE_POOL) is a module constant. Same verdict with and
without an environment (T1203).

  python3 backend/scripts/test_field_meta_normalise.py
"""
import itertools, os, random, re, sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)

PASS, FAIL = 0, []


def check(label, cond, detail=None):
    global PASS
    if cond:
        PASS += 1
    else:
        FAIL.append(label + ("" if detail is None else f"  [{detail}]"))


from backend import field_meta_schema as FMS
from backend.field_meta_schema import _norm_field_meta_entry as N

# Every assertion below names the key it is about in NAMED_KEYS, which the
# coverage check at the bottom compares against the source. Keep them together.
NAMED_KEYS = set()


def norm(**entry):
    NAMED_KEYS.update(entry)
    return N(dict(entry))


# ── displayAsUrl (T175): boolean-only, dropped when falsy ──
check("displayAsUrl: True survives as True", norm(displayAsUrl=True) == {"displayAsUrl": True})
for falsy in (False, 0, "", None, []):
    got = norm(displayAsUrl=falsy)
    check(f"displayAsUrl: {falsy!r} is dropped (absence == plain text)", got is None, got)
check("displayAsUrl: a truthy NON-bool is normalised to True, not kept verbatim",
      norm(displayAsUrl="yes") == {"displayAsUrl": True}, norm(displayAsUrl="yes"))
# Pinned because it reads backwards and is the rule as written: the test is
# TRUTHINESS, so the STRING "false" turns the flag ON. Anyone tightening this to
# `is True` would be changing behaviour, not tidying -- which is a decision, and
# this assertion is where it has to be made deliberately.
check('displayAsUrl: the string "false" is TRUTHY and switches the flag ON',
      norm(displayAsUrl="false") == {"displayAsUrl": True}, norm(displayAsUrl="false"))

# ── displayFieldId (T22): a rename-safe field key, stripped; anything else dropped ──
check("displayFieldId: a valid key is kept, stripped",
      norm(displayFieldId="  field_12  ") == {"displayFieldId": "field_12"})
for bad in ("field_x", "12", "", "   ", 12, None, ["field_12"]):
    got = norm(displayFieldId=bad)
    check(f"displayFieldId: {bad!r} is dropped (resolution falls back to primary)", got is None, got)

# ── location (T829): True only ──
check("location: True survives", norm(location=True) == {"location": True})
for bad in ("true", 1, "yes", False, None):
    got = norm(location=bad)
    check(f"location: {bad!r} is dropped -- only a real True marks the virtual type", got is None, got)

# ── checklist (T701): True only, never beside location ──
check("checklist: True survives", norm(checklist=True) == {"checklist": True})
for bad in ("true", 1, "yes", False, None):
    got = norm(checklist=bad)
    check(f"checklist: {bad!r} is dropped", got is None, got)
check("checklist: location wins", norm(checklist=True, location=True) == {"location": True})

check("maxFileMb / maxTotalMb: whole positive MB survive", norm(maxFileMb=5.0, maxTotalMb=20) == {"maxFileMb": 5, "maxTotalMb": 20})
check("maxFileMb / maxTotalMb: zero, text and booleans are dropped", norm(maxFileMb=0, maxTotalMb="5") is None and norm(maxFileMb=True) is None)
check("checklist: only a long text can carry it", FMS.KEY_FIELD_TYPES["checklist"] == ("long_text",))

# ── progress bar look (T2264): #rrggbb stops, a max > 0 ──
check("progress: hex stops and a positive max survive",
      norm(progressStart="#ef4444", progressEnd="#22c55e", progressMax=100)
      == {"progressStart": "#ef4444", "progressEnd": "#22c55e", "progressMax": 100})
for bad in ("red", "#fff", "", None, 5):
    got = norm(progressStart=bad)
    check(f"progress: start {bad!r} is dropped (absence == the default ramp)", got is None, got)
for bad in (0, -5, "100", True, None):
    got = norm(progressMax=bad)
    check(f"progress: max {bad!r} is dropped (absence == 100)", got is None, got)
got = norm(progressEnd="#22c55e", progressMax=0)
check("progress: a bad max does not take a good stop with it", got == {"progressEnd": "#22c55e"}, got)

# ── render_mode (T159): a two-word vocabulary; everything else is auto ──
for good in ("markdown", "html"):
    check(f"render_mode: {good!r} survives", norm(render_mode=good) == {"render_mode": good})
for bad in ("auto", "MARKDOWN", "md", "", None, True):
    got = norm(render_mode=bad)
    check(f"render_mode: {bad!r} is dropped (absence == the auto heuristic)", got is None, got)

# ── webhookSilent: True only ──
check("webhookSilent: True survives", norm(webhookSilent=True) == {"webhookSilent": True})
for bad in ("true", 1, False, None):
    check(f"webhookSilent: {bad!r} is dropped (absence == open in a new tab)",
          norm(webhookSilent=bad) is None)

# ── allowAddOptions / allowAddLinked (T101): True only ──
for key in ("allowAddOptions", "allowAddLinked"):
    check(f"{key}: True survives", norm(**{key: True}) == {key: True})
    for bad in (1, "true", False, None):
        check(f"{key}: {bad!r} is dropped (absence == no inline add)",
              norm(**{key: bad}) is None)

# ── uniqueLoose (T2077): True only, independent of `unique` ──
check("uniqueLoose: True survives on its own", norm(uniqueLoose=True) == {"uniqueLoose": True})
check("uniqueLoose: kept beside unique",
      norm(unique=True, uniqueLoose=True) == {"unique": True, "uniqueLoose": True})
for bad in (1, "true", False, None):
    check(f"uniqueLoose: {bad!r} is dropped (absence == exact compare only)",
          norm(uniqueLoose=bad) is None)

# ── addLinkedFormId: only meaningful while +New is on -- the ONE ordering rule ──
check("addLinkedFormId: kept, stripped, when allowAddLinked survived",
      norm(allowAddLinked=True, addLinkedFormId="  f_1  ")
      == {"allowAddLinked": True, "addLinkedFormId": "f_1"})
check("addLinkedFormId: DROPPED when +New is off -- a form id nothing can open",
      norm(addLinkedFormId="f_1") is None, norm(addLinkedFormId="f_1"))
check("addLinkedFormId: dropped when +New was given a value that does not survive",
      norm(allowAddLinked="true", addLinkedFormId="f_1") is None)
for bad in ("", "   ", 7, None):
    check(f"addLinkedFormId: {bad!r} is dropped even with +New on",
          norm(allowAddLinked=True, addLinkedFormId=bad) == {"allowAddLinked": True})

# ── addRoles (T101-S2): pool membership, canonical order, empty == absent ──
check("addRoles: unknown slots are dropped and the rest put in pool order",
      norm(addRoles=["role3", "nope", "owner", "role3"])
      == {"addRoles": ["owner", "role3"]}, norm(addRoles=["role3", "nope", "owner"]))
for empty in ([], ["nope"], "owner", None, {}):
    got = norm(addRoles=empty)
    check(f"addRoles: {empty!r} is dropped (empty == everyone may add)", got is None, got)

# ── linkFilter (T101): kept only when it carries at least one condition ──
tree = {"logicalOperator": "and", "conditions": [{"field": "field_1", "op": "eq"}]}
check("linkFilter: a tree with conditions is kept VERBATIM (unknown sub-keys pass through)",
      norm(linkFilter=tree) == {"linkFilter": tree})
for empty in ({"conditions": []}, {"logicalOperator": "and"}, {}, [], None, "x"):
    got = norm(linkFilter=empty)
    check(f"linkFilter: {empty!r} is dropped (absence == no filter)", got is None, got)

# ── defaultValue (T52): one shape per kind, and zero/empty means no default ──
DV_KEEP = [
    ({"kind": "long_text", "value": "hi"}, {"kind": "long_text", "value": "hi"}),
    ({"kind": "rich_text", "value": "<p>x</p>"}, {"kind": "rich_text", "value": "<p>x</p>"}),
    ({"kind": "rating", "value": 3.7}, {"kind": "rating", "value": 3}),
    ({"kind": "duration", "value": 1.5}, {"kind": "duration", "value": 1.5}),
    ({"kind": "date", "value": "  2026-01-01  "}, {"kind": "date", "value": "2026-01-01"}),
    ({"kind": "link_row", "value": [1, "2", 3.9, True]}, {"kind": "link_row", "value": [1, 3]}),
]
for given, want in DV_KEEP:
    got = norm(defaultValue=given)
    check(f"defaultValue {given['kind']}: normalised, not passed through",
          got == {"defaultValue": want}, got)
DV_DROP = [{"kind": "long_text", "value": "   "}, {"kind": "rating", "value": 0},
           {"kind": "rating", "value": True}, {"kind": "duration", "value": 0},
           {"kind": "date", "value": ""}, {"kind": "link_row", "value": []},
           {"kind": "link_row", "value": [True]}, {"kind": "number", "value": 5},
           {"value": 5}, "long_text", None, []]
for given in DV_DROP:
    got = norm(defaultValue=given)
    check(f"defaultValue {given!r}: dropped (empty/zero/unknown kind == no default)",
          got is None, got)

# ── forward compat: an unknown key is kept verbatim, and alone keeps the entry ──
check("an unknown key is kept verbatim (additive overlay, forward compat)",
      N({"somethingNew": {"a": 1}}) == {"somethingNew": {"a": 1}})
check("an entry that normalises to nothing becomes None, not {}",
      N({"render_mode": "auto"}) is None)
for not_a_dict in (None, [], "x", 7, True):
    check(f"a non-dict entry ({not_a_dict!r}) is None", N(not_a_dict) is None)

# ── the split's own two properties ──
CORPUS = [dict(z) for z in itertools.chain(
    ({"roleAccess": ["role3", "owner"], "editRoles": ["nope"], "displayLabel": "  A  "}.items(),),
    ({"allowAddLinked": True, "addLinkedFormId": " f ", "addRoles": ["owner"]}.items(),),
    ({"ai_fill": {"enabled": True, "model": "OPUS", "prompt": " p "}, "maxFiles": 2.9}.items(),),
    ({"selectStyle": {"options": [{"value": " a ", "color": " red "}, {"value": "a"}],
                      "fallback": "a"}, "range": {"min": 1, "max": "x"}}.items(),),
    ({"defaultValue": {"kind": "rating", "value": 4}, "location": True,
      "render_mode": "html", "webhookSilent": True}.items(),),
)]
BASE = [N(dict(c)) for c in CORPUS]
check("the corpus for the independence check is not vacuous",
      len(CORPUS) == 5 and all(b for b in BASE), BASE)

_orig = FMS._ENTRY_RULES
try:
    rnd = random.Random(1574)
    same = True
    for _ in range(25):
        shuffled = list(_orig)
        rnd.shuffle(shuffled)
        FMS._ENTRY_RULES = tuple(shuffled)
        if [N(dict(c)) for c in CORPUS] != BASE:
            same = False
            break
finally:
    FMS._ENTRY_RULES = _orig
check("the rules are INDEPENDENT: 25 shuffles of _ENTRY_RULES change no answer -- "
      "the list is ordered for reading, not for correctness", same)
check("...and there is more than one rule to shuffle", len(_orig) > 1, len(_orig))

# ── transitions (T1756): the allowed stage MOVES, as a flat {role, from, to} list ──
# The rule these assertions defend: an ABSENT key means "no workflow, anything
# goes", so an empty or unusable list must come out ABSENT rather than as an
# empty list. The two read almost the same in a config file and mean opposite
# things at the write boundary -- an empty list stored would say "nobody may ever
# move this record", which is not what a designer means by deleting their last rule.
_T_OK = [{"role": "*", "from": "Nowe", "to": "W toku"}]
check("transitions: a well-formed rule survives whole",
      norm(transitions=_T_OK) == {"transitions": [{"role": "*", "from": "Nowe", "to": "W toku"}]},
      norm(transitions=_T_OK))
check("transitions: role and from DEFAULT to '*' when absent",
      norm(transitions=[{"to": "Done"}]) == {"transitions": [{"role": "*", "from": "*", "to": "Done"}]},
      norm(transitions=[{"to": "Done"}]))
check("transitions: option titles are stripped (they are free text, not clamped)",
      norm(transitions=[{"role": "role1", "from": "  Nowe ", "to": " W toku "}])
      == {"transitions": [{"role": "role1", "from": "Nowe", "to": "W toku"}]},
      norm(transitions=[{"role": "role1", "from": "  Nowe ", "to": " W toku "}]))
check("transitions: a rule with no destination is not a rule and is dropped",
      norm(transitions=[{"role": "*", "from": "Nowe", "to": "   "}]) is None)
check("transitions: a role outside the pool is dropped -- it would gate nothing, silently",
      norm(transitions=[{"role": "nosuchrole", "from": "*", "to": "Done"}]) is None)
# The two reserved tokens (T1756). They are the coordinator's decision made
# visible: a bot has no role, and a create has no `from`, so both get a NAME in
# the rules list instead of a hidden switch. Asserting them here is what stops a
# later tightening of the role clamp from silently deleting every bot rule on disk.
check("transitions: the 'automation' pseudo-role survives the pool clamp",
      norm(transitions=[{"role": "automation", "from": "*", "to": "Done"}])
      == {"transitions": [{"role": "automation", "from": "*", "to": "Done"}]},
      norm(transitions=[{"role": "automation", "from": "*", "to": "Done"}]))
check("transitions: the '__create__' pseudo-stage is kept as an ordinary from-value",
      norm(transitions=[{"role": "*", "from": "__create__", "to": "Nowe"}])
      == {"transitions": [{"role": "*", "from": "__create__", "to": "Nowe"}]})
check("transitions: 'automation' is NOT a role a user can hold (it stays out of the pool)",
      "automation" not in FMS._POOL, sorted(FMS._POOL)[:5])
check("transitions: duplicates collapse, first occurrence kept",
      norm(transitions=[{"role": "*", "from": "A", "to": "B"}, {"role": "*", "from": "A", "to": "B"}])
      == {"transitions": [{"role": "*", "from": "A", "to": "B"}]})
for bad in ([], "", None, {}, 0, [{}], [None], ["x"]):
    got = norm(transitions=bad)
    check(f"transitions: {bad!r} comes out ABSENT, never as an empty list", got is None, got)
check("transitions: a usable rule survives alongside an unusable one",
      norm(transitions=[{"to": ""}, {"role": "*", "from": "*", "to": "Done"}])
      == {"transitions": [{"role": "*", "from": "*", "to": "Done"}]},
      norm(transitions=[{"to": ""}, {"role": "*", "from": "*", "to": "Done"}]))

# ── coverage: no key may be handled without a test naming it ──
SRC = open(os.path.join(ROOT, "backend/field_meta_schema.py"), encoding="utf-8").read()
i = SRC.index("def _rule_")
j = SRC.index("_ENTRY_RULES = (")
RULES_SRC = SRC[i:j]
handled = set(re.findall(r'out\.(?:get|pop)\(\s*["\'](\w+)["\']', RULES_SRC))
handled |= set(re.findall(r'out\[\s*["\'](\w+)["\']\s*\]', RULES_SRC))
handled |= set(re.findall(r'for _?\w+ in \(([^)]*)\):', RULES_SRC) and
               re.findall(r'"(\w+)"', ' '.join(re.findall(r'for _?\w+ in \(([^)]*)\):', RULES_SRC))))
check("the source scan found the rules at all (an empty set would make this vacuous)",
      len(handled) >= 15, sorted(handled))
NET = open(os.path.join(ROOT, "backend/scripts/test_field_meta.py"), encoding="utf-8").read()
uncovered = sorted(k for k in handled if k not in NAMED_KEYS and f'"{k}"' not in NET and f"'{k}'" not in NET)
check("every property a rule touches is named by a test -- here or in "
      "test_field_meta.py; a new one fails this the day it is written",
      not uncovered, uncovered)
# T2116: KNOWN_ENTRY_KEYS is what an AI proposal may name -- it must be exactly
# what the rules handle, or field_meta.save refuses a real key / admits a dead one.
check("KNOWN_ENTRY_KEYS == the keys the rules touch (field_meta.save vocabulary)",
      set(FMS.KNOWN_ENTRY_KEYS) == handled,
      {"missing": sorted(handled - set(FMS.KNOWN_ENTRY_KEYS)),
       "extra": sorted(set(FMS.KNOWN_ENTRY_KEYS) - handled)})
check("KEY_FIELD_TYPES names only known keys",
      set(FMS.KEY_FIELD_TYPES) <= set(FMS.KNOWN_ENTRY_KEYS),
      sorted(set(FMS.KEY_FIELD_TYPES) - set(FMS.KNOWN_ENTRY_KEYS)))
check("merge_entry_patch: None removes, a value replaces, the rest stays",
      FMS.merge_entry_patch({"location": True, "displayLabel": "A"}, {"location": None, "required": True})
      == {"displayLabel": "A", "required": True})

print(f"{PASS} passed, {len(FAIL)} failed")
for f in FAIL:
    print("FAIL: " + f)
sys.exit(1 if FAIL else 0)
