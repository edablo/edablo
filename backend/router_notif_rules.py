# SPDX-License-Identifier: AGPL-3.0-or-later
"""T1745 -- builder (owner or designer, T2416) HTTP surface over the due-date notification rules.

GET    /api/notif-rules              every rule in the tenant
GET    /api/notif-rules?table_id=N   just this table's (what the panel opens with)
POST   /api/notif-rules              create one
PATCH  /api/notif-rules/{rule_id}    change one (partial; active toggles here)
DELETE /api/notif-rules/{rule_id}    remove one

WHY THIS EXISTS AT ALL. panel.notif_rules has been readable by
backend/scripts/notification_scan.py since T49 S4, and its docstring said the
quiet part out loud: "there is no UI; rows are inserted by hand". So the bell
advertised Due-date alerts, the help described them, and the only way to get one
was a psql session. The audit found the gap; the maintainer chose variant (a) -- arm the
producer and give the rules a screen.

THE SCREEN IS PER TABLE, THE API IS NOT, and the difference is deliberate. A
rule needs a TABLE and one of THAT TABLE's date fields, so the natural place to
write one is where the table and its schema are already on screen (Workspace >
Databases). But T1744 left a note in router_row_scope.py that applies here too:
"a rule hidden in the settings of the table it applies to can only be audited by
opening every table in turn". That is why GET without table_id answers for the
WHOLE tenant -- the overview screen is not built yet, and when somebody asks for
it, it needs no new endpoint. The row-scope case resolved the same tension the
other way because a missing security rule is a hole; a missing reminder is a
missing reminder, which is why the cheaper surface wins here and the overview
can wait.

WHAT IT REFUSES, AND WHY EACH ONE. The producer reads these rows unattended,
hourly, and a bad row is not a 500 in front of a person -- it is either silence
or mail to the wrong people. So every field is validated at write time:
  * table_id      must belong to the CALLER's tenant (require_table_in_tenant)
  * date_field_id must be a DATE field OF THAT TABLE -- a field id from another
    table would make the scan read a column that is not there
  * offsets       a non-empty set of small integers; negatives are legal and
    mean "after the deadline", which is the half a single "days before" number
    would have thrown away
  * recipient_mode 'role' or 'login', because those are the only two the scan
    implements (notification_scan.py is explicit that "the row's assignees" was
    considered and rejected: a link value lives in an m2m table, and resolves to
    a login only when it points at the auth users table)
  * recipient     a role from the pool, or a non-empty login
  * kind          'due' only -- the scan stamps it, the bell's catalogue lists
    it, and a free-text kind would be mutable by nobody because the mute list is
    fixed in code

Config class -- NOT audited (it writes no tenant data), builder-gated end to end (owner or designer, T2416).
"""
import threading

from fastapi import APIRouter, Body, Depends, HTTPException, Query

from .deps import get_current_user
from .permissions_common import require_build   # T2416: a builder surface (was owner-only)
from .pg import pg_connect
from .roles_pool import is_pool_role
from .schema_lookup import field_catalog
from .tenant_context import require_table_in_tenant

router = APIRouter()

# The scan produces exactly one kind today. Kept as a tuple rather than a bare
# string so adding a second producer is a one-line change here and a one-line
# change in NOTIF_KINDS, which is where the mute list lives.
_KINDS = ("due",)
_MODES = ("role", "login")
# A milestone is a whole day. 366 covers "a year before" and stops a typo like
# 100000 from making the scan compute dates outside any sane range.
_OFFSET_MIN, _OFFSET_MAX = -366, 366
_MAX_OFFSETS = 12

_DATE_MODELS = ("datefield",)


def _conn():
    return pg_connect()


_DDL_DONE = False
_DDL_LOCK = threading.Lock()


def _int_field(body, key):
    """T2435: `int(body.get(...))` answered 500 to {"table_id": "abc"}."""
    try:
        return int(body.get(key) or 0)
    except (TypeError, ValueError):
        raise HTTPException(422, f"{key} must be a number")


def _ensure(cur):
    """T2435: once per process -- this ran CREATE ... IF NOT EXISTS on every
    list/create/update/delete. A failed run leaves the flag down, so the next
    call tries again.

    The scan owns the DDL (notification_scan.ensure_tables) and runs hourly,
    so the table normally exists before this router is ever called. Calling it
    here anyway means the first rule can be created on a fresh tenant without
    waiting for the cron -- and it is the same statement, imported rather than
    copied, so the two can never drift into two different shapes."""
    global _DDL_DONE
    if _DDL_DONE:
        return
    from .scripts.notification_scan import ensure_tables   # noqa: PLC0415
    with _DDL_LOCK:
        if not _DDL_DONE:
            ensure_tables(cur)
            _DDL_DONE = True


def _date_field_ids(cur, table_id):
    """Field ids of TABLE_ID that the scan can actually read a deadline from."""
    return {int(fid) for fid, _name, model in field_catalog(cur, int(table_id))
            if model in _DATE_MODELS}


def _offsets_from_body(body):
    """Default only when the caller said NOTHING about offsets.

    ⚠ The first version was `body.get("offsets") or [3, 0]`, and an empty list
    is falsy -- so a form that sent `offsets: []` got the DEFAULT instead of the
    refusal _clean_offsets exists to give. Measured against the live route while
    verifying T1745: the unit test passed (it called the validator directly) and
    the endpoint answered 200 with {3,0}. "The key is missing" and "the key is
    present and empty" are different sentences, and only the second one is a
    person telling you they want no reminders at all -- which is a rule that
    would sit there looking configured and fire never."""
    return _clean_offsets([3, 0] if body.get("offsets") is None else body["offsets"])


def rules_of_copy(rows, ids, table_names, note):
    """The rules of a copy with the ids they have here, switched off. One that cannot be set here
    is left out, and `note` puts the name of its table into the report."""
    out = []
    for r in rows:
        table, field = ids.tables.get(r["table_id"]), ids.fields.get(r["date_field_id"])
        offsets, who = offsets_or_none(r.get("offsets")), r.get("recipient")
        if table and field and offsets:
            out.append({**r, "table_id": table, "date_field_id": field, "active": False, "offsets": offsets,
                        "recipient": ids.rewrite(who, set()) if isinstance(who, str) else who})
        else:
            note("reminder_left_out", table_names.get(r["table_id"], ""))
    return out


def offsets_or_none(raw):
    """The offsets of a rule that comes with a copy (T2734), or None when it could not be saved here."""
    try:
        return _clean_offsets(raw)
    except HTTPException:
        return None      # deny-ok: the rule is left out of the import


def _clean_offsets(raw):
    if not isinstance(raw, (list, tuple, set)):
        raise HTTPException(422, "offsets must be a list of whole days")
    out = set()
    for v in raw:
        try:
            n = int(v)
        except (TypeError, ValueError):
            raise HTTPException(422, f"offsets must be whole days, got {v!r}")
        if not (_OFFSET_MIN <= n <= _OFFSET_MAX):
            raise HTTPException(
                422, f"offset {n} is outside {_OFFSET_MIN}..{_OFFSET_MAX} days")
        out.add(n)
    if not out:
        raise HTTPException(422, "a rule needs at least one day of lead time")
    if len(out) > _MAX_OFFSETS:
        raise HTTPException(422, f"at most {_MAX_OFFSETS} reminders per rule")
    # Descending: 3 days before, then the day, then overdue -- the order the
    # scan reports them in and the order a person reads them.
    return sorted(out, reverse=True)


_MAX_RULES = 200   # T2437: per tenant; LIVE had none on 2026-12-17


def _clean_recipient(mode, recipient, tenant_id):
    mode = (mode or "role").strip().lower()
    if mode not in _MODES:
        raise HTTPException(422, "recipient must be a role or a login")
    rec = (recipient or "").strip()
    if not rec:
        raise HTTPException(422, "pick who should be notified")
    if mode == "role":
        rec = rec.lower()
        if not is_pool_role(rec):
            raise HTTPException(422, f"'{rec}' is not a role in this panel")
    else:
        # T2437 (audit part 28): a login must be an ACTIVE user of THIS tenant,
        # or the hourly scan mails record titles to an address outside the company.
        from .tenant_users import get_tenant_user
        pu = get_tenant_user(rec, tenant_id)     # matches case-insensitively
        if not pu or not pu.get("active"):
            raise HTTPException(422, "pick an active user of this panel")
        # T2435: stored lower-case. The bell looks the rule up by lower(login),
        # so 'Jan@EXAMPLE.org' was a rule that validated and never reached anyone.
        rec = rec.lower()
    return mode, rec


def _row(r):
    return {"id": int(r[0]), "table_id": int(r[1]), "date_field_id": int(r[2]),
            "offsets": sorted({int(o) for o in (r[3] or [])}, reverse=True),
            "kind": r[4], "recipient_mode": r[5], "recipient": r[6],
            "active": bool(r[7])}


_COLS = ("id, table_id, date_field_id, offsets, kind, recipient_mode, "
         "recipient, active")


@router.get("/api/notif-rules")
def list_rules(table_id: int = Query(None), current=Depends(get_current_user)):
    require_build(current)
    tid = current["tenant_id"]
    if table_id is not None:
        require_table_in_tenant(int(table_id), tid)
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            _ensure(cur)
            if table_id is None:
                cur.execute(f"SELECT {_COLS} FROM panel.notif_rules "
                            "WHERE tenant_id = %s ORDER BY table_id, id", (tid,))
            else:
                cur.execute(f"SELECT {_COLS} FROM panel.notif_rules "
                            "WHERE tenant_id = %s AND table_id = %s ORDER BY id",
                            (tid, int(table_id)))
            return {"list": [_row(r) for r in cur.fetchall()]}
    finally:
        conn.close()


@router.post("/api/notif-rules")
def create_rule(body: dict = Body(...), current=Depends(get_current_user)):
    require_build(current)
    tid = current["tenant_id"]
    table_id = _int_field(body, "table_id")
    require_table_in_tenant(table_id, tid)
    date_field_id = _int_field(body, "date_field_id")
    offsets = _offsets_from_body(body)
    mode, rec = _clean_recipient(body.get("recipient_mode"), body.get("recipient"), tid)
    kind = (body.get("kind") or "due").strip().lower()
    if kind not in _KINDS:
        raise HTTPException(422, f"unknown notification kind '{kind}'")
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            _ensure(cur)
            if date_field_id not in _date_field_ids(cur, table_id):
                raise HTTPException(
                    422, "pick a date field from this table -- the reminder is "
                         "counted from the value in that column")
            cur.execute("SELECT count(*) FROM panel.notif_rules WHERE tenant_id = %s", (tid,))
            if int(cur.fetchone()[0]) >= _MAX_RULES:
                raise HTTPException(422, f"at most {_MAX_RULES} notification rules per panel")
            cur.execute(
                "INSERT INTO panel.notif_rules "
                "(tenant_id, table_id, date_field_id, offsets, kind, "
                " recipient_mode, recipient, active) "
                f"VALUES (%s,%s,%s,%s,%s,%s,%s,true) RETURNING {_COLS}",
                (tid, table_id, date_field_id, offsets, kind, mode, rec))
            return _row(cur.fetchone())
    finally:
        conn.close()


@router.patch("/api/notif-rules/{rule_id}")
def update_rule(rule_id: int, body: dict = Body(...), current=Depends(get_current_user)):
    """Partial. Only the keys present are touched, so the active toggle does not
    have to re-send (and re-validate, and risk re-writing) the whole rule."""
    require_build(current)
    tid = current["tenant_id"]
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            _ensure(cur)
            cur.execute("SELECT table_id FROM panel.notif_rules "
                        "WHERE id = %s AND tenant_id = %s", (int(rule_id), tid))
            row = cur.fetchone()
            if not row:
                raise HTTPException(404, "No such notification rule")
            table_id = int(row[0])
            sets, params = [], []
            if "date_field_id" in body:
                fid = _int_field(body, "date_field_id")
                if fid not in _date_field_ids(cur, table_id):
                    raise HTTPException(422, "pick a date field from this table")
                sets.append("date_field_id = %s"); params.append(fid)
            if "offsets" in body:
                sets.append("offsets = %s"); params.append(_clean_offsets(body["offsets"]))
            if "recipient" in body or "recipient_mode" in body:
                cur.execute("SELECT recipient_mode, recipient FROM panel.notif_rules "
                            "WHERE id = %s", (int(rule_id),))
                cm, cr = cur.fetchone()
                mode, rec = _clean_recipient(body.get("recipient_mode", cm),
                                             body.get("recipient", cr), tid)
                sets.append("recipient_mode = %s"); params.append(mode)
                sets.append("recipient = %s"); params.append(rec)
            if "active" in body:
                sets.append("active = %s"); params.append(bool(body["active"]))
            if not sets:
                raise HTTPException(422, "nothing to change")
            params.extend([int(rule_id), tid])
            cur.execute(f"UPDATE panel.notif_rules SET {', '.join(sets)} "
                        f"WHERE id = %s AND tenant_id = %s RETURNING {_COLS}", params)
            return _row(cur.fetchone())
    finally:
        conn.close()


@router.delete("/api/notif-rules/{rule_id}")
def delete_rule(rule_id: int, current=Depends(get_current_user)):
    """The rule goes; its LEDGER rows stay. panel.notif_sent is the record of
    what was already delivered, and deleting that would let a recreated rule
    re-send every reminder it had already sent."""
    require_build(current)
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            _ensure(cur)
            cur.execute("DELETE FROM panel.notif_rules WHERE id = %s AND tenant_id = %s",
                        (int(rule_id), current["tenant_id"]))
            if not cur.rowcount:
                raise HTTPException(404, "No such notification rule")
            return {"ok": True}
    finally:
        conn.close()
