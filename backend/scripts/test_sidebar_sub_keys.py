#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Cross-language sync gate: a per-entry nav flag has to be declared TWICE or it
vanishes without a word.

Two places build an EXPLICIT object for a sidebar sub-entry, and both are
whitelists:

  frontend/src/components/sidebarDraft.js  -> normSub()      (client draft model)
  backend/router_menu.py                   -> the `_subs.append({...})` projection

A key present in one and missing in the other is not a crash and not a warning.
The nav editor saves it (the save path filters only TOP-LEVEL keys, so the disk
keeps it), and then:
  * missing from normSub  -> the editor forgets the flag on the NEXT load, so it
    looks like the save did not work;
  * missing from the projection -> the flag is on disk, the editor shows it, and
    the rendering client never receives it -- the setting exists and does nothing.
That second shape is the one this repo keeps meeting: a control that saves into a
place nobody reads (T1463, T1141 S10, T1094). This gate is the cheap version of
noticing it.

Deliberately ONE-DIRECTIONAL on the shared keys: the projection may carry MORE
than the client model (it adds nothing today, but a server-computed field is a
legitimate thing), while every key the client model declares must survive the
wire. The asymmetry is the point -- the client model is what the editor writes.

Run: python3 backend/scripts/test_sidebar_sub_keys.py
"""
import os
import re
import sys

_REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_pass = 0
_fail = 0


def ok(label, cond, extra=''):
    global _pass, _fail
    if cond:
        _pass += 1
        print('PASS  ' + label)
    else:
        _fail += 1
        print('FAIL  ' + label + ('  => ' + str(extra)[:300] if extra != '' else ''))


draft = open(os.path.join(_REPO, 'frontend', 'src', 'components', 'sidebarDraft.js'),
             encoding='utf-8').read()
menu = open(os.path.join(_REPO, 'backend', 'router_menu.py'), encoding='utf-8').read()

# normSub's object literal, read from the source that defines it.
m = re.search(r'export const normSub = \(b\) => \(\{(.*?)\n\}\)', draft, re.S)
ok('normSub was located in sidebarDraft.js', bool(m),
   'the client model was renamed or reshaped -- this gate cannot see it any more')
client = set(re.findall(r'^\s*([A-Za-z_][\w]*)\s*:', m.group(1), re.M)) if m else set()
ok('...and it declares a real key set (%d)' % len(client), len(client) >= 6, sorted(client))

# The projection: the `_subs.append({ ... })` block.
m2 = re.search(r'_subs\.append\(\{(.*?)\n\s*\}\)', menu, re.S)
ok('the /api/config/menu sub projection was located', bool(m2),
   'the projection was renamed or reshaped -- this gate cannot see it any more')
server = set(re.findall(r'^\s*"([A-Za-z_][\w]*)"\s*:', m2.group(1), re.M)) if m2 else set()
ok('...and it declares a real key set (%d)' % len(server), len(server) >= 6, sorted(server))

# `color` lives on SECTIONS in the client model and on both in the projection;
# nothing the client writes per SUB may be missing from the wire.
missing = sorted(client - server)
ok('every key the editor can write on an entry survives the wire',
   not missing,
   'declared in normSub and dropped by router_menu: ' + ', '.join(missing)
   + ' -- the editor would save it and the rendering client would never see it')

# The flag this gate was written for, named so a rename cannot quietly pass.
for side, keys in (('client model', client), ('menu projection', server)):
    ok('thumbBar is declared in the ' + side, 'thumbBar' in keys, sorted(keys))

print('\n%d passed, %d failed' % (_pass, _fail))
sys.exit(1 if _fail else 0)
