# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2436 -- makes ONE copy, in a process of its own: python3 -m backend.copy_job <id>.

Started by copy_store.start. One at a time on the whole server (an advisory lock; the
others wait in line), at low priority. The result, good or bad, is in panel.copies;
nothing about the contents of the copy is printed or logged.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import threading
import time

from . import copy_store as store
from .age_crypt import AgeWriter
from .copy_package import CopyError, build

_LOCK = "edablo.copy.job"
_BEAT_S = 20


class _Out:
    """The encrypted file, hashed while it is written."""

    def __init__(self, path):
        self.f = os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb")
        self.sha, self.size = hashlib.sha256(), 0

    def write(self, data):
        self.f.write(data)
        self.sha.update(data)
        self.size += len(data)

    def close(self):
        self.f.flush()
        os.fsync(self.f.fileno())
        self.f.close()


def fetcher():
    """fetch(name) -> chunks of one attachment from Baserow, None when it is gone.
    Anything else that keeps failing stops the copy: it must not look complete."""
    import requests

    from .outbound_http import stored_files
    get = stored_files()

    def fetch(name):
        for attempt in range(4):
            try:
                r = get(name)
            except requests.RequestException:
                r = None
            if r is not None and r.status_code == 200:
                return read_body(r)
            if r is not None:
                r.close()
                if r.status_code in (404, 410):
                    return None
            time.sleep(2 ** attempt)
        raise CopyError("The attachments could not be read from the server. Try again later.")
    return fetch


def read_body(r):
    """The whole body, or an error: a connection cut half way is not a short file."""
    want, got = r.headers.get("Content-Length"), 0
    try:
        for c in r.iter_content(256 * 1024):
            got += len(c)
            yield c
    finally:
        r.close()
    if want is not None and int(want) != got:
        raise CopyError("An attachment could not be read completely. Try again later.")


def run(copy_id):
    os.nice(10)
    job = store.job_row(copy_id)
    if not job:
        return
    tenant, snapshot_id, own, with_files, recipient, data_root = job
    stop = threading.Event()

    def beat():
        while not stop.wait(_BEAT_S):
            try:
                store.update(copy_id)
            except Exception as e:  # noqa: BLE001 -- one missed beat is not the end of the job
                print("[copy] heartbeat: %s" % type(e).__name__, flush=True)
    threading.Thread(target=beat, daemon=True).start()
    lock = store._conn()     # conn-ok: closed in the finally below, after the whole job
    path = out = None
    made = None
    try:
        lock.autocommit = True
        with lock.cursor() as cur:
            cur.execute("SELECT pg_advisory_lock(hashtext(%s))", (_LOCK,))
        store.sweep()
        if not store.update(copy_id, status="running", stage="snapshot"):
            return
        from . import snapshot_manager as sm
        from .file_tokens import owned_names
        from .platform_tables import hidden_table_ids
        from .tenant_manager import tenant_app_ids
        from .version import APP_VERSION
        if own:
            made = sm.create_snapshot(tenant, "", "copy", kind="copy", data_root=data_root)["id"]
            snapshot_id = made
            store.update(copy_id, snapshot_id=made)
        conn = store._conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT schema_name, created_at, size_bytes FROM panel.snapshots "
                            "WHERE id = %s AND tenant_id = %s AND status = 'ready'", (snapshot_id, tenant))
                snap = cur.fetchone()
            if not snap:
                raise CopyError("The snapshot was deleted before the copy was finished.")
            store.check_space(snap[2])
            name = store.new_file_name(copy_id)
            path = os.path.join(store.copies_dir(), name)
            out = _Out(path)
            enc, last = AgeWriter(out, recipient), [0.0]

            def progress(stage, done, total):
                if done == total or time.monotonic() - last[0] > 2:
                    last[0] = time.monotonic()
                    store.update(copy_id, stage=stage, done=done, total=total)
            m = build(conn, enc, schema=snap[0], tenant_id=tenant, app_ids=tenant_app_ids(tenant),
                      hidden=hidden_table_ids(tenant), snapshot_at=snap[1].isoformat(timespec="seconds"),
                      fetch=fetcher(), with_files=with_files, progress=progress,
                      check_space=store.check_space, version=APP_VERSION,
                      owned=lambda names: owned_names(tenant, names),
                      on_files=lambda sizes: store.update(copy_id, attachments=json.dumps(sizes)))
        finally:
            conn.close()
        enc.close()
        out.close()
        summary = {"tables": len(m["tables"]), "rows": sum(t["rows"] for t in m["tables"]),
                   "attachments": m["attachments"]["count"], "missing": len(m["attachments"]["missing"]),
                   "interfaces": m["interfaces_included"], "automations": m["automations"]["included"],
                   "automation_count": m["automations"]["count"], "webhooks_removed": len(m["webhooks_removed"]),
                   "warnings": len(m["warnings"]), "snapshot_at": m["snapshot_at"]}
        if store.finish(copy_id, file_name=name, size=out.size, sha=out.sha.hexdigest(), summary=summary):
            path = None                       # it belongs to the list now
        store.sweep()
    except Exception as e:  # noqa: BLE001 -- whatever happened, the row has to say it
        print("[copy] %d failed: %s" % (copy_id, type(e).__name__), flush=True)
        store.finish(copy_id, error=str(e) if isinstance(e, (CopyError, ValueError))
                     else "The copy could not be made (%s)." % type(e).__name__)
    finally:
        if path and os.path.exists(path):
            os.remove(path)
        if made is not None:
            sm.delete_snapshot(tenant, made)
        stop.set()
        lock.close()


if __name__ == "__main__":
    run(int(sys.argv[1]))
