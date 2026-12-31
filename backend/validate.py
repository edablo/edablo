# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/validate.py
"""
Write-time field validation for Baserow writes (PHASE-0 slice 4).

Guards data integrity at the WRITE boundary: invalid values are rejected with a
structured {field_title: message} map BEFORE anything reaches Baserow. The server
is the source of truth -- panel roles only gate the UI, so the server must not
trust the client.

Design (informed by an empirical probe of table 847, 2026-05-29):
  Baserow's own REST validation already rejects (HTTP 400
  ERROR_REQUEST_BODY_VALIDATION): non-numeric number, out-of-range rating, bad
  email / url / phone, a select value not in the option set, bad duration, bad
  date format, non-boolean, an invalid collaborator id, and writes to read-only
  fields.
  Baserow does NOT catch (it returns 200):
    - a link_row pointing at a non-existent or trashed target row
    - emptying the primary field
  Those two gaps are the authoritative job of this module. The per-type
  validators below additionally pre-empt the Baserow-caught cases so the panel
  returns a clean 422 field map (good for inline cell errors) instead of letting
  the request fail later. router_baserow also translates any Baserow 400 that
  still slips through into the same 422 shape (belt-and-suspenders backstop).

No own cache: the schema is read fresh per write via pg.py. Writes are
low-frequency relative to reads, so a single fast PG round-trip per write is
cheap and avoids both a parallel cache and any option/schema staleness (a newly
added select option or a just-trashed link target is always seen). Pure
functions; the only side effect is read-only PG SELECTs through pg.py.
"""

import math
import re
import datetime
from .file_size_limits import check as size_limits_check, limits_of
from .platform_tables import is_machine_rows, locked_value_titles   # T723 S0/S4
from .pg import pg_connect
from .people_map import login_column_changes   # T2673
from .tenant_ids import number_or_none   # T2513
from .schema_lookup import (field_catalog_with_primary, link_meta_many,   # T1347
                            select_options_many)   # T1486
from .observability.swallow import swallow
from . import sql_ident as _sid
# E18-S4: reuse the field_meta overlay loader (range / unique / required live
# panel-side -- this Baserow build has no native unique/required column). The
# loader is mtime-cached; no parallel cache here. permissions is dependency-light
# (config + tenant_paths only), so no import cycle.
from .permissions import _field_meta_fields
from .permissions_common import FieldMetaUnreadable, refuse_unreadable   # T1756: a rule that will not load REFUSES
from .field_meta_schema import TRANSITION_AUTOMATION, TRANSITION_CREATE   # T1756: the two reserved tokens

# Baserow PhoneNumberField accepts this character set (Django field), max len 100.
_PHONE_RE = re.compile(r"^[0-9NnXx,+._*()#=;/ -]{1,100}$")
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
# Longest e-mail address accepted (same figure as mailer.py).
_EMAIL_MAX = 320

# Read-only field models: never written by the panel; deferred per slice spec
# (formula/rollup/lookup/count/AI are read-only anyway).
READONLY_MODELS = {
    "formulafield", "rollupfield", "lookupfield", "countfield",
    "uuidfield", "autonumberfield", "createdonfield", "lastmodifiedfield",
    "createdbyfield", "lastmodifiedbyfield", "passwordfield",
}
# filefield: its VALUE shape is left to Baserow; WHICH files it may name is
# judged by file_cell_guard (T2604), called from validate_write.
SKIP_MODELS = READONLY_MODELS | {"filefield"}


# ── helpers ──────────────────────────────────────────────────────
def _is_empty(v):
    if v is None:
        return True
    if isinstance(v, str):
        return v.strip() == ""
    if isinstance(v, (list, dict)):
        return len(v) == 0
    return False


def _num(v):
    """float(v) or None; bools are NOT numbers here, and neither are nan / inf
    (T2431: float("nan") compares False against every bound, so it walked through
    the range check; "inf" crashed int() in the rating check)."""
    if isinstance(v, bool):
        return None
    try:
        n = float(v)
    except (TypeError, ValueError):
        return None
    return n if math.isfinite(n) else None


def _decimal_places(v):
    """Digits after the decimal point as the value is WRITTEN ("12.50" -> 2,
    12.5 -> 1, 12 -> 0) -- the count Baserow's decimal serializer checks."""
    from decimal import Decimal, InvalidOperation
    if isinstance(v, bool):
        return 0
    s = repr(v) if isinstance(v, float) else str(v).strip().replace(",", ".")
    try:
        exp = Decimal(s).as_tuple().exponent
    except (InvalidOperation, ValueError):
        return 0   # not a number at all -- _num already refused it
    return -exp if isinstance(exp, int) and exp < 0 else 0


def _fmt_num(v):
    """Render a range bound without a trailing '.0' so messages read '0'/'100'
    rather than '0.0'/'100.0' (E18-S4)."""
    try:
        f = float(v)
        return str(int(f)) if f == int(f) else str(f)
    except (TypeError, ValueError):
        return str(v)


def _ids_from(val):
    """Extract int ids from link/collab shapes: [1,2] | [{'id':1}] |
    [{'id':1,'value':..}] | 1 | {'id':1} | '1'."""
    seq = val if isinstance(val, list) else [val]
    out = [number_or_none(it.get("id") if isinstance(it, dict) else it) for it in seq]
    return [n for n in out if n is not None]


_ISO_DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _parse_date(s, include_time):
    # T2063: a date-only field takes EXACTLY 'YYYY-MM-DD', as strict as Baserow.
    # The old s[:10] passed '2026-10-30T09:41:00.000Z' and '2026-10-30 ', which
    # Baserow then refused with "Date has wrong format" (EDABLO-FRONTEND-34).
    # Blank strings never get here: _normalize_write_value turns them into None.
    s = (s or "").strip()
    if not s:
        return True
    try:
        if include_time:
            datetime.datetime.fromisoformat(s.replace("Z", "+00:00"))
        else:
            if not _ISO_DAY_RE.match(s):
                return False
            datetime.date.fromisoformat(s)
        return True
    except ValueError:
        return False


def _select_ok(val, f, multi=False):
    """True if every provided select value resolves to a known option
    (by id or by value text). Accepts int id, {'id'/'value'}, or value string."""
    items = (val if isinstance(val, list) else [val]) if multi else [val]
    for it in items:
        if it is None:
            if multi and isinstance(val, list):
                return False   # T2579: [null] is an option that got lost on the way, not "no option"
            continue
        if isinstance(it, dict):
            oid = it.get("id")
            if number_or_none(oid) in f["option_ids"]:
                continue
            v = it.get("value")
            if v is not None and v in f["option_values"]:
                continue
            return False
        elif isinstance(it, bool):
            return False
        elif isinstance(it, int):
            if it not in f["option_ids"]:
                return False
        elif isinstance(it, str):
            t = it.strip()
            if number_or_none(t) is not None:
                if number_or_none(t) not in f["option_ids"] and t not in f["option_values"]:
                    return False
            elif t not in f["option_values"]:
                return False
        else:
            return False
    return True


def _option_label(val, f):
    """T2444: the option TITLE a single-select write names, '' for "clear", None
    when it names no option for certain -- the caller refuses on None.

    `_select_ok` (and Baserow) accept an option as its id, {"id": N}, a numeric
    string, {"value": title} or the title. A rule about titles has to read all of
    them: {"id": N} used to reach the stage gate as "" and a bare N as "N", so a
    '*' rule or a "clear" rule admitted a move nobody allowed. An id outranks a
    title sent beside it, and a numeric string that is one option's id and
    another option's title is not certain."""
    labels = f.get("option_labels") or {}
    titles = set(labels.values())
    if _is_empty(val):
        return ""
    if isinstance(val, dict):
        if val.get("id") is not None:
            return labels.get(number_or_none(val["id"]))
        val = val.get("value")
    if isinstance(val, bool):
        return None
    if isinstance(val, int):
        return labels.get(val)
    if not isinstance(val, str):
        return None
    t = val.strip()
    by_title = val if val in titles else t if t in titles else None
    by_id = labels.get(int(t)) if re.fullmatch(r"[0-9]+", t) else None
    if by_title is not None and by_id is not None and by_title != by_id:
        return None
    return by_title if by_title is not None else by_id


def _ms_split(s, option_values):
    """T827: greedy-segment a comma-joined multi-select STRING into known
    option values. Option values may THEMSELVES contain commas, which is why a
    naive split(',') is wrong -- match longest-known-value first instead.
    Returns None when the string cannot be segmented entirely; the caller then
    leaves the original value in place and validation fails honestly with
    invalid_option_multi."""
    s = (s or "").strip()
    if not s:
        return []
    opts = sorted((option_values or []), key=len, reverse=True)
    out, i, n = [], 0, len(s)
    while i < n:
        while i < n and s[i] in ", ":
            i += 1
        if i >= n:
            break
        hit = None
        for o in opts:
            if not o or not s.startswith(o, i):
                continue
            j = i + len(o)
            k = j
            while k < n and s[k] == " ":
                k += 1
            if k == n or s[k] == ",":
                hit = (o, j)
                break
        if hit is None:
            return None
        out.append(hit[0])
        i = hit[1]
    return out


def _not_record_ids(val):
    """The items of a link value that do not name a record by its number. Baserow reads
    a text as the NAME of a record there; a write through the panel says which record."""
    return [it for it in (val if isinstance(val, list) else [val])
            if isinstance(it, bool) or number_or_none(it.get("id") if isinstance(it, dict) else it) is None]


def _normalize_write_value(f, val):
    """T827: ONE normalization spot for multi-value write shapes, shared by the
    single-row PATCH and /rows/bulk-patch (both call validate_write on the SAME
    dict they afterwards send to Baserow, so the in-place rewrite in
    validate_write reaches the wire). Returns the normalized value, or `val`
    unchanged when nothing applies:
    - multiple_select comma STRING -> list of option VALUES (the grid's inline
      editor, the bulk Edit-cells modal and undo replays all send the joined
      display string; Baserow's serializers want a list),
    - multiple_collaborators list  -> [{'id': n}] (strip the name/email extras
      the panel row shape carries; bare ids are wrapped),
    - link_row -> a list of record numbers: undo replays send the panel's
      [{id,value}], a caller may send "12" or one bare number (T2673). A value with
      anything else in it stays as it is, and _validate_field refuses it."""
    m = f.get("model")
    if m == "multipleselectfield" and isinstance(val, str):
        parts = _ms_split(val, f.get("option_values"))
        return parts if parts is not None else val
    if m == "multiplecollaboratorsfield" and isinstance(val, list):
        out = []
        for it in val:
            if isinstance(it, dict) and it.get("id") is not None:
                out.append({"id": it["id"]})
            elif isinstance(it, (int, str)) and not isinstance(it, bool):
                out.append({"id": it})
            else:
                return val  # unrecognised shape -> leave for validation / Baserow
        return out
    if m == "linkrowfield":
        if _is_empty(val):
            return val if val is None or val == [] else []
        return val if _not_record_ids(val) else _ids_from(val)
    if m == "datefield" and isinstance(val, str):
        # T2063 (the maintainer's call, option 2): a blank date string means CLEAR the
        # field, and stray spaces are trimmed -- Baserow refuses both as "Date
        # has wrong format". A required field still answers 'required' after this.
        s = val.strip()
        return None if not s else (s if s != val else val)
    return val


def _link_missing(cur, target_table, ids):
    """Return the subset of ids that don't exist (or are trashed) in the target
    table. On any read error, return [] (don't block -- Baserow is the backstop)."""
    if not ids:
        return []
    try:
        cur.execute(
            f"SELECT id FROM {_sid.tbl(target_table)} "
            f"WHERE id = ANY(%s) AND trashed = false",
            (ids,),
        )
        present = {r[0] for r in cur.fetchall()}
    except Exception:
        refuse_unreadable('validate._link_missing', target_table=target_table)   # T2444: was "nothing is missing"
    return [i for i in ids if i not in present]


def _load_schema(cur, table_id, tenant_id=None):
    """Read the validation-relevant schema for a table (one cursor, a handful of
    SELECTs). Returns dict[field_name] -> field meta. tenant_id resolves the
    per-tenant field_meta overlay (E18-S4: range / unique / required)."""
    schema, by_id = {}, {}
    sel, num, rate, link, date = [], [], [], [], []
    for fid, fname, model, prim in field_catalog_with_primary(cur, table_id):   # T1347
        meta = {
            "id": fid, "model": model, "primary": bool(prim),
            "max_value": None, "neg": True, "include_time": False,
            "option_ids": set(), "option_values": set(), "option_labels": {}, "link_target": None,
            "range": None, "unique": False, "required": False,   # E18-S4
            "unique_loose": False,   # T2077: unique ignoring case + whitespace
            "transitions": None,   # T1756: the stage workflow, absent == no workflow
            "size_limits": {},     # T2705: maxFileMb / maxTotalMb of a file field
        }
        schema[fname] = meta
        by_id[fid] = meta
        if model in ("singleselectfield", "multipleselectfield"):
            sel.append(fid)
        elif model == "numberfield":
            num.append(fid)
        elif model == "ratingfield":
            rate.append(fid)
        elif model == "linkrowfield":
            link.append(fid)
        elif model == "datefield":
            date.append(fid)
    if sel:
        for fid, rows in select_options_many(cur, sel).items():           # T1486
            for oid, value, _color, _order in rows:
                by_id[fid]["option_ids"].add(int(oid))
                by_id[fid]["option_values"].add(value)
                by_id[fid]["option_labels"][int(oid)] = value   # T2444
    if num:
        cur.execute(
            "SELECT field_ptr_id, number_negative, number_decimal_places FROM database_numberfield "
            "WHERE field_ptr_id = ANY(%s)", (num,))
        for fid, neg, dec in cur.fetchall():
            by_id[fid]["neg"] = bool(neg)
            by_id[fid]["decimals"] = int(dec) if dec is not None else None   # T2141
    if rate:
        cur.execute(
            "SELECT field_ptr_id, max_value FROM database_ratingfield "
            "WHERE field_ptr_id = ANY(%s)", (rate,))
        for fid, mx in cur.fetchall():
            by_id[fid]["max_value"] = mx
    if link:
        for fid, lm in link_meta_many(cur, link).items():   # T1347
            by_id[fid]["link_target"] = lm[0]
    if date:
        cur.execute(
            "SELECT field_ptr_id, date_include_time FROM database_datefield "
            "WHERE field_ptr_id = ANY(%s)", (date,))
        for fid, inc in cur.fetchall():
            by_id[fid]["include_time"] = bool(inc)
    # E18-S4: panel-side constraint overlay (range / unique / required), keyed
    # field_XXXX (D3). Absent overlay -> defaults (no constraint). T2444: an overlay
    # that will not READ raises FieldMetaUnreadable and validate_write answers 503;
    # it used to become "no workflow, nothing required" for the whole table.
    fm = _field_meta_fields(table_id, tenant_id)
    for fid, meta in by_id.items():
        entry = fm.get(f"field_{fid}")
        if not isinstance(entry, dict):
            continue
        rng = entry.get("range")
        if isinstance(rng, dict):
            cleaned = {k: rng[k] for k in ("min", "max")
                       if isinstance(rng.get(k), (int, float)) and not isinstance(rng.get(k), bool)}
            if cleaned:
                meta["range"] = cleaned
        meta["unique"]   = entry.get("unique") is True
        meta["required"] = entry.get("required") is True
        meta["unique_loose"] = entry.get("uniqueLoose") is True   # T2077
        # T1756: the stage workflow. Absent = no workflow (this field is not part
        # of one), which is the same "absent == unrestricted" reading every other
        # key here uses. Carried on the schema entry so the transition check does
        # not re-read the overlay per field.
        _tr = entry.get("transitions")
        meta["transitions"] = _tr if isinstance(_tr, list) and _tr else None
        meta["size_limits"] = limits_of(entry)   # T2705
    return schema


# E18-S4: types where a panel-side unique constraint is meaningful and the PG
# column compares cleanly. Number compares numerically; the rest compare as text
# (the field_XXXX column is text/varchar). Select / link / boolean / file /
# collaborators / date / duration are intentionally excluded.
_UNIQUE_MODELS = {
    "textfield", "longtextfield", "numberfield",
    "emailfield", "urlfield", "phonenumberfield",
}


def _stored_is_empty(cur, table_id, field_id, row_id):
    """True when the row ALREADY stores an empty value in this field.

    T1229: the primary/required rule below guards a TRANSITION ("must not be
    emptied"), not a state -- but it was computed from the incoming value alone,
    so a write that carried an empty primary was rejected even when the row had
    nothing there to erase. That made a state which legally exists in every table
    (Baserow leaves the primary blank on every new row; 6 of 16 rows in the
    sandbox Projects table sit like that) impossible to write back through the
    API at all: read a row, send it back unchanged, 422.

    On any read error -> False, i.e. the guard STAYS UP. The two failure modes are
    not symmetric: a blocked no-op write is a nuisance the caller sees and can
    retry, an erased primary is data the caller did not mean to lose.
    """
    try:
        cur.execute(
            f'SELECT "{_sid.col(field_id)}" FROM {_sid.tbl(table_id)} WHERE id = %s',
            (int(row_id),),
        )
        row = cur.fetchone()
        return row is not None and _is_empty(row[0])
    except Exception:
        swallow('validate._stored_is_empty')
        return False


def _stage_value(cur, table_id, field_id, row_id):
    """The stage a row stands in RIGHT NOW, read from the row.

    ⚠ From the ROW, never from the client. A transition rule is a statement about
    a pair (old, new), and a client that sends its own `old` gets to choose which
    rule it is judged by -- which is not a gate, it is a suggestion box. The
    single-select column stores the OPTION ID, so the title comes from a join.

    Returns the option TITLE, '' when the row holds no value, and None when the
    row could not be read -- and None is NOT "empty": the caller refuses on it.
    """
    cur.execute(
        f'SELECT o.value FROM {_sid.tbl(table_id)} r '
        f'LEFT JOIN database_selectoption o ON o.id = r."{_sid.col(field_id)}" '
        'WHERE r.id = %s',
        (int(row_id),),
    )
    row = cur.fetchone()
    if row is None:
        return None
    return row[0] if row[0] is not None else ''


BY_BUTTON = '@button'   # T2700: this ONE write is made by a button (button_press.py): the button answers "who"


def _transition_allowed(rules, roles, frm, to, is_automation=False):
    """Mirror of stepperModel.allowedTargets, for ONE move.

    Shape: rules are [{role, from, to}] with '*' wildcards on role and from.
    A move is allowed when ANY rule matches. Owner bypasses, exactly as every
    other role gate in this codebase does (permissions.can_access_widget).

    ⚠ The automation caller matches ONLY rules written for it or for '*' -- it is
    not "every role at once". A bot that inherited every per-role rule would hold
    the union of everyone's permissions, which is the opposite of what a designer
    writing "the technician may close a job" means.
    """
    if not is_automation and 'owner' in (roles or ()):
        return True
    mine = {str(r) for r in (roles or ())}
    for r in rules:
        if not isinstance(r, dict):
            continue
        # `to` takes '*' as well, and that is not symmetry for its own sake: the
        # row seeded for the bot is "Automations: any -> any", and without a
        # wildcard destination that row would gate nothing while looking like a
        # permission. A human rule written with to='*' means the same thing and is
        # the designer's business, not ours to forbid.
        _rt = str(r.get('to') or '')
        if _rt != '*' and _rt != to:
            continue
        rr = r.get('role') or '*'
        if is_automation:
            if rr not in ('*', TRANSITION_AUTOMATION):
                continue
        elif rr == TRANSITION_AUTOMATION:
            continue                      # the bot's row is never a human's permission
        elif rr != '*' and rr not in mine and BY_BUTTON not in mine:
            continue
        rf = r.get('from') or '*'
        if rf != '*' and rf != frm:
            continue
        return True
    return False


def _transition_errors(cur, table_id, payload, schema, row_id, roles, is_automation, current=None):
    """T1756: refuse the MOVES a role may not make, for every field in this write
    that carries a workflow. Returns the same {title: {code, params}} map the rest
    of this module speaks; empty means nothing to say.

    WHERE THIS SITS AND WHY HERE: validate_write is the only choke point every
    write path passes -- cell, record form, bulk edit, duplicate, import, public
    form, AI fill (9 call sites, measured). `_reject_hidden_write` has fewer and
    misses import and the public form entirely, so a gate built there would ship
    with two holes.
    """
    out = {}
    for title, val in payload.items():
        f = schema.get(title)
        if not f or not f.get('transitions'):
            continue
        to = _option_label(val, f)
        if to is None:
            out[title] = _err('invalid_option')   # T2444: a move to an unknown stage is not a move we can judge
            continue
        if row_id is None:
            frm = TRANSITION_CREATE          # a record entering the workflow, not moving inside it
        else:
            frm = _stage_value(cur, table_id, f['id'], row_id)
            if frm is None:
                # The row did not read. Refusing is the only honest answer: the
                # rule is about a pair, and half a pair cannot be judged.
                out[title] = {'code': 'transition_unreadable', 'params': {}}
                continue
            if frm == to:
                continue                      # not a move; a no-op write is not a transition
        if _transition_allowed(f['transitions'], roles, frm, to, is_automation):
            continue
        # The ALLOWED SET travels with the refusal, because "you may not" without
        # "you may do these" is what turns a rule into a mystery -- the client
        # renders the sentence (T34 S3: the server returns codes, never prose).
        # A wildcard destination is never LISTED: "you may move to *" is not a
        # sentence a user can act on, and a rule that admits everything cannot be
        # the reason this refusal happened anyway.
        allowed = sorted({
            str(r.get('to')) for r in f['transitions']
            if isinstance(r, dict) and r.get('to') and str(r.get('to')) != '*'
            and _transition_allowed([r], roles, frm, str(r.get('to')), is_automation)
        })
        out[title] = {'code': 'transition_not_allowed',
                      'params': {'from': frm, 'to': to, 'allowed': allowed}}
        # T1756 S5: a refusal is worth a row. "Why can't I move this?" is the
        # question this feature will be asked most, and the answer is a pair plus
        # a role -- none of which survives in a 422 the user has already clicked
        # past. log_change is fail-open by design, so this cannot turn a denial
        # into a 500. T2512: `current` names the person and the company -- without
        # it the row belonged to nobody and no owner ever saw it. A stranger on a
        # public form has no login; the company is still known.
        _audit_transition_denied(table_id, row_id, title, frm, to, roles, is_automation, current)
    return out


def _audit_transition_denied(table_id, row_id, title, frm, to, roles, is_automation, current=None):
    """One audit row per refused move (T1756 S5). Never raises: a log that can
    break a request is worse than a log that is missing."""
    try:
        from .audit import log_change
        log_change('transition_denied', table_id, row_id,
                   {title: {'from': frm, 'to': to,
                            'role': 'automation' if is_automation else sorted(roles or [])}},
                   current, 'panel')
    except Exception:
        swallow('validate.audit_transition_denied')


def _unique_conflict(cur, table_id, field_id, model, val, exclude_row_id, loose=False):
    """True when another non-trashed row in the table already holds ``val`` in
    this field. ``exclude_row_id`` (the row being PATCHed) is skipped so a no-op
    edit never clashes with itself. On any read/SQL error -> False (never block a
    write on an infra hiccup; Baserow/DB stay the backstop).

    T2077 ``loose``: text compares ignoring letter case and ALL whitespace, so
    "PCV", "pcv" and "P C V" collide (the maintainer 2026-10-28: Przemek created the same
    supplier three times). Both sides go through the SAME Postgres expression,
    so the comparison can never disagree with itself; lower() follows the
    database ctype (en_US.utf8 on production: "ŁÓDŹ" -> "łódź", measured)."""
    col = _sid.col(field_id)
    sql = f'SELECT 1 FROM {_sid.tbl(table_id)} WHERE trashed = false'
    try:
        if model == "numberfield":
            n = _num(val)
            if n is None:
                return False
            sql += f' AND "{col}" = %s'
            params = [n]
        elif loose:
            sql += (f" AND regexp_replace(lower(\"{col}\"::text), '\\s+', '', 'g')"
                    f" = regexp_replace(lower(%s), '\\s+', '', 'g')")
            params = [str(val)]
        else:
            sql += f' AND "{col}"::text = %s'
            params = [str(val)]
        if exclude_row_id is not None:
            sql += " AND id <> %s"
            params.append(int(exclude_row_id))
        sql += " LIMIT 1"
        cur.execute(sql, params)
        return cur.fetchone() is not None
    except Exception:
        refuse_unreadable('validate._unique_conflict')   # T2444: was "no duplicate"


def unique_match_ids(table_id, field_id, model, val, limit=2):
    """T1071: the row ids whose ``field_id`` holds ``val`` -- the upsert twin of
    _unique_conflict, which answers only yes/no.

    Returns a LIST of ids (at most ``limit``), or ``None`` when the answer could
    not be determined. The None is the whole point of not reusing
    _unique_conflict: it refuses the whole write on a read error (T2444), and the
    form has its own answer to "we could not look". "No match" is not one: here
    "no match" makes an upsert INSERT, so a hiccup would quietly duplicate the
    row the caller was trying to update. The caller must treat None as "refuse",
    never as "create".

    An empty value never matches (mirrors _unique_conflict): a form submitted
    with a blank key is a plain create, not a match on every blank row.
    """
    if model not in _UNIQUE_MODELS:
        return []
    if val is None or (isinstance(val, str) and not val.strip()):
        return []
    try:
        # `field_id` is the NUMERIC id: _sid.col adds the prefix itself, so a
        # caller handing it "field_123" would build column "field_field_123".
        # Accept both shapes and coerce here -- the panel keys its config with
        # the prefixed form ("field_XXXX" everywhere in field_meta / forms),
        # while this layer speaks the bare id.
        fid = str(field_id)
        col = _sid.col(fid[6:] if fid.startswith("field_") else fid)
        sql = f'SELECT id FROM {_sid.tbl(table_id)} WHERE trashed = false'
        if model == "numberfield":
            n = _num(val)
            if n is None:
                return []
            sql += f' AND "{col}" = %s'
            params = [n]
        else:
            sql += f' AND "{col}"::text = %s'
            params = [str(val)]
        sql += " ORDER BY id LIMIT %s"
        params.append(int(limit))
        conn = pg_connect()
        try:
            cur = conn.cursor()
            cur.execute(sql, params)
            return [r[0] for r in cur.fetchall()]
        finally:
            conn.close()
    except Exception as e:
        print(f"[UPSERT] key lookup failed (table={table_id} field={field_id}): {e}")
        return None   # deny-ok: the caller refuses on None (docstring)


def _err(code, **params):
    """Build a {code, params} error payload (T34 S3: server stays language-agnostic
    and returns a stable CODE + params; the frontend resolves it via i18next
    (`t('errors.<code>', params)`). Never a rendered sentence from here on."""
    return {"code": code, "params": params}


def _validate_field(cur, f, val, table_id=None, row_id=None):
    """Return an error payload {code, params}, or None if the value is valid for
    field f. table_id / row_id are needed only for the E18-S4 unique check (row_id
    excludes the row being PATCHed)."""
    model = f["model"]

    # required / primary: must not be emptied. Baserow lets the primary be
    # blanked, and has no native per-field required, so the panel enforces both:
    # the primary is implicitly required; field_meta.required makes any field so.
    if _is_empty(val):
        if f["primary"] or f.get("required"):
            # T1229: nothing to erase -> nothing to guard. An UPDATE whose payload
            # repeats the empty value a row already holds changes nothing, so it
            # passes; a row that HAS a value still cannot be emptied, which is the
            # whole point of the rule. CREATE (no row_id) is unchanged.
            if (row_id is not None and table_id is not None
                    and _stored_is_empty(cur, table_id, f["id"], row_id)):
                return None
            return _err("required")
        # clearing a non-required field is always allowed
        return None

    if model == "numberfield":
        n = _num(val)
        if n is None:
            return _err("not_a_number")
        if not f["neg"] and n < 0:
            return _err("negative_not_allowed")
        dp = f.get("decimals")
        if dp is not None and _decimal_places(val) > dp:
            # T2141: Baserow refuses this with a 422 at write time; saying it here
            # lets an assistant proposal be refused when it is MADE, not at Apply.
            return _err("too_many_decimals", max=dp)
        rng = f.get("range")          # E18-S4: field_meta numeric range
        if rng:
            mn, mx = rng.get("min"), rng.get("max")
            if mn is not None and n < mn:
                return (_err("range_between", min=_fmt_num(mn), max=_fmt_num(mx))
                        if mx is not None else _err("range_min", min=_fmt_num(mn)))
            if mx is not None and n > mx:
                return (_err("range_between", min=_fmt_num(mn), max=_fmt_num(mx))
                        if mn is not None else _err("range_max", max=_fmt_num(mx)))

    elif model == "ratingfield":
        n = _num(val)
        mx = f["max_value"] or 10
        if n is None or n != int(n) or n < 0 or n > mx:
            return _err("rating_range", max=mx)

    elif model == "booleanfield":
        if not isinstance(val, bool) and val not in (0, 1, "true", "false", "True", "False"):
            return _err("not_boolean")

    elif model == "emailfield":
        if (not isinstance(val, str) or len(val.strip()) > _EMAIL_MAX
                or not _EMAIL_RE.match(val.strip())):
            return _err("invalid_email")

    elif model == "urlfield":
        # Baserow's URL validator rejects whitespace; stay permissive otherwise
        # and let Baserow (translated to 422) be the authority on finer cases.
        if not isinstance(val, str) or re.search(r"\s", val.strip()):
            return _err("invalid_url")

    elif model == "phonenumberfield":
        if not isinstance(val, str) or not _PHONE_RE.match(val.strip()):
            return _err("invalid_phone")

    elif model == "datefield":
        if not _parse_date(str(val), f["include_time"]):
            return _err("invalid_datetime") if f["include_time"] else _err("invalid_date")

    elif model == "singleselectfield":
        if not _select_ok(val, f):
            return _err("invalid_option")

    elif model == "multipleselectfield":
        if not _select_ok(val, f, multi=True):
            return _err("invalid_option_multi")

    elif model == "linkrowfield":
        # T2513, T2673: every item is the number of a record
        bad = [str((it.get("id") or it.get("value") or "?") if isinstance(it, dict) else it)[:40] for it in _not_record_ids(val)]
        if bad:
            return _err("linked_not_found", ids=", ".join(bad))
        ids = _ids_from(val)
        if ids and f["link_target"]:
            missing = _link_missing(cur, f["link_target"], ids)
            if missing:
                return _err("linked_not_found", ids=", ".join(map(str, missing)))

    # multiplecollaboratorsfield, durationfield, longtextfield, textfield:
    # left to Baserow's own validation (a clean 400 -> translated to 422).

    # E18-S4: panel-enforced unique constraint. Non-empty values only (empties
    # are exempt -- multiple blanks are allowed). Runs last so a format-invalid
    # value fails with its own message first.
    # T2077: uniqueLoose enforces on its own (case/whitespace-blind compare).
    loose = bool(f.get("unique_loose"))
    if (f.get("unique") or loose) and model in _UNIQUE_MODELS and table_id is not None:
        if _unique_conflict(cur, table_id, f["id"], model, val, row_id, loose=loose):
            return _err("not_unique")

    return None


# The keys of a row body that are not fields (row_body_keys refuses any other key that is
# no field title). A column may carry one of these names: then its value is no row number.
ROW_META_KEYS = frozenset(("id", "Id", "order", "__before_id"))


def _row_key(key, value):
    return key in ROW_META_KEYS and (value is None or str(value).replace(".", "", 1).isdigit())


# ── public entry point ───────────────────────────────────────────
def validate_write(table_id, payload, tenant_id=None, row_id=None, roles=None,
                   is_automation=False, current=None):
    """Validate a write payload (keyed by field TITLE, in Baserow-PATCH value
    shapes). Returns {field_title: {code, params}} (T34 S3 -- server returns
    codes, never rendered sentences; the frontend translates); an empty dict
    means valid. tenant_id resolves the field_meta overlay (range / unique /
    required); row_id, present when a PATCH updates an existing row, excludes
    that row from the unique check.
    Side effect (T827): multi-value shapes are normalized IN PLACE on `payload`
    (multi-select comma string -> option-value list, collaborators -> [{'id'}],
    link_row dicts -> [ids]) so the caller's subsequent Baserow PATCH carries
    serializer-acceptable shapes -- one spot for the single-row AND bulk path.

    T1756: `roles` is the caller's REAL role set and `is_automation` marks a write
    with no session behind it (the workflow bot). Together they decide the stage
    TRANSITION gate -- see _transition_errors.

    ⚠ `roles=None` means NO ROLE, not "skip the check", and the difference is
    exact: a caller with no role matches rules written for '*' and nothing else,
    and never gets the owner bypass. That is the right answer for a PUBLIC FORM,
    where the person submitting is a stranger -- judging their write by the roles
    of whoever minted the link would hand a stranger that person's permissions,
    owner bypass included, which is a bigger hole than the one this ticket closes.
    A field with no `transitions` is untouched by any of this, which is every
    field in every tenant until somebody writes the first rule."""
    # T723 S0: no row is CREATED in the customer registry through a generic write
    # (single, duplicate, bulk, form) -- every create path validates with no row_id.
    if row_id is None and is_machine_rows(table_id, tenant_id):
        return {"_table": _err("read_only")}
    if not payload:
        return {}
    relevant = {k: v for k, v in payload.items() if not _row_key(k, v)}
    if not relevant:
        return {}
    tid = int(table_id)
    conn = pg_connect()
    try:
        cur = conn.cursor()
        try:
            schema = _load_schema(cur, tid, tenant_id)
        except FieldMetaUnreadable:
            refuse_unreadable('validate.field_meta', table=tid, row=row_id)
        errors = {}
        # T723 S0: the customer registry's machine fields are read-only for every
        # generic write (single, bulk, duplicate, AI fill, public form) -- this is
        # the one function all of them pass. See platform_tables.
        for fname in locked_value_titles(tid, tenant_id, schema) & set(relevant):
            errors[fname] = _err("read_only")
        if errors:
            return errors
        # T2604: a file cell takes only files this workspace may read -- judged in
        # one place for every write that passes here (file_cell_guard).
        _files = {fname: (schema[fname]["id"], val) for fname, val in relevant.items()
                  if (schema.get(fname) or {}).get("model") == "filefield"}
        if _files:
            from .file_cell_guard import check as _file_cells_check
            errors.update(_file_cells_check(cur, tid, row_id, tenant_id, current, _files, payload))
            # T2705: then the size limits, on the values in their list form.
            errors.update(size_limits_check(cur, tid, row_id, {
                t: (fid, schema[t].get("size_limits"), payload.get(t))
                for t, (fid, _v) in _files.items() if t not in errors}))
        for fname, val in relevant.items():
            f = schema.get(fname)
            if not f or f["model"] in SKIP_MODELS:
                continue  # unknown / read-only -> let Baserow decide; file: checked above
            # T827: normalize multi-value shapes IN PLACE on the caller's dict --
            # the caller PATCHes that same dict to Baserow afterwards, so both
            # write paths (single-row and bulk) get Baserow-acceptable shapes
            # from this one spot (multi-select comma string -> value list,
            # collaborators -> [{'id'}], link dicts -> [ids]).
            nv = _normalize_write_value(f, val)
            if nv is not val:
                payload[fname] = val = nv
            msg = _validate_field(cur, f, val, tid, row_id)
            if msg:
                errors[fname] = msg
        for fname in login_column_changes(cur, tid, row_id, relevant, schema, current, tenant_id):
            errors[fname] = _err("read_only")   # T2673: the owner or a designer says who a login is
        if not is_automation:   # T2628: nobody writes a time entry in somebody else's name
            from .timer_person import foreign
            errors.update({t: _err("own_person") for t in foreign(cur, tid, relevant, schema, current)})
        # T1756: the stage gate, after the per-field validators -- a value that is
        # not a legal option is a shape error, and answering "you may not move
        # there" about a stage that does not exist would be the wrong sentence.
        try:
            errors.update(_transition_errors(cur, tid, relevant, schema, row_id,
                                             roles, is_automation,
                                             current or {"tenant_id": tenant_id}))
        except Exception:
            # A workflow that will not read REFUSES (T1422). The alternative --
            # "no rules loaded, so nothing is restricted" -- is the exact shape
            # that turned a loader's raised answer back into permission.
            refuse_unreadable('validate.transitions', table=tid, row=row_id)
        return errors
    finally:
        conn.close()
