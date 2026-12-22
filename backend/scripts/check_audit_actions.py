#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T1773 -- every audit action the backend writes is in the registry, and every
action a person can SEE has a word for it.

WHY THIS EXISTS AS ITS OWN GATE. test_audit_stream.py already refused an
unclassified action, but it ran in CI -- so the author learned about it from a
branch-wide red twenty minutes later, on the job that blocks everybody (rule 24).
It happened twice on 2026-09-19: `transition_denied` in the morning, and
`automation_email` in the evening with a LEARNINGS entry about the morning
already in the repo. The note is read while hunting a red build; it is needed
while writing the call. So this runs from edablo-lint, on any file that contains
log_change, in well under a second.

It checks three things, and they fail for different reasons:
  1. every literal action at a call site is in audit.AUDIT_ACTIONS;
  2. no call site computes its action -- a computed action cannot be classified
     by reading the source, so it cannot be allowed to reach the stream
     unexamined either;
  3. the registry has not drifted into fiction (an entry nothing writes), and
     every ROW action has an i18n label, because a badge falling back to the raw
     key is how `transition_denied` would have appeared to a user.

Usage: check_audit_actions.py [--root DIR]      (exit 1 on any failure)
"""
import argparse
import ast
import json
import os
import pathlib
import sys

ap = argparse.ArgumentParser()
ap.add_argument('--root', default=None)
args = ap.parse_args()

ROOT = pathlib.Path(args.root).resolve() if args.root else pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

# Strict here and NOWHERE ELSE: this process is the one that should die on an
# unregistered action. The serving path stays fail-open (see audit._STRICT).
os.environ['AUDIT_STRICT'] = '1'

from backend.audit import AUDIT_ACTIONS, AUDIT_WRITER_FUNCS   # noqa: E402

FAIL = []


def bad(msg):
    FAIL.append(msg)


# T1788: `log_auth` is a WRITER too. It exists because at sign-in time there is no
# `current` to derive the actor from -- and on a FAILED attempt there never will be --
# so the five call sites would otherwise each hand-build the same stand-in dict, which
# is five chances for one of them to record None instead of the login.
# ⚠ THIS DOES NOT WEAKEN RULE 2. The literal still has to stand at the real call site;
# adding the wrapper's name is what makes those literals visible to this scan again.
# The single exemption below is narrow by construction: inside the BODY of a recognised
# writer, forwarding that function's own PARAMETER is not a computed action -- it is
# what a wrapper is. Anything else computed still fails, wrapper or not.
WRITERS = AUDIT_WRITER_FUNCS      # jedno zrodlo: backend/audit.py


def _forwarded_param(node, fndef):
    """True when the call's first argument is a plain parameter of the enclosing
    function -- i.e. a wrapper passing its own action through."""
    first = node.args[0]
    if not isinstance(first, ast.Name) or fndef is None:
        return False
    a = fndef.args
    names = [p.arg for p in (a.posonlyargs + a.args + a.kwonlyargs)]
    return first.id in names


written, dynamic = set(), []
for path in sorted((ROOT / 'backend').rglob('*.py')):
    if 'scripts/' in str(path):
        continue
    try:
        tree = ast.parse(path.read_text(encoding='utf-8'))
    except SyntaxError:
        continue
    # map every call to the function whose body it sits in, so the wrapper
    # exemption above can ask "is this forwarding its own parameter"
    _owner = {}
    for fndef in ast.walk(tree):
        if isinstance(fndef, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for sub in ast.walk(fndef):
                _owner.setdefault(id(sub), fndef)
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not node.args:
            continue
        fn = node.func
        name = fn.attr if isinstance(fn, ast.Attribute) else getattr(fn, 'id', None)
        if name not in WRITERS:
            continue
        first = node.args[0]
        if isinstance(first, ast.Constant) and isinstance(first.value, str):
            written.add(first.value)
        elif _forwarded_param(node, _owner.get(id(node))) and \
                (_owner.get(id(node)).name in WRITERS):
            pass          # a wrapper handing its own parameter on -- see WRITERS
        else:
            dynamic.append(f'{path.relative_to(ROOT)}:{node.lineno}')

if len(written) < 10:
    bad(f'the scan found only {len(written)} audit writers -- it is not reading the '
        f'backend any more, which would make every check below pass for free')

for d in dynamic:
    bad(f'{d}: the action is computed, so it cannot be classified from the source')

for a in sorted(written - set(AUDIT_ACTIONS)):
    bad(f'unregistered audit action {a!r} -- add it to AUDIT_ACTIONS in '
        f'backend/audit.py with rows=True (a change to one row) or rows=False '
        f'(an admin act), and a label')

for a in sorted(set(AUDIT_ACTIONS) - written):
    bad(f'registry entry {a!r} is written by nothing -- remove it, or the registry '
        f'starts describing a system that no longer exists')

# A row action reaches a BADGE, and the badge falls back to the raw key.
i18n = ROOT / 'frontend' / 'src' / 'i18n' / 'locales' / 'en' / 'common.json'
if i18n.exists():
    labels = json.loads(i18n.read_text(encoding='utf-8')).get('history', {}).get('action', {})
    for a, meta in sorted(AUDIT_ACTIONS.items()):
        if meta['rows'] and a not in labels:
            bad(f'row action {a!r} has no history.action.{a} in {i18n.relative_to(ROOT)} -- '
                f'the badge would render the raw key at a user')

# The badge is the last place a key can escape as a key. It used to resolve a
# label ONLY for the three actions in its COLOUR map -- a colour map is not a
# vocabulary -- and pass everything else through raw; that is how `restore`
# reached users as the word "restore". Asserted on the source because the
# alternative is trusting that nobody re-adds the shortcut.
badge = ROOT / 'frontend' / 'src' / 'widgets' / 'recordWidgets' / 'HistoryWidget.jsx'
if badge.exists():
    b = badge.read_text(encoding='utf-8')
    if "t('history.action.' + action" not in b:
        bad(f'{badge.relative_to(ROOT)}: ActionBadge no longer resolves its label '
            f'through i18n by the action key')
    if 'defaultValue' not in b:
        bad(f'{badge.relative_to(ROOT)}: ActionBadge has no humanising fallback, so an '
            f'untranslated action would render as a raw key')

if FAIL:
    print('check_audit_actions: FAILED')
    for f in FAIL:
        print('  ' + f)
    sys.exit(1)
print(f'check_audit_actions: OK ({len(written)} action(s) written, '
      f'{len(AUDIT_ACTIONS)} registered, whole tree)')
