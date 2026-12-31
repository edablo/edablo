# SPDX-License-Identifier: AGPL-3.0-or-later
"""Atomic JSON writes for tenant configuration files (T793).

Every config under a tenant data root is read by live requests while it is
being written. A plain ``open(path, 'w')`` + ``json.dump`` truncates the file
first and fills it afterwards, so for the duration of the dump a concurrent
reader sees a half-written file and gets a ``JSONDecodeError`` on a random
line. Observed 2026-08-01 while diagnosing T780: a read of a ~28 KB page config
taken mid-save came back invalid, which looks exactly like a corrupted config
and sends debugging down the wrong path.

``write_json_atomic`` writes a sibling temp file, flushes and fsyncs it, then
``os.replace``s it over the target. ``os.replace`` is atomic within one
filesystem, so a reader sees either the whole old file or the whole new one --
never a half. The temp file is created with ``tempfile.mkstemp`` in the target
directory, so two concurrent writers of the same path cannot collide on the
temp name (the hand-rolled ``path + '.tmp'`` idiom this replaces could).

This is the ONE writer for tenant config JSON. Before T793 the codebase carried
four hand-rolled atomic variants plus a dozen plain writes, and which one a
call site got depended on the function the author happened to have nearby.
New config writers use this; do not re-roll the pattern.
"""
import json
import os
import tempfile

__all__ = ['write_json_atomic', 'write_bytes_atomic', 'read_json_or_empty',
           'CollectionEmptied', 'guard_collection_not_emptied']


def read_json_or_empty(path):
    """Read a tenant config envelope -> dict, or {} when there is no usable one
    (T1025). The read half of this module's contract.

    Callers here need the PREVIOUS state to decide what to WRITE: the emptying
    guard below asks how much is stored, the T1025 item merge asks which keys the
    payload forgot. Both treat a missing / unreadable / half-written file the
    same way -- nothing is known about the previous state, which is never an
    error and never 'the user meant empty'. A non-dict top level (a bare list, a
    null) is {} too: every config file under a tenant data root is an envelope
    object, so anything else is unusable rather than partially usable.
    """
    try:
        with open(path, encoding='utf-8') as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


class CollectionEmptied(ValueError):
    """A whole-envelope write would replace a non-empty stored collection with an
    empty one, without the caller saying that is what it means (T897)."""

    def __init__(self, key, stored_count):
        self.key = key
        self.stored_count = stored_count
        super().__init__(
            'refusing to replace %d stored %s with an empty list' % (stored_count, key)
        )


def guard_collection_not_emptied(path, key, new_cfg, allow_empty=False):
    """Raise CollectionEmptied when writing ``new_cfg`` to ``path`` would wipe a
    non-empty ``new_cfg[key]``-shaped collection that is currently on disk.

    An envelope PUT replaces the whole file, so it carries no evidence of INTENT:
    'the designer deleted the last layout' and 'the client derived [] from a read
    that failed' arrive byte-identical. On 2026-08-06 the second one turned a
    196 KB record layout into {"layouts": []} after a sub-second 401 on the
    designer's autosave GET. The asymmetry that makes a guard worth it: emptying
    is rare and always deliberate, while an accidental empty destroys everything
    and the client cannot undo it. So the deliberate case pays one flag
    (``allow_empty``) and the accidental case gets a 409 instead of a wipe.

    Non-empty -> non-empty writes are untouched; this is NOT a diff check.
    A missing or unreadable stored file is 'nothing to lose' -> allowed.
    """
    if allow_empty:
        return
    incoming = new_cfg.get(key)
    if not isinstance(incoming, list) or incoming:
        return                       # not an emptying write
    # No readable previous state -> nothing provably to lose (read_json_or_empty
    # collapses missing / corrupt / non-envelope to {}).
    stored = read_json_or_empty(path).get(key)
    if isinstance(stored, list) and stored:
        raise CollectionEmptied(key, len(stored))


def write_json_atomic(path: str, data, *, mode: int = 0o644, **dump_kwargs) -> None:
    """Serialise ``data`` to ``path`` so readers never observe a partial file.

    ``dump_kwargs`` goes straight to ``json.dump`` (callers pass
    ``ensure_ascii=False, indent=2``). Raises whatever the write raises, after
    removing the temp file -- a failed save leaves the previous config intact
    rather than a truncated one.
    """
    directory = os.path.dirname(path) or '.'
    os.makedirs(directory, exist_ok=True)
    # Keep the existing file's permission bits: mkstemp creates 0600, which
    # would silently lock every other user out of a file that used to be 0644.
    try:
        mode = os.stat(path).st_mode & 0o777
    except OSError:
        pass
    fd, tmp = tempfile.mkstemp(
        dir=directory, prefix='.' + os.path.basename(path) + '.', suffix='.tmp',
    )
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as fh:
            json.dump(data, fh, **dump_kwargs)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    _after_write(path)


def write_bytes_atomic(path: str, data: bytes, *, mode: int = 0o644) -> None:
    """The same for a binary file in a cache (T2404): thumbnails, converted PDFs.
    A temp name of its own per call, so two requests for the same file cannot
    overwrite each other's half-written bytes or fail on os.replace."""
    directory = os.path.dirname(path) or '.'
    os.makedirs(directory, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=directory, prefix='.' + os.path.basename(path) + '.', suffix='.tmp')
    try:
        with os.fdopen(fd, 'wb') as fh:
            fh.write(data)
            fh.flush()
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


# Config folders whose content decides who may reach which table (T2432).
_ACCESS_DIRS = ("page_configs", "sidebar_config", "record_layouts", "field_meta")


def _after_write(path):
    """A page, the menu or a record layout just changed: the cached answers to
    "which tables / widgets does this role reach" are stale NOW, not in 30 s.
    Every writer of those files goes through write_json_atomic, so this is the
    one place that cannot be forgotten by the next writer. Never raises -- the
    file is already written; a cache that fails to drop expires on its own."""
    parts = set(os.path.normpath(path).split(os.sep))
    if parts.isdisjoint(_ACCESS_DIRS):
        return
    try:
        from .table_reach import invalidate_access_caches   # noqa: PLC0415 -- this module is imported by everything
        invalidate_access_caches()
    except Exception:
        from .observability.swallow import swallow   # noqa: PLC0415
        swallow("atomic_json.after_write", path=os.path.basename(path))
