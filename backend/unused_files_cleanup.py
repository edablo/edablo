# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2616 -- remove stored files nothing uses. Somebody's OWN installation only.

    sudo docker compose run --rm clean-up          (= edablo unused-files --clean-up)

The second step of unused_files.py, asked for by the maintainer on 2026-12-25: a command on the
server, not a button. It removes only files that are `ready` there: used nowhere for a whole
period of the history AND uploaded before it, by the dates that --record wrote down.

What has to be true, checked in this order, before anything is asked (`gate`):
  * a self-hosted installation (never our platform, control_plane._self_hosted) AND a service
    that was given the folder of the uploaded files (EDABLO_MEDIA_DIR, only the service
    `clean-up` of the compose file has it): two separate switches, both off by default;
  * a person at a terminal, who types the number of files back;
  * dates that --record wrote earlier. This command writes no dates itself.

HOW. Like Baserow's own command delete_files_uploaded_by_user: core_userfile.deleted_at is
set and the file and its small pictures go. The row stays, so the same file uploaded again
is stored as a new one instead of being answered with one that is gone.

A FILE USED MEANWHILE STAYS. Everything is searched again after the question. Then the files
are marked as deleted (from here on an upload cannot be answered with one of them), and
everything is searched a last time: whatever is used now is unmarked. Only then the disk is
touched. Any failure before that point takes all marks back.
"""
import datetime
import os
import re
import sys

from . import unused_files as uf
from .file_cell_guard import PUBLIC_TABLE
from .file_tokens import NAMES_TABLE

# Baserow's name of a stored file. The ending is what the person uploaded, so it is checked:
# one path segment, or the file is left alone.
_FILE = re.compile(r"^" + uf.NAME + r"\.[^/\\\x00-\x1f\x7f]{0,80}\Z")
ROWS_SQL = """SELECT id, "unique" || '_' || sha256_hash, original_extension, size FROM public.core_userfile
               WHERE deleted_at IS NULL AND "unique" || '_' || sha256_hash = ANY(%s)"""
MARK_SQL = "UPDATE public.core_userfile SET deleted_at = %s WHERE id = ANY(%s) AND deleted_at IS NULL RETURNING id"
UNMARK_SQL = "UPDATE public.core_userfile SET deleted_at = NULL WHERE id = ANY(%s) AND deleted_at = %s"


class Refused(RuntimeError):
    """The command does not run here; the text says why."""


def _self_hosted():
    from .control_plane import _self_hosted as own
    return own()


def gate(seen, has_public=False):
    """The folder of the uploaded files, or Refused."""
    if not _self_hosted():
        raise Refused("this command exists only on somebody's own installation")
    media = (os.environ.get("EDABLO_MEDIA_DIR") or "").strip()
    if not media:
        raise Refused("run it on the server as:  sudo docker compose run --rm clean-up")
    if not os.path.isdir(os.path.join(media, "user_files")):
        raise Refused("there are no uploaded files in %s (are they kept in S3?)" % media)
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise Refused("it asks a question, so it needs a terminal")
    if not seen and not has_public:
        raise Refused("no dates yet. Run  sudo docker compose exec panel edablo unused-files --record  now and then; "
                      "a file is ready %d months after it was first seen unused" % uf.PURGE_AFTER_MONTHS)
    return media


def _today():
    return datetime.datetime.now(datetime.timezone.utc).date()


def _exists(cur, table):
    cur.execute("SELECT to_regclass(%s)", (table,))
    return cur.fetchone()[0] is not None


def never_sent(connect):
    """Names uploaded through a public link more than a day ago and known from nowhere
    else (not in the register of what a workspace uploaded or held). Whether a record,
    an old version of one or a settings file names them is the search's question.
    A lookup that fails ends the run: nothing is removed."""
    conn = connect()
    try:
        with conn, conn.cursor() as cur:
            if not _exists(cur, PUBLIC_TABLE):
                return set()
            sql = "SELECT p.name FROM %s p WHERE p.created_at < now() - interval '1 day'" % PUBLIC_TABLE
            if _exists(cur, NAMES_TABLE):
                sql += " AND NOT EXISTS (SELECT 1 FROM %s t WHERE t.name = p.name)" % NAMES_TABLE
            cur.execute(sql)
            stored = [r[0] for r in cur.fetchall()]
    except Exception as e:   # noqa: BLE001 -- any failure here means "not looked"
        raise uf.CannotLook("the files of public links: %s" % type(e).__name__) from None
    finally:
        conn.close()
    return {n.split(".", 1)[0] for n in stored}


def _ready(connect, folders, seen):
    """(ready files, the whole report) of one search. Ready as well, without waiting for
    the whole period: what a public link took and no submission used (T2697)."""
    conn = connect()
    try:
        files, used, packed = uf.look(conn, folders)
    finally:
        conn.close()
    if packed:
        # The list may name their number and go on; removing for good may not (T2624).
        raise Refused("%d packed files in the settings folders cannot be searched (a password, or a kind "
                      "this command cannot open). Move them out of these folders first" % packed)
    today = _today()
    ready = uf.classify(files, used, seen, today)[0]
    leftovers = never_sent(connect) - used - {f[0] for f in ready}
    if leftovers:
        day = today - datetime.timedelta(days=1)
        ready += [f for f in files if f[0] in leftovers and f[2] is not None
                  and (f[2].date() if isinstance(f[2], datetime.datetime) else f[2]) < day]
    return ready, uf.report(files, used, seen, today, packed)[0]


def _write(connect, sql, args):
    conn = connect()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(sql, args)
            return cur.fetchall() if cur.description else []
    finally:
        conn.close()


def on_disk(media, rows):
    """{id: (name, path, size)} of the rows whose file is really there, with the size the
    database knows. Anything else is left alone."""
    out = {}
    for rid, name, ending, size in rows:
        stored = "%s.%s" % (name, ending or "")
        path = os.path.join(media, "user_files", stored)
        if _FILE.match(stored) and os.path.isfile(path) and not os.path.islink(path) \
                and os.path.getsize(path) == int(size or 0):
            out[rid] = (name, path, int(size or 0))
    return out


def _small_pictures(media, path):
    root = os.path.join(media, "thumbnails")
    kinds = os.listdir(root) if os.path.isdir(root) else []
    return [p for p in (os.path.join(root, k, os.path.basename(path)) for k in kinds) if os.path.isfile(p)]


def remove(connect, folders, seen, media, asked):
    """Remove those of `asked` (names) that are still ready. -> (files, bytes, kept, failed)"""
    still = {f[0] for f in _ready(connect, folders, seen)[0]} & asked
    there = on_disk(media, _write(connect, ROWS_SQL, (sorted(still),)))   # noqa: collation -- stored names
    if not there:
        return 0, 0, len(asked), 0
    stamp = datetime.datetime.now(datetime.timezone.utc)
    done = {}
    try:
        marked = {r[0] for r in _write(connect, MARK_SQL, (stamp, list(there)))}
        conn = connect()
        try:
            _files, used, packed = uf.look(conn, folders)
        finally:
            conn.close()
        if packed:
            raise Refused("a packed file appeared in the settings folders meanwhile")
        for rid in marked:
            name, path, size = there[rid]
            if name in used:
                continue
            done[rid] = size       # before, so that Ctrl-C cannot unmark a file that is gone
            try:
                os.unlink(path)
            except OSError as e:
                del done[rid]
                print("One file could not be removed: %s" % type(e).__name__, file=sys.stderr)
                continue
            for p in _small_pictures(media, path):
                try:
                    os.unlink(p)
                except OSError as e:
                    print("One small picture could not be removed: %s" % type(e).__name__, file=sys.stderr)
    finally:
        # Also after Ctrl-C or a search that could not be finished: a file still on the disk
        # is not a deleted file.
        back = [rid for rid in there if rid not in done]
        if back:
            _write(connect, UNMARK_SQL, (back, stamp))
    return len(done), sum(done.values()), len(asked) - len(done), len(back)


def run(connect, folders, seen, ask=input):
    media = gate(seen, has_public=bool(never_sent(connect)) if _self_hosted() else False)
    print("Searching everything once. This can take some minutes.", flush=True)
    ready, r = _ready(connect, folders, seen)
    print(uf.as_text(r, "Stored files nothing uses, %s."))
    there = on_disk(media, _write(connect, ROWS_SQL, ([f[0] for f in ready],))) if ready else {}
    if not there:
        print("\nNo file is ready to be removed. Nothing was deleted.")
        return 0
    count, size = len(there), sum(v[2] for v in there.values())
    print("\n%d files (%.1f MB) were used nowhere for %d months, or came through a public link more\n"
          "than a day ago and were never sent with a form. Removing them is final: only a backup\n"
          "brings them back." % (count, size / 1048576, r["keep_months"]))
    if ask("Type the number of files to remove them, anything else stops: ").strip() != str(count):
        print("Stopped. Nothing was deleted.")
        return 1
    print("Searching everything two more times, so that a file used meanwhile stays.", flush=True)
    files, freed, kept, _back = remove(connect, folders, seen, media, {v[0] for v in there.values()})
    print("Removed %d files (%.1f MB)." % (files, freed / 1048576) + (" Kept %d." % kept if kept else ""))
    return 0
