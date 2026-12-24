# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/ai_chat_files.py -- T2578: files a person hands to the data assistant in the chat.
#
# The upload itself is the panel's own (router_files.store_upload: the same size limit, the
# same handling of types, the same storage). What is added here is WHO uploaded it:
#   panel.ai_chat_files (tenant_id, login, name, visible_name, size, uploaded_at)
# The assistant puts a file into a record through a card like any other change
# (ai_file_ops, action attach_files). The stored name of a file is not a secret and not a
# right: a step that claims "this file came from the chat" is believed only when this table
# says that THIS person uploaded it in THIS workspace -- when it is proposed, whoever sent
# the proposal, and again when Apply is clicked.
#
# A person may upload here only when there is a file field they may write (T1556: a role
# that may add no files gets no storage). Retention: as the conversations.
import json
import mimetypes

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from .audit import PURGE_AFTER_MONTHS
from .deps import get_current_user
from .observability.swallow import swallow
from .pg import pg_connect

router = APIRouter(prefix="/api/ai-builder/assistant", tags=["ai-assistant"])

TABLE = "panel.ai_chat_files"
MAX_PER_MESSAGE = 10
_RECENT = 200        # how far back a file is found by the name people see
_DDL_DONE = False


def _conn():
    return pg_connect(connect_timeout=6)


def _ensure(cur):
    global _DDL_DONE
    if _DDL_DONE:
        return
    cur.execute("CREATE SCHEMA IF NOT EXISTS panel")
    cur.execute(f"CREATE TABLE IF NOT EXISTS {TABLE} ("
                "  tenant_id    TEXT        NOT NULL,"
                "  login        TEXT        NOT NULL,"
                "  name         TEXT        NOT NULL,"
                "  visible_name TEXT        NOT NULL,"
                "  size         BIGINT,"
                "  uploaded_at  TIMESTAMPTZ NOT NULL DEFAULT now(),"
                "  PRIMARY KEY (tenant_id, login, name))")
    _DDL_DONE = True


def who(current):
    """(tenant, login) the files belong to, or (tenant, None)."""
    login = ((current.get("session") or {}).get("login") or "").strip().lower()
    return str(current.get("tenant_id") or ""), login or None


def _shown(name):
    """A file name as one printable line; the part before the ending is cut first."""
    from .proposal_files import MAX_NAME
    s = "".join(c for c in str(name or "") if c.isprintable()).strip() or "file"
    if len(s) <= MAX_NAME:
        return s
    stem, dot, end = s.rpartition(".")
    return stem[:MAX_NAME - len(end) - 1] + dot + end if dot and len(end) <= 10 else s[:MAX_NAME]


def remember(current, stored, original):
    """Record one upload; returns {name, visible_name, size}."""
    tenant, login = who(current)
    out = {"name": stored["name"], "visible_name": _shown(original), "size": stored.get("size")}
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            _ensure(cur)
            cur.execute(f"INSERT INTO {TABLE} (tenant_id, login, name, visible_name, size) VALUES (%s,%s,%s,%s,%s) "
                        "ON CONFLICT (tenant_id, login, name) DO UPDATE SET visible_name = EXCLUDED.visible_name, "
                        "uploaded_at = now()", (tenant, login, out["name"], out["visible_name"], out["size"]))
    finally:
        conn.close()
    return out


def _rows(current, where, args, limit):
    tenant, login = who(current)
    if not login:
        return []
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            _ensure(cur)
            cur.execute(f"SELECT name, visible_name, size FROM {TABLE} WHERE tenant_id = %s AND login = %s{where} "
                        "ORDER BY uploaded_at DESC LIMIT %s", (tenant, login) + args + (limit,))
            return [{"name": r[0], "visible_name": r[1], "size": r[2]} for r in cur.fetchall()]
    finally:
        conn.close()


def owned(current, names):
    """{stored name: {name, visible_name}} of those of `names` this person uploaded here."""
    names = sorted({n for n in names if isinstance(n, str)})
    if not names:
        return {}
    return {f["name"]: {"name": f["name"], "visible_name": f["visible_name"]}
            for f in _rows(current, " AND name = ANY(%s)", (names,), len(names))}


def recent(current):
    """This person's uploads, the newest first."""
    return _rows(current, "", (), _RECENT)


def pick(current, wanted, where, reasons):
    """The uploads the model named (the name people see, or the stored one), or None."""
    from .ai_file_ops import MAX_FILES, content_key
    names = [wanted] if isinstance(wanted, str) else wanted
    if not isinstance(names, list) or not names or len(names) > MAX_FILES:
        reasons.append("%s: files must be a list of 1 to %d names of files the person attached in this chat" % (where, MAX_FILES))
        return None
    have, out, ok = recent(current), [], True
    for n in names:
        n = str(n).strip()
        hits = [f for f in have if f["name"] == n] or [f for f in have if f["visible_name"].casefold() == n.casefold()]
        if len({content_key(f["name"]) for f in hits}) == 1:   # one content, uploaded twice: the newest
            if hits[0] not in out:
                out.append(hits[0])
            continue
        ok = False
        reasons.append("%s: the person attached %d different files named '%s' -- name the one you mean by its `file` value"
                       % (where, len(hits), n) if hits else
                       "%s: the person attached no file '%s' in the chat -- ask them to attach it with the paperclip" % (where, n))
    return [{"name": f["name"], "visible_name": f["visible_name"]} for f in out] if ok else None


def attached(current, names, mode):
    """The files of one chat message, checked: 422 for anything this person did not upload."""
    def no(message):
        raise HTTPException(422, {"code": "internal", "message": message})
    if not names:
        return []
    if mode != "ask":
        no("Files can be attached in Ask mode only.")
    names = list(dict.fromkeys(names))
    if len(names) > MAX_PER_MESSAGE:
        no("At most %d files can go with one message." % MAX_PER_MESSAGE)
    have = {f["name"]: f for f in _rows(current, " AND name = ANY(%s)", (names,), len(names))}
    if len(have) != len(names):
        no("An attached file is not there any more. Remove it and attach it again.")
    return [have[n] for n in names]


def _about(f):
    """One file as the model reads it: the names, the type its ending stands for, the size."""
    size = f.get("size")
    out = {"name": f.get("visible_name"), "file": f["name"],
           "type": mimetypes.guess_type(str(f.get("visible_name") or f["name"]))[0] or "unknown"}
    if isinstance(size, int):
        out["size"] = "%.1f MB" % (size / 1048576) if size >= 1048576 else "%.1f KB" % (size / 1024) if size >= 1024 else "%d bytes" % size
    return out


def note(files):
    """What the model reads about the files of a message. The names are JSON: a name is
    text somebody typed and must not read as a line of this note."""
    files = [f for f in files or [] if isinstance(f, dict) and f.get("name")]
    if not files:
        return ""
    return ("\n\n[Attached by the person to this message, not in any record yet; edablo_file (without table and id) reads what is inside: "
            + json.dumps([_about(f) for f in files], ensure_ascii=False) + "]")


def may_attach(current):
    """Is there any file field this person may write?"""
    from . import ai_data_tools as dt
    from .permissions import edit_blocked_cols_for_request
    for tid in dt._tables(current):
        files = [f for f in dt._fields(current, tid) if f.get("uidt") == "Attachment"]
        if files and {str(f.get("id")) for f in files} - set(edit_blocked_cols_for_request(current, tid) or ()):
            return True
    return False


def purge_old():
    """Retention like the conversations. Returns rows dropped; never raises. The stored
    files stay: a record may hold them."""
    try:
        conn = _conn()
        try:
            with conn, conn.cursor() as cur:
                _ensure(cur)
                cur.execute(f"DELETE FROM {TABLE} WHERE uploaded_at < now() - make_interval(months => %s)",
                            (PURGE_AFTER_MONTHS,))
                return cur.rowcount
        finally:
            conn.close()
    except Exception:   # noqa: BLE001 -- psycopg2/OS errors
        swallow("ai_chat_files.purge_old")
        return 0


def _gate(current):
    """Who may upload here: a person who may use Ask now, with a file field to write."""
    from .router_ai_chat import _ASK_OFF, _refuse, _require_role, modes_for
    _require_role(current, "ask")
    if "ask" not in modes_for(current):
        _refuse("disabled", _ASK_OFF)
    if not may_attach(current):
        _refuse("forbidden", "Your role may not add files to any record, so no file can be attached here.")


@router.post("/upload")
async def upload(request: Request, current=Depends(get_current_user)):
    """One file for the chat -> {name, visible_name, size}. Not in any record yet."""
    await run_in_threadpool(_gate, current)
    from .router_files import store_upload
    stored, original = await store_upload(request, current)
    return JSONResponse(await run_in_threadpool(remember, current, stored, original))
