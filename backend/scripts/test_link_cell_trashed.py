#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_link_cell_trashed.py -- T1156.

WHAT WAS WRONG. A link junction row SURVIVES the delete of the row it points at
-- that is what makes Restore work. The reader walked the junction alone, so a
deleted record came back as an ordinary chip: labelled from the target table,
counted by every badge, indistinguishable from a live one. Measured on northwind:
458 of ~137k link references pointed at trashed rows, and 414 of those had NO
core_trashentry -- Baserow's cleanup keys off that table, so it was never going
to remove them and the UI could never restore them. Those chips lied
permanently, not for the three-day trash window.

WHY THE WRITE IS *NOT* TOUCHED, THOUGH IT LOOKS LIKE IT SHOULD BE. Filtering the
read alone means the grid PATCHes a link cell with a list that no longer contains
the trashed ids, so the write drops those links. The obvious repair -- merge the
hidden ids back into the payload -- was implemented and MEASURED, and Baserow
refuses it:

    PATCH {"<link field>": [<id of a trashed row>]}  ->  422
    {"detail":{"<field>":{"code":"linked_not_found","params":{"ids":"25"}}}}

So a link to a trashed row is not something Baserow's API will accept from a
client at all; the merge turned every edit of a cell with hidden links into a
500 (measured live: 83 ids, 67 of them trashed -> Baserow 500 -> panel 502).
Preserving those links would mean writing Baserow's junction table behind its
back, which is a different decision and not this ticket's. The assertion below
pins the constraint so the next person does not re-implement the merge.

Pure stdlib. Self-skips when the import chain is unavailable, never red.

    python3 backend/scripts/test_link_cell_trashed.py
"""

import os
import sys

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from backend.scripts.skip_policy import skip_import  # noqa: E402  -- T1507

try:
    from backend import router_baserow_write as W
    from backend import router_baserow as R
except Exception as exc:                                  # pragma: no cover
    # T1507: one skip policy for the whole suite. A blanket skip here answered
    # "nothing to see" in green when the module was simply broken -- and
    # edablo-build-ok read that as a pass after every deploy.
    skip_import("test_link_cell_trashed", exc)

PASS, FAIL = [], []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + (("  [" + str(detail) + "]") if detail else ""))


# --- read side: the query must join the target table and exclude trashed ------
import inspect
src = inspect.getsource(R.get_table_data) if hasattr(R, "get_table_data") else inspect.getsource(R)
_joined = "ch.trashed = false" in src and 'database_table_{rtid}" ch' in src
check("the link-cell read joins the target table and drops trashed rows",
      _joined, "" if _joined else "no trashed-join in the link_fields query")

# --- write side: the constraint that rules the merge out ----------------------
# Not a live call (this suite is offline); the fact is pinned as a named
# expectation so a future reader meets it before writing code against it.
BASEROW_REJECTS_TRASHED_LINK = ("linked_not_found", 422)
_no_merge = not hasattr(W, "_merge_hidden_links") and not hasattr(W, "_hidden_link_ids")
check("the write path does NOT try to merge hidden ids back in", _no_merge,
      "" if _no_merge else
      "a merge helper is back -- see the module docstring: Baserow answers %s %s"
      % BASEROW_REJECTS_TRASHED_LINK)

print("\n%d passed, %d failed" % (len(PASS), len(FAIL)))
raise SystemExit(1 if FAIL else 0)
