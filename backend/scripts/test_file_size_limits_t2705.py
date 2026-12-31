#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2705 -- size limits of a file field (maxFileMb / maxTotalMb): judged when a file
is added to a cell, by the stored file's own size.
    python3 backend/scripts/test_file_size_limits_t2705.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
from backend.scripts.skip_policy import skip_import      # noqa: E402

try:
    from backend import file_size_limits as L, file_cell_guard as G, validate as V
    from backend import field_meta_schema as S
except ImportError as e:
    skip_import("test_file_size_limits_t2705", e)

FAILS = []
MB = 1024 * 1024


def ok(name, cond, detail=""):
    print(("  ok   " if cond else "  FAIL ") + name + ("" if cond else "  " + repr(detail)[:300]))
    if not cond:
        FAILS.append(name)


def stored(letter):
    return "%s_%s.bin" % (letter, letter * 64)


SIZES = {"a": 1 * MB, "b": 2 * MB, "c": 3 * MB, "d": 9 * MB}
A, B, C, D = (stored(x) for x in "abcd")


class Cur:
    """The file registry and one row of the data database."""
    def __init__(self, cell=()):
        self.cell, self.rows = [{"name": n} for n in cell], []

    def execute(self, sql, params=()):
        if "core_userfile" in sql:
            self.rows = [(u, h, SIZES[u]) for u, h in zip(params[0], params[1])]
        else:
            self.rows = [(self.cell,)]

    def fetchall(self):
        return self.rows

    def fetchone(self):
        return self.rows[0]


def judge(limits, new, cell=(), row_id=1):
    value = [{"name": n, "visible_name": n[0] + ".step"} for n in new]
    return L.check(Cur(cell), 1, row_id if cell else None, {"Files": (5, limits, value)}).get("Files")


print("== judged when a file is added ==")
e = judge({"maxFileMb": 5}, [A, D])
ok("one file over the limit is refused and named", e and e["code"] == "file_too_large"
   and e["params"] == {"name": "d.step", "size": 9, "limit": 5}, e)
ok("a file at the limit goes in", judge({"maxFileMb": 9}, [D]) is None)
e = judge({"maxTotalMb": 4}, [A, B, C], cell=[A])
ok("the total counts what is there", e and e["code"] == "files_total_too_large" and e["params"]["size"] == 6, e)
ok("a total at the limit goes in", judge({"maxTotalMb": 3}, [A, B], cell=[A]) is None)
ok("no limits, nothing judged", judge({}, [D]) is None)
ok("an over-limit record keeps its files", judge({"maxFileMb": 1, "maxTotalMb": 1}, [C, D], cell=[C, D]) is None)
ok("and files can be removed from it", judge({"maxFileMb": 1, "maxTotalMb": 1}, [D], cell=[C, D]) is None)
ok("but nothing added", judge({"maxTotalMb": 5}, [C, D, A], cell=[C, D]) is not None)
ok("the size is the registry's, not the caller's",
   L.check(Cur(), 1, None, {"F": (5, {"maxFileMb": 5}, [{"name": D, "size": 1}])}).get("F") is not None)
G.trust_server_copy({"name": D})
ok("a duplicated record keeps the files it copies", judge({"maxFileMb": 5}, [D]) is None)
G._server_made.set(None)

print("== how many files (T2713) ==")
e = judge({"maxFiles": 2}, [A, B, C], cell=[A])
ok("more files than the field takes are refused", e and e["code"] == "too_many_files" and e["params"] == {"total": 3, "limit": 2}, e)
ok("a full cell goes in", judge({"maxFiles": 2}, [A, B], cell=[A]) is None)
ok("a record already over the limit keeps its files", judge({"maxFiles": 1}, [A, B, C], cell=[A, B, C]) is None)
ok("...loses files", judge({"maxFiles": 1}, [B, C], cell=[A, B, C]) is None)
ok("...and takes no new one", judge({"maxFiles": 1}, [B, C, D], cell=[A, B, C]) is not None)
ok("a new record is held to it too", judge({"maxFiles": 1}, [A, B]) is not None)
ok("the setting reaches the judge", L.limits_of({"maxFiles": 3}) == {"maxFiles": 3})

print("== through validate_write ==")


class Conn:
    def __init__(self, cur):
        self.cur_ = cur

    def cursor(self):
        return self.cur_

    def close(self):
        pass


V.pg_connect = lambda: Conn(Cur())
V.is_machine_rows = lambda *a: False
V.locked_value_titles = lambda *a: set()
V.login_column_changes = lambda *a: []
V._load_schema = lambda *a: {"Files": {"id": 5, "model": "filefield", "primary": False,
                                      "size_limits": {"maxFileMb": 5}}}
G.check = lambda cur, t, r, ten, c, cells, payload=None: (payload.update(
    {k: G.as_written(v)[0] for k, (_f, v) in cells.items()}), {})[1]
V._transition_errors = lambda *a, **k: {}
got = V.validate_write(1, {"Files": [{"name": D}]}, "t", current={}, is_automation=True)
ok("validate_write refuses it", got.get("Files", {}).get("code") == "file_too_large", got)
ok("and takes one that fits", V.validate_write(1, {"Files": A}, "t", current={}, is_automation=True) == {})

print("== field settings ==")
entry = S._norm_field_meta_entry({"maxFileMb": 5.0, "maxTotalMb": 0})
ok("whole positive numbers are kept", entry.get("maxFileMb") == 5 and "maxTotalMb" not in entry, entry)
ok("read for the judge", L.limits_of({"maxFileMb": 5, "maxTotalMb": True}) == {"maxFileMb": 5})
ok("known, file fields only", all(k in S.KNOWN_ENTRY_KEYS and S.KEY_FIELD_TYPES[k] == ("file",)
                                  for k in ("maxFileMb", "maxTotalMb")))

print("FAILED: %s" % FAILS if FAILS else "ALL OK")
sys.exit(1 if FAILS else 0)
