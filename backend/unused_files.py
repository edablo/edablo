# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2616 -- stored files that nothing uses any more: a LIST, counts and size only.

    python3 -m backend.unused_files                    list, nothing is written
    python3 -m backend.unused_files --record           ... and remember the dates (below)
    python3 -m backend.unused_files --dir /other/data  scan one more settings folder
    python3 -m backend.unused_files --clean-up         remove what is ready: own installations
                                                       only, unused_files_cleanup.py

THERE IS NO DELETION IN THIS FILE, on purpose (the maintainer, 2026-12-25): on our servers it only
lists. The report has no file names, only counts, sizes and kinds.

WHAT COUNTS AS USED. Not a list of places somebody has to keep complete, but the opposite:
a stored name found ANYWHERE counts. Baserow calls a file <32 characters>_<sha256>.<ending>,
a shape nothing else has, so it is searched for
  * in every column that can hold text, of every table of every schema of the database:
    cells of all companies, trash (a trashed row stays in its table), undo, row history,
    snapshots (schemas of their own), change history, chats, proposals, templates, avatars,
    and whatever a later version adds, also for rows n8n or the database API wrote;
  * in every file of the settings folders: pages, layouts, logos, their versions.
Baserow itself points at some files by the id of their row instead (cover and logo of a form,
pictures of an application): every column with a foreign key to core_userfile, and the column
of the same name in a copy of that table (a snapshot has no keys).
Left out are the two registers that name every file by definition (_REGISTERS).
A table or a folder that cannot be read ends the run without a list: "not found" must never
be the result of "not looked".

WHEN. The maintainer, 2026-12-25: a file stays as long as its record can still be brought back, so
the period IS the history the installation keeps, audit.PURGE_AFTER_MONTHS, not a second
number. No database says when a file was last used (the history drops the contents of a
deleted row after 14 days), so --record writes down the day a file was first seen unused.
It is `ready` when that day AND its upload lie a whole period back; a file that is used
again starts over. The first recorded run can therefore call nothing ready.
"""
import argparse
import bz2
import calendar
import datetime
import gzip
import hashlib
import json
import lzma
import os
import re
import sys
import zipfile
import zlib

from .audit import PURGE_AFTER_MONTHS

NAME = r"[0-9A-Za-z]{32}_[0-9a-f]{64}"
_NAME_B = re.compile(NAME.encode())
_NAME_LEN = 97
_REGISTERS = ("core_userfile", "tenant_file_names", "public_form_file_names")
# Types that cannot hold a name. Everything else is read as text, so an unknown type is searched.
_PLAIN = ("int2", "int4", "int8", "float4", "float8", "numeric", "bool", "date", "time", "timetz",
          "timestamp", "timestamptz", "interval", "uuid", "oid", "inet", "cidr", "money")
_PACKED = (".gz", ".zip", ".zst", ".xz", ".bz2", ".age", ".tgz", ".7z")
_CHUNK = 1 << 20
_COLS = 80            # concat_ws takes at most 100 arguments
_LOCKS_MAX = 300      # of ours at one moment: one table with its indexes needs a few dozen
_TABLE_TIMEOUT = "10min"
_LOCK_TIMEOUT = "5s"  # a table somebody is changing: do not queue, others would queue behind us


class CannotLook(RuntimeError):
    """A place could not be read, so no file may be called unused."""


COLUMNS_SQL = """
    SELECT n.nspname, c.relname, a.attname, t.typname
      FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
      JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped
      JOIN pg_type t ON t.oid = a.atttypid
     WHERE c.relkind IN ('r', 'm', 'f')
       AND n.nspname NOT IN ('pg_catalog', 'information_schema') AND n.nspname !~ '^pg_(toast|temp)'
     ORDER BY 1, 2, a.attnum"""
FILES_SQL = """SELECT "unique" || '_' || sha256_hash, size, uploaded_at, mime_type
                 FROM public.core_userfile WHERE deleted_at IS NULL"""
REFS_SQL = """SELECT c.relname, a.attname FROM pg_constraint k
      JOIN pg_class c ON c.oid = k.conrelid
      JOIN pg_attribute a ON a.attrelid = k.conrelid AND a.attnum = k.conkey[1]
     WHERE k.contype = 'f' AND k.confrelid = 'public.core_userfile'::regclass"""

# After a table was read, still under its lock. (1) How many locks we hold. (2) Is it still the
# table our snapshot knows: one that is rewritten or emptied meanwhile (a field changes its type)
# looks EMPTY to an older snapshot. pg_class answers from the snapshot, the function as of now.
CHECK_SQL = """
    SELECT (SELECT count(*) FROM pg_locks WHERE pid = pg_backend_pid()),
           (SELECT c.relfilenode = coalesce(pg_relation_filenode(c.oid), 0)
              FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
             WHERE n.nspname = %s AND c.relname = %s)"""


def _ident(name):
    return '"' + name.replace('"', '""') + '"'


def table_queries(columns):
    """((schema, table), SQL) per table: the distinct stored names anywhere in its rows."""
    tables = {}
    for schema, table, col, typ in columns:
        if table not in _REGISTERS and typ not in _PLAIN:
            tables.setdefault((schema, table), []).append(
                "encode(%s, 'escape')" % _ident(col) if typ == "bytea" else _ident(col) + "::text")
    out = []
    for (schema, table), cols in tables.items():
        for i in range(0, len(cols), _COLS):
            out.append(((schema, table),
                        "SELECT DISTINCT m[1] FROM %s.%s, LATERAL regexp_matches(concat_ws(' ', %s), '(%s)', 'g') m"
                        % (_ident(schema), _ident(table), ", ".join(cols[i:i + _COLS]), NAME)))
    return out


def id_queries(columns, refs):
    """The same for columns that hold the id of a stored file; refs = [(table, column)]."""
    refs = set(refs)
    return [((schema, table),
             "SELECT DISTINCT u.\"unique\" || '_' || u.sha256_hash FROM %s.%s t JOIN public.core_userfile u ON u.id = t.%s"
             % (_ident(schema), _ident(table), _ident(col)))
            for schema, table, col, _typ in columns if (table, col) in refs]


_OPEN = {".gz": gzip.open, ".tgz": gzip.open, ".bz2": bz2.open, ".xz": lzma.open}   # the rest of _PACKED needs a key or a program


def _names_in(fh):
    names, tail = set(), b""
    while True:
        part = fh.read(_CHUNK)
        if not part:
            return names
        buf = tail + part
        names.update(m.decode() for m in _NAME_B.findall(buf))
        tail = buf[-(_NAME_LEN - 1):]


def _names_packed(path):
    """The names inside a packed file, or None when it cannot be opened here."""
    ending = os.path.splitext(path)[1].lower()
    try:
        if ending == ".zip":
            names = set()
            with zipfile.ZipFile(path) as z:
                for item in z.infolist():
                    if item.filename.lower().endswith(_PACKED):
                        return None              # an archive in an archive
                    with z.open(item) as fh:
                        names |= _names_in(fh)
            return names
        if ending in _OPEN:
            with _OPEN[ending](path, "rb") as fh:
                return _names_in(fh)
    except (zipfile.BadZipFile, lzma.LZMAError, zlib.error, EOFError, RuntimeError, NotImplementedError, gzip.BadGzipFile):
        return None                              # damaged, or with a password
    except OSError as e:
        if e.errno is None:                      # bz2 says "Invalid data stream" this way
            return None
        raise
    return None


def _walk(root, refuse):
    """os.walk that also goes into linked folders, each folder once (a link may lead back)."""
    seen, todo = set(), [root]
    while todo:
        for dp, dirs, files in os.walk(todo.pop(), onerror=refuse):
            real = os.path.realpath(dp)
            if real in seen:
                dirs[:] = []
                continue
            seen.add(real)
            todo += [os.path.join(dp, d) for d in dirs if os.path.islink(os.path.join(dp, d))]
            yield dp, files


def names_in_folder(root):
    """(names, packed): the stored names in every file under `root`, and how many archives
    could not be looked into."""
    def refuse(e):
        raise CannotLook("folder %s: %s" % (root, type(e).__name__))
    if not os.path.isdir(root):
        raise CannotLook("folder %s does not exist" % root)
    names, packed = set(), 0
    for dp, files in _walk(root, refuse):
        for f in files:
            p = os.path.join(dp, f)
            try:
                if f.lower().endswith(_PACKED):
                    inside = _names_packed(p)
                    packed += inside is None
                    names |= inside or set()
                    continue
                with open(p, "rb") as fh:
                    names |= _names_in(fh)
            except FileNotFoundError:
                continue      # silent-ok: a page saved meanwhile replaced its file, a leftover copy went away
            except OSError as e:
                refuse(e)
    return names, packed


def months_back(day, months):
    y, m = divmod(day.year * 12 + day.month - 1 - months, 12)
    return day.replace(year=y, month=m + 1, day=min(day.day, calendar.monthrange(y, m + 1)[1]))


def _key(name):
    """What the state file keeps instead of the name."""
    return hashlib.sha256(name.encode()).hexdigest()


def classify(files, used, seen, today, months=PURGE_AFTER_MONTHS):
    """files = [(name, size, uploaded_at, mime)], used = set of names, seen = {key: ISO day}.
    -> (ready, waiting, new_seen); `ready` and `waiting` are lists of the same tuples."""
    limit = months_back(today, months)
    ready, waiting, new_seen = [], [], {}
    for f in files:
        name, _size, uploaded, _mime = f
        if name in used:
            continue
        since = datetime.date.fromisoformat(seen.get(_key(name)) or today.isoformat())
        since = min(since, today)
        new_seen[_key(name)] = since.isoformat()
        up = uploaded.date() if isinstance(uploaded, datetime.datetime) else uploaded
        (ready if since <= limit and up is not None and up <= limit else waiting).append(f)
    return ready, waiting, new_seen


def _kind(mime):
    m = (mime or "").lower()
    return "pictures" if m.startswith("image/") else "PDF" if m == "application/pdf" else "other"


def _sum(files):
    kinds = {}
    for _n, size, _u, mime in files:
        k = kinds.setdefault(_kind(mime), [0, 0])
        k[0] += 1
        k[1] += int(size or 0)
    return {"files": len(files), "bytes": sum(v[1] for v in kinds.values()),
            "kinds": {k: {"files": v[0], "bytes": v[1]} for k, v in sorted(kinds.items())}}


def report(files, used, seen, today, packed=0, months=PURGE_AFTER_MONTHS):
    ready, waiting, new_seen = classify(files, used, seen, today, months)
    old = months_back(today, months)
    old_unused = [f for f in waiting if f[2] is not None and
                  (f[2].date() if isinstance(f[2], datetime.datetime) else f[2]) <= old]
    return {"day": today.isoformat(), "keep_months": months, "stored": _sum(files),
            "unused": _sum(ready + waiting), "ready": _sum(ready), "waiting": _sum(waiting),
            "waiting_uploaded_before_period": _sum(old_unused),
            "archives_not_searched": packed}, new_seen


def as_text(r, title="Stored files nothing uses, %s. A list only, nothing is deleted."):
    def line(label, s):
        return "%-52s %8d files %10.1f MB" % (label, s["files"], s["bytes"] / 1048576)
    m = r["keep_months"]
    out = [title % r["day"],
           line("All stored files", r["stored"]), line("Used nowhere today", r["unused"]),
           line("  for %d months or longer" % m, r["ready"]), line("  for less, or not known since when", r["waiting"]),
           line("    of these uploaded more than %d months ago" % m, r["waiting_uploaded_before_period"])]
    out += [line("  " + k, s) for k, s in r["unused"]["kinds"].items()]
    if r["archives_not_searched"]:
        out.append("%d packed files in the settings folders could not be searched." % r["archives_not_searched"])
    return "\n".join(out)


def _look_into(cur, schema, table, sql):
    """The names in one table. A lock lasts until the end of the transaction, and thousands of
    tables with their indexes fill the lock table that the panel and Baserow share with us
    (T2616, "out of shared memory"). Going back to a savepoint gives the locks of this table
    back and keeps the snapshot."""
    where = "table %s.%s" % (schema, table)
    try:
        cur.execute("SAVEPOINT one_table")
        cur.execute(sql)
        names = {r[0] for r in cur.fetchall()}
        cur.execute(CHECK_SQL, (schema, table))
        locks, same = cur.fetchone()
        cur.execute("ROLLBACK TO SAVEPOINT one_table")
        cur.execute("RELEASE SAVEPOINT one_table")
    except Exception as e:   # noqa: BLE001 -- any failure here means "not looked"
        raise CannotLook("%s: %s" % (where, type(e).__name__)) from None
    if locks > _LOCKS_MAX:
        raise CannotLook("%s: stopped, %d locks held at once" % (where, locks))
    if not same:
        raise CannotLook("%s was changed during the search, run it again" % where)
    return names


def look(conn, folders):
    """(files, used, packed). One read-only transaction with one view of the data, so a file
    that moves from one cell to another meanwhile is not missed between two tables."""
    used, packed = set(), 0
    conn.set_session(isolation_level="REPEATABLE READ", readonly=True)
    with conn, conn.cursor() as cur:
        cur.execute("SET LOCAL statement_timeout = '%s'" % _TABLE_TIMEOUT)
        cur.execute("SET LOCAL lock_timeout = '%s'" % _LOCK_TIMEOUT)
        try:
            cur.execute(FILES_SQL)
            files = cur.fetchall()
            cur.execute(COLUMNS_SQL)
            columns = cur.fetchall()
            cur.execute(REFS_SQL)
            refs = cur.fetchall()
        except Exception as e:   # noqa: BLE001 -- as in _look_into
            raise CannotLook("the list of files and tables: %s" % type(e).__name__) from None
        for (schema, table), sql in table_queries(columns) + id_queries(columns, refs):
            used |= _look_into(cur, schema, table, sql)
    for root in folders:
        names, n = names_in_folder(root)
        used |= names
        packed += n
    return files, used, packed


def _default_folders():
    from .tenant_paths import DATA_ROOT, LIVE_DATA_ROOT
    return [d for d in (DATA_ROOT, LIVE_DATA_ROOT) if d]   # the second only on our beta


def _state_file():
    from .tenant_paths import DATA_ROOT
    return os.path.join(os.environ.get("EDABLO_STATE_DIR") or DATA_ROOT, "unused_files_seen.json")


def _load(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)["seen"]
    except FileNotFoundError:
        return {}


def main(argv=None):
    ap = argparse.ArgumentParser(description="List stored files nothing uses (counts and size).")
    ap.add_argument("--dir", action="append", default=[], help="one more settings folder to search")
    ap.add_argument("--record", action="store_true", help="remember since when a file is unused")
    ap.add_argument("--state", help="where those dates are kept")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--clean-up", action="store_true",
                    help="own installation only: remove files that are ready, after a question")
    a = ap.parse_args(argv)
    if a.clean_up and (a.record or a.state or a.json):
        ap.error("--clean-up takes only --dir")
    from .pg import pg_connect
    from .atomic_json import write_json_atomic
    path = a.state or _state_file()
    folders = sorted({os.path.realpath(d) for d in _default_folders() + a.dir})   # noqa: collation -- paths
    if a.clean_up:
        from . import unused_files_cleanup as cleanup
        try:
            return cleanup.run(lambda: pg_connect(_apply_snapshot=False), folders, _load(path))   # conn-ok: a factory, its users close
        except cleanup.Refused as e:
            print("Not here: %s. Nothing was deleted." % e, file=sys.stderr)
        except CannotLook as e:
            print("Nothing was deleted: %s. Every place has to be searched first." % e, file=sys.stderr)
        return 1
    conn = None
    try:
        seen = _load(path)
        conn = pg_connect(_apply_snapshot=False)
        files, used, packed = look(conn, folders)
        r, new_seen = report(files, used, seen, datetime.datetime.now(datetime.timezone.utc).date(), packed)
        if a.record:
            write_json_atomic(path, {"seen": new_seen}, mode=0o600)
    except CannotLook as e:
        print("No list: %s. Every place has to be searched first." % e, file=sys.stderr)
        return 1
    finally:
        if conn is not None:
            conn.close()
    print(json.dumps(r, indent=1) if a.json else as_text(r))
    return 0


if __name__ == "__main__":
    # Not main() of this copy: the clean-up imports the module by its name, and its CannotLook
    # would then be another class than the one caught here.
    from backend.unused_files import main as by_name
    sys.exit(by_name())
