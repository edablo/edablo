#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2616: the list of stored files nothing uses. Synthetic names, a clock moved by hand, no
database: the queries are checked as text, the search in settings folders on real files.
Run: python3 backend/scripts/test_unused_files.py"""
import contextlib
import datetime
import io
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
import backend.pg as pg  # noqa: E402
import backend.unused_files as U  # noqa: E402
from backend.audit import PURGE_AFTER_MONTHS  # noqa: E402

FAILS = []


def check(name, cond, detail=None):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond or detail is None else "  -> %r" % (detail,)))
    if not cond:
        FAILS.append(name)


def n(i):
    return "%02d%s_%02d%s" % (i, "aB" * 15, i, "c" * 62)


D = datetime.date
OLD = datetime.datetime(2020, 1, 1, tzinfo=datetime.timezone.utc)
day0 = D(2026, 12, 25)

# 1. the period is the history setting, counted from the day a file was first seen unused
check("the period is the history the installation keeps", U.report([], set(), {}, day0)[0]["keep_months"] == PURGE_AFTER_MONTHS)
check("months are calendar months", U.months_back(D(2028, 2, 29), 12) == D(2027, 2, 28) and U.months_back(D(2026, 1, 31), 2) == D(2025, 11, 30))
files = [(n(1), 100, OLD, "image/png"), (n(2), 50, OLD, "application/pdf")]
ready, waiting, seen = U.classify(files, {n(2)}, {}, day0)
check("just removed: waits, however old the upload is", not ready and [f[0] for f in waiting] == [n(1)])
check("a used file is in neither list", len(seen) == 1)
year = D(2027, 12, 25)
check("one day before the period ends: still waits", not U.classify(files, {n(2)}, seen, year - datetime.timedelta(days=1))[0])
check("on the last day of the period: listed", [f[0] for f in U.classify(files, {n(2)}, seen, year)[0]] == [n(1)])
back = U.classify(files, {n(1), n(2)}, seen, D(2027, 6, 1))[2]
check("used again: the date is forgotten", back == {})
check("... and the period starts over", not U.classify(files, {n(2)}, back, year)[0])
young = [(n(3), 1, datetime.datetime(2027, 11, 1, tzinfo=datetime.timezone.utc), "x")]
check("a file uploaded within the period is never ready", not U.classify(young, set(), {U._key(n(3)): "2020-01-01"}, year)[0])
check("an upload without a date is never ready", not U.classify([(n(3), 1, None, "x")], set(), {U._key(n(3)): "2020-01-01"}, year)[0])
check("a longer history keeps files longer", not U.classify(files, {n(2)}, seen, year, months=24)[0])

# 2. the queries look at every table and at every type that can hold text
cols = [("public", "database_table_1", "field_1", "jsonb"), ("public", "database_table_1", "id", "int4"),
        ("snap_1", "database_table_1", "field_1", "jsonb"), ("panel", "audit_log", "changes", "jsonb"),
        ("public", "core_action", "params", "json"), ("panel", "ai_chat", "parts", "bytea"), ("x", 'o"dd', 'c"1', "citext"),
        ("public", "core_userfile", "unique", "varchar"), ("panel", "tenant_file_names", "name", "text"), ("public", "nums", "a", "int8")]
q = dict(U.table_queries(cols))
check("cells, snapshots, history, undo and chats are searched",
      set(q) == {("public", "database_table_1"), ("snap_1", "database_table_1"), ("panel", "audit_log"), ("public", "core_action"), ("panel", "ai_chat"), ("x", 'o"dd')}, set(q))
check("odd names are quoted", '"x"."o""dd"' in q[("x", 'o"dd')] and '"c""1"::text' in q[("x", 'o"dd')])
check("binary columns are searched too", "encode(\"parts\", 'escape')" in q[("panel", "ai_chat")])
check("a very wide table is asked in parts", len(U.table_queries([("p", "w", "c%d" % i, "text") for i in range(170)])) == 3)
check("only SELECT", all(s.startswith("SELECT ") for s in q.values()))

ids = U.id_queries([("public", "form", "cover_id", "int4"), ("snap_1", "form", "cover_id", "int4"), ("public", "form", "x", "int4"),
                    ("public", "other", "cover_id", "int4")], [("form", "cover_id")])
check("a file used by its id counts, also in a snapshot", [k for k, _ in ids] == [("public", "form"), ("snap_1", "form")] and '"cover_id"' in ids[0][1])

# 3. the settings folders
check("there is a folder to search without LIVE's settings beside it (own installation, LIVE)",
      U._default_folders() and all(isinstance(d, str) for d in U._default_folders()), U._default_folders())
with tempfile.TemporaryDirectory() as tmp:
    os.makedirs(os.path.join(tmp, "acme", "live", ".history", "p"))
    with open(os.path.join(tmp, "acme", "live", "page.json"), "w") as fh:
        json.dump({"widgets": [{"config": {"fileName": n(5) + ".png"}}]}, fh)
    with open(os.path.join(tmp, "acme", "live", ".history", "p", "1.json"), "w") as fh:
        fh.write("x" * (U._CHUNK - 40) + n(6) + "y" * 10)
    open(os.path.join(tmp, "old.zip"), "w").close()
    got, packed = U.names_in_folder(tmp)
    check("a page, and an old version across a read border, count as use", got == {n(5), n(6)}, got)
    # T2624: a linked folder (one that leads back into itself too) and packed files are searched
    import bz2, gzip, zipfile
    with tempfile.TemporaryDirectory() as far, tempfile.TemporaryDirectory() as box:
        with open(os.path.join(far, "p.json"), "w") as fh:
            fh.write(n(7))
        os.symlink(far, os.path.join(box, "linked"))
        os.symlink(box, os.path.join(far, "back"))
        check("a linked folder is searched, once", U.names_in_folder(box) == ({n(7)}, 0), U.names_in_folder(box))
        with gzip.open(os.path.join(box, "a.json.gz"), "wt") as fh:
            fh.write(n(8))
        with bz2.open(os.path.join(box, "b.bz2"), "wt") as fh:
            fh.write(n(9))
        with zipfile.ZipFile(os.path.join(box, "c.zip"), "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("x/page.json", n(10))
        check("the names inside packed files are found", U.names_in_folder(box) == ({n(7), n(8), n(9), n(10)}, 0), U.names_in_folder(box))
        for bad in ("d.bz2", "e.gz", "f.xz", "g.age"):
            with open(os.path.join(box, bad), "w") as fh:
                fh.write("not really packed")
        check("what cannot be opened is counted", U.names_in_folder(box)[1] == 4, U.names_in_folder(box)[1])
    check("packed files are reported, not passed over", packed == 1)

    # 4. the whole run on a made-up database
    class Cur:
        def __init__(self, broken): self.broken, self.rows = broken, []
        def __enter__(self): return self
        def __exit__(self, *a): return False

        def execute(self, sql, params=None):
            Conn.said.append(sql)
            if sql == U.CHECK_SQL:
                self.rows = [Conn.check]
            elif sql.startswith(("SET LOCAL", "SAVEPOINT", "ROLLBACK", "RELEASE")):
                self.rows = []
            elif sql == U.FILES_SQL:
                self.rows = [(n(i), 1048576, OLD, "image/png") for i in (1, 2, 5)]
            elif sql == U.COLUMNS_SQL:
                self.rows = cols[:1]
            elif sql == U.REFS_SQL:
                self.rows = []
            elif self.broken:
                raise RuntimeError("permission denied for a table with client words")
            else:
                self.rows = [(n(1),)]

        def fetchall(self): return self.rows
        def fetchone(self): return self.rows[0]

    class Conn:
        broken, session, check, said = False, None, (16, True), []
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def set_session(self, **k): Conn.session = k
        def cursor(self): return Cur(Conn.broken)
        def close(self): pass

    pg.pg_connect = lambda **k: Conn()
    U._default_folders = lambda: [tmp]
    state = os.path.join(tmp, "seen.state")

    def run(*args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = U.main(["--state", state, *args])
        return rc, out.getvalue(), err.getvalue()

    rc, out, _ = run("--json")
    r = json.loads(out)
    check("cell and page use are joined: one of three is unused", rc == 0 and r["unused"]["files"] == 1 and r["unused"]["bytes"] == 1048576, r)
    check("the database is opened read only, with one view of the data", Conn.session == {"isolation_level": "REPEATABLE READ", "readonly": True})
    order = [w.split()[0] for w in Conn.said if w != U.CHECK_SQL]
    check("limits first, then each table inside a savepoint that is rolled back (its locks go)",
          order == ["SET", "SET", "SELECT", "SELECT", "SELECT", "SAVEPOINT", "SELECT", "ROLLBACK", "RELEASE"], order)
    for bad, why in (((U._LOCKS_MAX + 1, True), "locks held at once"), ((16, False), "changed during the search"), ((16, None), "changed during the search")):
        Conn.check = bad
        rc, out, err = run()
        check("no list: " + why, rc == 1 and out == "" and why in err, err)
    Conn.check = (16, True)
    check("a plain list writes nothing", not os.path.exists(state))
    rc, out, _ = run("--record")
    kept = open(state).read()
    check("--record keeps a date, and no file name", rc == 0 and n(2) not in kept and U._key(n(2)) in kept)
    check("no file name in the report", "aBaB" not in out and "Used nowhere today" in out, out)
    Conn.broken = True
    rc, out, err = run("--record")
    check("a table that cannot be read: no list, dates untouched", rc == 1 and out == "" and open(state).read() == kept)
    check("... and the message has no words of the database", "client words" not in err and "database_table_1" in err, err)
    Conn.broken = False
    rc, out, err = run("--dir", os.path.join(tmp, "missing"))
    check("a folder that is not there: no list", rc == 1 and out == "", err)

src = open(U.__file__, encoding="utf-8").read()
check("there is no deletion in the list", not any(w in src for w in ("DELETE FROM", "os.remove", "os.unlink", "rmtree", "requests.")))

# 5. the clean-up: where it refuses. (What it removes: test on a real database, ticket T2616.)
import backend.unused_files_cleanup as C  # noqa: E402

with tempfile.TemporaryDirectory() as tmp:
    media = os.path.join(tmp, "media")
    os.makedirs(os.path.join(media, "user_files"))
    seen = {"k": "2020-01-01"}

    class Tty(io.StringIO):
        def isatty(self): return True

    def refusal(env, dates=seen, stdin=None):
        keep, was = dict(os.environ), sys.stdin
        for k in ("EDABLO_MODE", "EDABLO_SELF_HOSTED", "EDABLO_MEDIA_DIR"):
            os.environ.pop(k, None)
        os.environ.update(env)
        sys.stdin = stdin or Tty()
        try:
            with contextlib.redirect_stdout(Tty()):
                return "" if C.gate(dates) == media else "?"
        except C.Refused as e:
            return str(e)
        finally:
            sys.stdin = was
            os.environ.clear()
            os.environ.update(keep)

    own = {"EDABLO_SELF_HOSTED": "1", "EDABLO_MEDIA_DIR": media}
    check("clean-up: runs on an own installation, at a terminal, with dates", refusal(own) == "", refusal(own))
    check("clean-up: refuses on our platform, also with the folder set", "own installation" in refusal({"EDABLO_MEDIA_DIR": media}))
    check("clean-up: refuses where the service was not given the files", "docker compose run" in refusal({"EDABLO_SELF_HOSTED": "1"}))
    check("clean-up: refuses when the files are elsewhere", "S3" in refusal(dict(own, EDABLO_MEDIA_DIR=tmp)))
    check("clean-up: refuses without a terminal", "terminal" in refusal(own, stdin=io.StringIO()))
    check("clean-up: refuses without recorded dates", "--record" in refusal(own, dates={}))
    odd = [(1, n(1), "png", 3), (2, n(2), "../../x", 3), (3, n(3), "png", 3), (4, n(4), "png", 3)]
    for i, size in ((1, 3), (3, 4)):
        with open(os.path.join(media, "user_files", n(i) + ".png"), "w") as fh:
            fh.write("x" * size)
    check("clean-up: a file with another size, a path in its name or not on the disk is left alone", list(C.on_disk(media, odd)) == [1])
    look, U.look = U.look, lambda conn, folders: ([], set(), 2)
    try:
        C._ready(lambda: type("X", (), {"close": lambda s: None})(), [], seen)
        said = ""
    except C.Refused as e:
        said = str(e)
    U.look = look
    check("clean-up: refuses while a packed file could not be searched", said.startswith("2 packed files"), said)
    env = dict(os.environ)
    pg.pg_connect = lambda **k: 1 / 0
    os.environ.pop("EDABLO_SELF_HOSTED", None)
    os.environ.pop("EDABLO_MODE", None)
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        rc = U.main(["--clean-up"])
    check("clean-up: refused before the database is opened", rc == 1 and "Nothing was deleted" in err.getvalue(), err.getvalue())

print("\n%s" % ("FAILED: %s" % FAILS if FAILS else "all passed"))
sys.exit(1 if FAILS else 0)
