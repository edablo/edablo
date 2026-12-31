# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/automation_watch.py -- T2728: does a switched-on automation start from the rows of a table?
#
# Baserow sends ONE event for a batch, so an automation runs once for all of its rows, and a
# step that takes a value of the trigger row reads the first one only: the other rows are left
# out and nobody is told. Whoever turns single edits into a batch asks here first.
#
# Row by row is no cure for the edits that were always sent together (paste, bulk edit,
# buttons), so those do not ask here: Baserow takes at most 10 runs of an automation in 5 s,
# unfinished ones included, drops the rest and after a few refusals switches the automation
# OFF. Measured 2026-12-31: 13 rows one by one = 10 runs. A batch with "Iterate on items" is fine.
#
# Not automation_deps.py: that index reads every step over REST and answers "nothing" when it
# cannot tell, which is right for a warning and wrong here.
from .observability.swallow import swallowed
from .pg import pg_connect
from .scoped_cache import ScopedTTLCache

_TTL = 30.0     # an automation switched on a moment ago may miss this long
_cache = ScopedTTLCache("automation_watch", _TTL, maxsize=2000)     # table id -> bool

# The state is asked of every copy of a workflow (Baserow runs a published copy, not the draft).
_SQL = """
  SELECT EXISTS (
    SELECT 1 FROM automation_automationnode n
      JOIN automation_automationworkflow w ON w.id = n.workflow_id
     WHERE w.state = 'live' AND NOT n.trashed AND n.service_id IN (
       SELECT service_ptr_id FROM integrations_localbaserowrowsupdated WHERE table_id = %(t)s
       UNION ALL SELECT service_ptr_id FROM integrations_localbaserowfieldsupdated WHERE table_id = %(t)s
       UNION ALL SELECT service_ptr_id FROM integrations_localbaserowrowscreated WHERE table_id = %(t)s))"""


def _ask(table_id):
    conn = pg_connect()
    try:
        cur = conn.cursor()
        cur.execute(_SQL, {"t": table_id})
        return bool(cur.fetchone()[0])
    finally:
        conn.close()


def starts_from_rows(table_id):
    """True when a live automation starts from a changed or a new row of this table, and
    also when nobody can tell (that answer is not kept)."""
    tid = int(table_id)
    try:
        return _cache.get_or_load(tid, lambda: _ask(tid))
    except Exception:   # noqa: BLE001 -- row by row is slower, never wrong
        return swallowed("automation_watch.starts_from_rows", True, table_id=tid)
