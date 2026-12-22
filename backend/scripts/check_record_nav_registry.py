#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/check_record_nav_registry.py -- T1141 S6.
#
# ONE OF FOUR, AND THE FAMILY HAS A GATE NOW: this file pins the record rail's
# own pair; the CLASS -- a rail offering a chapter its editor cannot render -- is
# checked by frontend/scripts/test_chapter_dispatch.cjs, which derives both sides
# from the registries instead of naming pairs. Kept rather than absorbed because
# it also checks that the linked branch offers BOTH gates (T1599).
#
# Every mountable record widget type must have an EXPLICIT entry in
# REC_NAV_AVAILABLE (frontend/src/components/recordDesigner/constants.js).
#
# Why this needs a gate rather than care. recNavAvailable() falls back to
# `REC_NAV_AVAILABLE[widget.type] ?? ['display']`, so a type nobody added simply
# gets Display and no gates -- no error, no warning, nothing in the console. That
# is how `comments` spent its whole life without Access or Visible: not decided
# against, just never listed. An absent key is indistinguishable from a
# deliberate minimum, which means the omission cannot be found by reading either
# file alone.
#
# T1262 -- SECOND CHECK, because the first one was true and insufficient. For the
# `linked` type recNavAvailable does NOT read the map: it builds its own shared
# list and appends the per-view sections. So `linked` could hold a complete entry
# in REC_NAV_AVAILABLE (it did, `visible_when` included) while the function
# handed the rail a list without it -- the gate was authored, stored, evaluated
# at runtime, and unreachable, because the only door to it was greyed. Checking
# the registry alone cannot see that; this checks the branch that overrides it.
#
# The authoritative set is RECORD_WIDGET_TYPES in backend/recordlayout_schema.py,
# which is Python and needs no parsing tricks; only the JS side is scraped, and
# only for its top-level keys.
#
# A type that genuinely should offer nothing but Display is still fine -- list it
# explicitly as ['display']. The point is that the decision is written down.
import os
import re
import sys

import gate_root   # T1561
ROOT = gate_root.root_from_argv(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
CONSTANTS = os.path.join(ROOT, "frontend", "src", "components", "recordDesigner", "constants.js")
SCHEMA = os.path.join(ROOT, "backend", "recordlayout_schema.py")

# `section` is a CONTAINER, not a member of RECORD_WIDGET_TYPES -- it is in
# REC_NAV_AVAILABLE because SectionInspector reads the same table. Extra keys are
# therefore fine; only MISSING ones are a violation.


def widget_types():
    src = open(SCHEMA, encoding="utf-8").read()
    m = re.search(r"RECORD_WIDGET_TYPES\s*=\s*\{(.*?)\}", src, re.S)
    if not m:
        print("check_record_nav_registry: cannot find RECORD_WIDGET_TYPES in %s" % SCHEMA)
        sys.exit(2)
    return set(re.findall(r'"([a-z_]+)"', m.group(1)))


def nav_keys():
    src = open(CONSTANTS, encoding="utf-8").read()
    m = re.search(r"REC_NAV_AVAILABLE\s*=\s*\{(.*?)\n\};", src, re.S)
    if not m:
        print("check_record_nav_registry: cannot find REC_NAV_AVAILABLE in %s" % CONSTANTS)
        sys.exit(2)
    body = m.group(1)
    # Top-level keys only: `  name:` at exactly two spaces of indent. Nested
    # array contents are indented further or sit inline, so they cannot match.
    return set(re.findall(r"^  ([a-z_]+)\s*:", body, re.M))


NAV_AVAIL = os.path.join(ROOT, "frontend", "src", "components", "recordDesigner",
                         "navAvailability.js")

# Both gate ids must survive the hand-built list in the `linked` branch. Matched
# on the return that appends ...perView -- the one line in the file that decides
# what a linked widget offers.
GATE_IDS = ("visibility", "visible_when")


def linked_branch_gates():
    src = open(NAV_AVAIL, encoding="utf-8").read()
    m = re.search(r"return \[([^\]]*?\.\.\.perView[^\]]*)\]", src, re.S)
    if not m:
        print("check_record_nav_registry: cannot find the linked-branch return in %s "
              "-- if the branch was rewritten, re-point this check at it rather "
              "than deleting it: an unreachable gate is what it exists to catch."
              % NAV_AVAIL)
        sys.exit(2)
    return m.group(1)


def main():
    lost = [g for g in GATE_IDS if ("'%s'" % g) not in linked_branch_gates()]
    if lost:
        for g in lost:
            print("recNavAvailable's `linked` branch does not offer %r. That branch "
                  "ignores REC_NAV_AVAILABLE, so a complete entry there proves "
                  "nothing: the chapter is stored and evaluated but the rail greys "
                  "the only way in." % g)
        print("check_record_nav_registry: %d violation(s)" % len(lost))
        return 1
    missing = sorted(widget_types() - nav_keys())
    if missing:
        for t in missing:
            print("REC_NAV_AVAILABLE has no entry for record widget type %r "
                  "-- it silently falls back to ['display'], so the widget "
                  "offers no Access and no Visible. Add an explicit list "
                  "(['display'] is a valid answer)." % t)
        print("check_record_nav_registry: %d violation(s)" % len(missing))
        return 1
    print("check_record_nav_registry: OK (%d record widget type(s) all listed, "
          "linked branch offers both gates)" % len(widget_types()) + gate_root.tag(ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
