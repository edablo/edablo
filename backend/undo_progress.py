# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/undo_progress.py -- T2459 (Gemini re-audit, R2-37).
#
# THE MISTAKE THIS MODULE EXISTS FOR. The Undo of a structure restore works in
# two halves that cannot share a transaction: the fields go back through Baserow,
# then the values come back from the snapshot taken before the restore (the
# ANCHOR). The old code moved the fields first and only then looked whether the
# anchor still existed. With the anchor deleted -- any designer could delete it --
# the fields were changed, the values were not, and the Undo button came back as
# if nothing had happened; the next click changed the fields again.
#
# THE RULE NOW:
#   * require_anchor(): no anchor, no Undo, asked before anything moves.
#   * undo_fields() writes down what it is about to do BEFORE the fields move
#     (panel.recovery_restores.undo_state) and that it finished after. If the
#     value half then fails, the Undo can be clicked again and CONTINUES: fields
#     already put back are not touched twice, only refused ones are retried.
#   * On that second click a row edited since the fields went back is left alone
#     (Baserow stamps updated_on), the promise of restore_undo.
#   * refuse_anchor_delete(): a snapshot an Undo depends on is the owner's.
import json

from psycopg2 import sql

from . import sql_ident as _sid
from .observability.swallow import swallow
from .recovery_common import _conn, _ensure_registry

class AnchorGone(ValueError):
    """The pre-restore snapshot is missing; str() is the user-facing reason."""

    def __init__(self):
        super().__init__("The snapshot this Undo needs no longer exists, so the Undo cannot "
                         "run. This click changed nothing.")


HALFWAY = ("The Undo stopped halfway: the fields are back as they were, the values are "
           "not yet. Click Undo again to finish; the fields will not be changed twice.")

# Labels of the snapshots a restore and an Undo take by themselves (restore_undo,
# recovery_restore, schema_restore). A label is never edited after creation.
_OWN_LABELS = ("Before restore · ", "Before table restore · ", "Before workspace restore",
               "Before structure restore", "Before data restore", "Before Undo of restore #")


def _one(query, params, fetch=True):
    c = _conn()
    try:
        with c, c.cursor() as cur:
            _ensure_registry(cur)
            cur.execute(query, params)
            return cur.fetchone() if fetch else None
    finally:
        c.close()


def require_anchor(tenant_id, restore_id):
    """AnchorGone unless the pre-restore snapshot of this restore still exists."""
    r = _one("SELECT 1 FROM panel.recovery_restores r JOIN information_schema.schemata s "
             "ON s.schema_name = r.undo_schema WHERE r.id=%s AND r.tenant_id=%s",
             (restore_id, tenant_id))
    if not r:
        raise AnchorGone()


def read_state(cur, tenant_id, restore_id):
    """What an earlier, unfinished Undo of this restore already did, or None."""
    cur.execute("SELECT undo_state FROM panel.recovery_restores WHERE id=%s AND tenant_id=%s",
                (restore_id, tenant_id))
    r = cur.fetchone()
    st = r[0] if r else None
    if not isinstance(st, dict):
        return None
    for k in ("put_back", "keep_opts"):            # JSON keys are text
        st[k] = {int(f): v for f, v in (st.get(k) or {}).items()}
    return st


def _save(tenant_id, restore_id, state):
    """Store STATE stamped with the database clock (the clock of updated_on)."""
    _one("UPDATE panel.recovery_restores SET undo_state = %s::jsonb || "
         "jsonb_build_object('at', clock_timestamp()::text) WHERE id=%s AND tenant_id=%s",
         (json.dumps(state), restore_id, tenant_id), fetch=False)


def clear_state(cur, tenant_id, restore_id):
    cur.execute("UPDATE panel.recovery_restores SET undo_state=NULL WHERE id=%s AND tenant_id=%s",
                (restore_id, tenant_id))


def drop_edited(cur, state):
    """Take the rows edited since the fields went back out of state['put_back'],
    and count them in the plan. Asked on a CONTINUED Undo only: the field types
    are already back, so the cell comparison of restore_undo is gone."""
    for f in state.get("fields") or []:
        ids = state["put_back"].get(f.get("field_id"))
        if not ids:
            continue
        cur.execute(sql.SQL("SELECT id FROM public.{} WHERE id = ANY(%s) AND "
                            "(updated_on IS NULL OR updated_on <= %s::timestamptz) ORDER BY id")
                    .format(sql.Identifier(_sid.tbl(f["table_id"]))), (list(ids), state["at"]))
        left = [int(r[0]) for r in cur.fetchall()]
        state["put_back"][f["field_id"]] = left
        f["kept_edited"] = int(f.get("kept_edited") or 0) + len(ids) - len(left)
        f["put_back"] = len(left)
    return state


def undo_fields(tenant_id, restore_id, mode, actions):
    """The field half. Returns (fields plan, put_back, refused fields)."""
    from . import schema_restore
    from .restore_undo import plan_before_undo
    actions = list(actions or [])
    require_anchor(tenant_id, restore_id)   # again: the snapshot before this Undo took a while
    c = _conn()
    try:
        with c, c.cursor() as cur:
            _ensure_registry(cur)
            state = read_state(cur, tenant_id, restore_id)
            if state:
                drop_edited(cur, state)
    finally:
        c.close()
    todo = actions
    if not state:
        plan, put_back, keep = (plan_before_undo(restore_id, actions) if mode == "schema"
                                else ([], {}, {}))
        state = {"fields": plan, "put_back": put_back, "keep_opts": keep}
        _save(tenant_id, restore_id, {**state, "done": False})      # raises: nothing moved yet
    elif state.get("done"):
        refused = {(f.get("field_id"), f.get("op")) for f in state.get("failed") or []}
        todo = [a for a in actions if (int(a.get("field_id") or 0), a.get("op")) in refused]
    failed = schema_restore.undo_schema_actions(todo, keep_options=state["keep_opts"])
    try:
        _save(tenant_id, restore_id, {**state, "done": True, "failed": failed})
    except Exception:
        # The stored plan still stands, marked unfinished: a second click sends
        # the same field changes again instead of skipping them.
        swallow("undo_progress.mark_done", restore_id=restore_id)
    return state["fields"], state["put_back"], failed


def is_halfway(tenant_id, restore_id) -> bool:
    """Did the field half of this Undo start? Unknown counts as no."""
    try:
        r = _one("SELECT undo_state IS NOT NULL FROM panel.recovery_restores "
                 "WHERE id=%s AND tenant_id=%s", (restore_id, tenant_id))
        return bool(r and r[0])
    except Exception:
        swallow("undo_progress.is_halfway", restore_id=restore_id)
        return False


def halfway(restore_id, mode, current) -> ValueError:
    """Record an Undo that stopped between its halves; returns the error to raise."""
    from . import audit
    swallow("undo_progress.halfway", restore_id=restore_id)     # the cause, for GlitchTip
    audit.log_change("recovery_undo_restore", 0, None,
                     {"restore_id": restore_id, "mode": mode, "halfway": True},
                     current, source="recovery")
    return ValueError(HALFWAY)


class AnchorNeeded(ValueError):
    """The owner is about to delete the snapshot an open Undo needs. `at` = when
    that restore was made (ISO, UTC)."""

    def __init__(self, restore_id, at):
        self.restore_id, self.at = restore_id, at
        super().__init__("Undo of the restore made %s needs this snapshot. If you delete it, that "
                         "Undo will no longer be possible. Nothing was deleted." % at)


def refuse_anchor_delete(tenant_id, snap_id, current, confirmed=False):
    """A snapshot that a restore or an Undo took, or that an open Undo needs, is
    the owner's to delete -- Recovery and Undo are the owner's too. PermissionError
    for anybody else. The owner may, but one an open Undo needs only with
    `confirmed` (T2466): AnchorNeeded names the Undo that would be lost."""
    from .permissions_common import effective_roles
    r = _one("SELECT s.label, s.kind, r.id, to_char(r.created_at AT TIME ZONE 'UTC', "
             "'YYYY-MM-DD\"T\"HH24:MI:SS\"Z\"') "
             "FROM panel.snapshots s LEFT JOIN panel.recovery_restores r "
             "ON r.tenant_id = s.tenant_id AND r.undone = false AND r.undo_schema = s.schema_name "
             "WHERE s.id=%s AND s.tenant_id=%s ORDER BY r.id DESC NULLS LAST LIMIT 1", (snap_id, tenant_id))
    if not r:
        return                      # unknown id: the delete itself answers 404
    if "owner" not in effective_roles(current):
        if r[2] is not None or r[1] != "snapshot" or str(r[0] or "").startswith(_OWN_LABELS):
            raise PermissionError("This snapshot belongs to a restore. Only the owner can delete it.")
    elif r[2] is not None and not confirmed:
        raise AnchorNeeded(r[2], r[3])
