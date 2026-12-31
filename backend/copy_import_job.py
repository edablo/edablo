# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2436 stage 3 -- the upload of a copy: its file, its state, and the process that puts it
into the company (python3 -m backend.copy_import_job <id>).

The browser opens the copy with the private key and sends the plain .zip over TLS, in
parts. Here it lies in a folder only the service can read (0700) and is deleted as soon as
the upload ends, one way or the other, or after a day.

  uploading -> checking -> checked -> queued -> running -> done -> undoing -> undone
  cancelled, failed (nothing left behind), leftover (undo could not remove everything: again)

A process that dies half way is undone by the next sweep: the journal in the row says what
it had made.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import traceback

from . import copy_store as store
from .copy_package import CopyError
from .copy_restore_text import parts, say

PART = 16 * 1024 * 1024
KEEP_H = 24
_FOLDER = re.compile(r"upload-(\d+)")
_COLS = ("id", "status", "stage", "done", "total", "preview", "report", "error", "backup", "snapshot_id",
         "created_by", "created_at", "finished_at")
_BUSY = ("checking", "queued", "running", "undoing")


def _ensure(cur):
    store.ensure_tables(cur)
    store.ensure_once("copy_uploads", _ddl)


def _ddl(cur):
    cur.execute("""CREATE TABLE IF NOT EXISTS panel.copy_uploads (
        id bigserial PRIMARY KEY, tenant_id text NOT NULL, status text NOT NULL DEFAULT 'uploading',
        stage text NOT NULL DEFAULT '', done bigint NOT NULL DEFAULT 0, total bigint NOT NULL DEFAULT 0,
        size_bytes bigint NOT NULL, data_root text NOT NULL, preview jsonb, report jsonb, journal jsonb, error text,
        backup boolean, snapshot_id bigint, created_by text NOT NULL, created_at timestamptz NOT NULL DEFAULT now(),
        heartbeat_at timestamptz NOT NULL DEFAULT now(), finished_at timestamptz)""")


def _run(fn):
    conn = store._conn()
    try:
        with conn, conn.cursor() as cur:
            _ensure(cur)
            return fn(cur)
    finally:
        conn.close()


def _row(r):
    d = dict(zip(_COLS, r))
    for k in ("created_at", "finished_at"):
        d[k] = d[k].isoformat() if d[k] else None
    d["error_parts"] = parts(d["error"])        # for the reader's language; None: show `error`
    return d


def folder(upload_id):
    return os.path.join(store.copies_dir(), "upload-%d" % int(upload_id))


def _zip(upload_id):
    return os.path.join(folder(upload_id), "copy.zip")


def attachment_path(upload_id, name):
    """The name comes from a file somebody sent: on the disk it is only a number."""
    return os.path.join(folder(upload_id), "a-" + hashlib.sha256(name.encode()).hexdigest())


def latest(tenant_id):
    sweep()

    def read(cur):
        cur.execute(f"SELECT {', '.join(_COLS)} FROM panel.copy_uploads WHERE tenant_id = %s "
                    "ORDER BY id DESC LIMIT 1", (tenant_id,))
        r = cur.fetchone()
        return _row(r) if r else None
    return _run(read)


def begin(tenant_id, login, data_root, size):
    if size <= 0:
        raise ValueError("The file is empty")
    store.check_space(size)

    def insert(cur):
        cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", ("edablo.upload." + tenant_id,))
        cur.execute("SELECT 1 FROM panel.copy_uploads WHERE tenant_id = %s AND status = ANY(%s)", (tenant_id, list(_BUSY)))
        if cur.fetchone():
            raise store.CopyBusy(say("copy_restore_busy"))
        cur.execute("UPDATE panel.copy_uploads SET status = 'cancelled', finished_at = now() "
                    "WHERE tenant_id = %s AND status IN ('uploading', 'checked')", (tenant_id,))
        cur.execute("INSERT INTO panel.copy_uploads (tenant_id, size_bytes, data_root, created_by) "
                    "VALUES (%s,%s,%s,%s) RETURNING id", (tenant_id, size, data_root, login))
        return cur.fetchone()[0]
    new = _run(insert)
    os.mkdir(folder(new), 0o700)
    sweep()
    return new


def _get(tenant_id, upload_id, *statuses):
    def read(cur):
        cur.execute("SELECT status, size_bytes, preview FROM panel.copy_uploads WHERE id = %s AND tenant_id = %s",
                    (upload_id, tenant_id))
        return cur.fetchone()
    r = _run(read)
    if not r:
        raise LookupError(say("copy_restore_missing"))
    if r[0] not in statuses:
        raise store.CopyBusy("This is not possible now")
    return r


def put_part(tenant_id, upload_id, offset, data, name=None):
    """Write `data` at `offset`. A part sent twice lands in the same place."""
    status, size, preview = _get(tenant_id, upload_id, "checked" if name else "uploading")
    if name:
        if name not in (preview or {}).get("attachments_missing", []):
            raise ValueError("The copy does not refer to this attachment")
        path, size = attachment_path(upload_id, name), None
        store.check_space(len(data))
    else:
        path = _zip(upload_id)
        store.check_space(len(data))      # T2734: other uploads may have come since it began
    if offset < 0 or (size is not None and offset + len(data) > size):
        raise ValueError("The file is longer than announced")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT, 0o600)
    with os.fdopen(fd, "wb") as f:
        have = os.fstat(fd).st_size
        if offset > have:
            raise ValueError("A part is missing")
        f.seek(offset)
        f.write(data)
        f.truncate()


def still_missing(tenant_id, upload_id):
    preview = _get(tenant_id, upload_id, "checked")[2]
    preview["attachments_missing"] = [n for n in preview["attachments_missing"]
                                      if not os.path.isfile(attachment_path(upload_id, n))]
    _run(lambda cur: cur.execute("UPDATE panel.copy_uploads SET preview = %s WHERE id = %s AND status = 'checked'",
                                 (json.dumps(preview), upload_id)))
    return len(preview["attachments_missing"])


def check(tenant_id, upload_id, size):
    """`size`: what the browser sent; it knew only the encrypted size at the beginning."""
    _get(tenant_id, upload_id, "uploading")
    if not os.path.isfile(_zip(upload_id)) or os.path.getsize(_zip(upload_id)) != size:
        raise ValueError("The file did not arrive completely")
    _move(upload_id, "uploading", "checking")


def start(tenant_id, upload_id, backup, confirmed):
    from .copy_import_ops import ImportOps
    _get(tenant_id, upload_id, "checked")
    here = ImportOps(tenant_id, "").has_data()
    if here and not backup and not confirmed:
        raise PermissionError("This company already has data. Confirm that you want no copy of it first.")
    _move(upload_id, "checked", "queued", backup=bool(backup and here))      # an empty company: nothing to copy


def undo(tenant_id, upload_id):
    status = _get(tenant_id, upload_id, "done", "leftover")[0]
    _move(upload_id, status, "undoing", error=None)


def cancel(tenant_id, upload_id):
    _get(tenant_id, upload_id, "uploading", "checked")
    _run(lambda cur: cur.execute("UPDATE panel.copy_uploads SET status = 'cancelled', finished_at = now() "
                                 "WHERE id = %s AND status IN ('uploading', 'checked')", (upload_id,)))
    _clean(upload_id)


def _move(upload_id, old, new, **cols):
    sets = "".join(f", {k} = %s" for k in cols)
    n = _run(lambda cur: (cur.execute("UPDATE panel.copy_uploads SET status = %s, stage = '', done = 0, total = 0, "
                                      "heartbeat_at = now()" + sets + " WHERE id = %s AND status = %s",
                                      (new, *cols.values(), upload_id, old)), cur.rowcount)[1])
    if n != 1:
        raise store.CopyBusy("This is not possible now")
    _spawn(upload_id)


def _spawn(upload_id):
    p = subprocess.Popen([sys.executable, "-m", "backend.copy_import_job", str(int(upload_id))], cwd=store.ROOT,
                         stdin=subprocess.DEVNULL)
    threading.Thread(target=p.wait, daemon=True, name="upload-%s" % upload_id).start()


def update(upload_id, **cols):
    sets = "".join(f", {k} = %s" for k in cols)
    _run(lambda cur: cur.execute("UPDATE panel.copy_uploads SET heartbeat_at = now()" + sets + " WHERE id = %s",
                                 (*cols.values(), upload_id)))


def _finish(upload_id, status, **cols):
    update(upload_id, status=status, stage="", finished_at=datetime.datetime.now(datetime.timezone.utc), **cols)


def _left(left):
    return say("copy_restore_leftover", what="; ".join(left)[:400])


def _end(upload_id, tenant, login, status, **cols):
    from .audit import log_change
    _finish(upload_id, status, **cols)
    log_change("copy.upload_result", None, None, {"upload_id": upload_id, "result": status},
               current={"tenant_id": tenant, "session": {"login": login}})


def _clean(upload_id):
    if os.path.isdir(folder(upload_id)):
        shutil.rmtree(folder(upload_id))


def sweep():
    """Uploads whose process died, and files nobody needs. The beta process touches only its
    test companies: an undo writes to the company's data (store.served_tenants)."""
    names = os.listdir(store.copies_dir())
    mine = store.served_tenants()
    only, who = ("", ()) if mine is None else (" AND tenant_id = ANY(%s)", (sorted(mine),))

    def dead(cur):
        cur.execute("UPDATE panel.copy_uploads SET status = 'cancelled', finished_at = now() WHERE "
                    "status IN ('uploading', 'checked') AND created_at < now() - make_interval(hours => %s)" + only,
                    (KEEP_H, *who))
        cur.execute("UPDATE panel.copy_uploads SET status = 'failed', finished_at = now(), "
                    "error = %s WHERE status = 'checking' "
                    "AND heartbeat_at < now() - make_interval(mins => %s)" + only, (say("copy_restore_restarted_check"), store.STALE_MIN, *who))
        cur.execute("UPDATE panel.copy_uploads SET status = 'undoing', heartbeat_at = now(), "
                    "error = %s WHERE "
                    "status IN ('queued', 'running', 'undoing') AND heartbeat_at < now() - make_interval(mins => %s)"
                    + only + " RETURNING id", (say("copy_restore_restarted"), store.STALE_MIN, *who))
        again = [r[0] for r in cur.fetchall()]
        cur.execute("SELECT id, tenant_id, status IN ('uploading', 'checking', 'checked', 'queued', 'running') FROM panel.copy_uploads")
        return again, {i for i, t, busy in cur.fetchall() if busy or (mine is not None and t not in mine)}
    again, keep = _run(dead)
    for i in again:
        _spawn(i)
    for n in names:
        m = _FOLDER.fullmatch(n)
        if m and int(m.group(1)) not in keep:
            _clean(int(m.group(1)))


# ── the process ──────────────────────────────────────────────────────────────

def backup_now(tenant_id, login, data_root):
    """A snapshot with the pages in it, looked at before anything else happens."""
    from . import snapshot_manager as sm
    from .copy_freeze import has_files
    from .platform_tables import hidden_table_ids
    from .tenant_manager import tenant_app_ids
    made = sm.create_snapshot(tenant_id, sm.BEFORE_COPY, login, data_root=data_root)

    def look(cur):
        cur.execute("SELECT schema_name FROM panel.snapshots WHERE id = %s AND tenant_id = %s AND status = 'ready'",
                    (made["id"], tenant_id))
        r = cur.fetchone()
        if not r or not has_files(cur, r[0]):
            return False
        cur.execute("SELECT count(*) FROM public.database_table t WHERE t.database_id = ANY(%s) AND NOT t.trashed "
                    "AND t.id <> ALL(%s) "              # the platform's own: in no snapshot
                    "AND NOT EXISTS (SELECT 1 FROM information_schema.tables i WHERE i.table_schema = %s "
                    "AND i.table_name = 'database_table_' || t.id)",
                    ([int(a) for a in tenant_app_ids(tenant_id)], sorted(hidden_table_ids(tenant_id)), r[0]))
        return cur.fetchone()[0] == 0
    if not _run(look):
        sm.delete_snapshot(tenant_id, made["id"])      # never left in the list as a good one
        raise CopyError(say("copy_restore_no_backup"))
    return made["id"]


def run(upload_id, ops=None):
    from .channel_ctx import set_data_root_override
    from .copy_import import Importer, Package, undo as undo_import
    from .copy_import_ops import ImportOps

    def read(cur):
        cur.execute("SELECT tenant_id, status, data_root, created_by, backup, journal, error "
                    "FROM panel.copy_uploads WHERE id = %s", (upload_id,))
        return cur.fetchone()
    tenant, status, root, login, backup, journal, error = _run(read)
    set_data_root_override(os.path.dirname(root))         # the folder the request saw (beta channel)
    stop = threading.Event()

    def beat():
        while not stop.wait(20):
            try:
                update(upload_id)
            except Exception as e:  # noqa: BLE001 -- one missed beat is not the end of the job
                print("[upload] heartbeat: %s" % type(e).__name__, flush=True)
    threading.Thread(target=beat, daemon=True).start()
    last = [0.0]

    def progress(stage, done, total):
        import time
        if done == total or time.monotonic() - last[0] > 2:
            last[0] = time.monotonic()
            update(upload_id, stage=stage, done=done, total=total)

    def save(j):
        update(upload_id, journal=json.dumps(j))

    def attachment(name):
        path = attachment_path(upload_id, name)
        return open(path, "rb") if os.path.isfile(path) else None
    j = journal or {}
    try:
        if status == "checking":
            pkg = Package(_zip(upload_id))
            pkg.verify(lambda d, t: progress("check", d, t))
            ops = ops or ImportOps(tenant, login)
            update(upload_id, status="checked", stage="", preview=json.dumps({**pkg.preview(), "has_data": ops.has_data()}))
            return
        ops = ops or ImportOps(tenant, login)
        if status == "undoing":
            left = undo_import(j, ops, root)
            _end(upload_id, tenant, login, "leftover" if left else "failed" if error else "undone",
                 error=_left(left) if left else error)
            return
        update(upload_id, status="running", stage="backup")
        if backup:
            update(upload_id, snapshot_id=backup_now(tenant, login, root))
        pkg = Package(_zip(upload_id))
        report = Importer(pkg, ops, root, j, save=save, progress=progress, attachment=attachment,
                          label=(pkg.manifest.get("snapshot_at") or "copy")[:10]).run()
        _end(upload_id, tenant, login, "done", report=json.dumps(report))
    except Exception as e:  # noqa: BLE001 -- whatever happened: undo, and say it in the row
        # the kind and the place only: the message may quote a value of the customer
        at = traceback.extract_tb(e.__traceback__)[-1]
        print("[upload] %d failed: %s at %s:%d" % (upload_id, type(e).__name__, os.path.basename(at.filename), at.lineno), flush=True)
        reason = str(e) if isinstance(e, (CopyError, ValueError)) else say("copy_restore_failed", kind=type(e).__name__)
        left = undo_import(j, ops, root) if j else []
        _end(upload_id, tenant, login, "leftover" if left else "failed",
             error="%s %s" % (reason[:300], _left(left) if left else say("copy_restore_unchanged")))
    finally:
        stop.set()
        if status != "checking" or _run(read)[1] != "checked":
            _clean(upload_id)


if __name__ == "__main__":
    run(int(sys.argv[1]))
