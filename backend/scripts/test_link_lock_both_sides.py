#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2717: "Editable by roles" on a link field holds for its related field too.

  python3 backend/scripts/test_link_lock_both_sides.py
"""
import json, os, sys, tempfile

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
os.environ.setdefault("JWT_SECRET", "x" * 40)
from backend import baserow_client, permissions_fields as F, tenant_paths  # noqa: E402

FAIL = []


def ok(label, cond, extra=""):
    print(("PASS  " if cond else "FAIL  ") + label + ("" if cond else f"  => {extra}"))
    if not cond:
        FAIL.append(label)


# table 1 (bookings).field_10 <-> table 2 (customers).field_20
LINKS = {1: [(10, 2, 20)], 2: [(20, 1, 10)]}


class Cur:
    def execute(self, sql, params): self.rows = LINKS.get(params[0], [])
    def fetchall(self): return self.rows


class Conn:
    def cursor(self): return Cur()
    def close(self): pass


baserow_client._pg = Conn
tmp = tempfile.mkdtemp()
tenant_paths.field_meta_dir = lambda tenant_id=None: tmp
user = lambda role: {"role": role, "roles": [role], "tenant_id": "t"}

ok("no rules, nothing locked", F.edit_blocked_cols_for_request(user("role2"), 2) == set())
with open(os.path.join(tmp, "1.json"), "w") as fh:
    json.dump({"fields": {"field_10": {"editRoles": ["role1"]}}}, fh)
ok("the locked field itself", "field_10" in F.edit_blocked_cols_for_request(user("role2"), 1))
got = F.edit_blocked_cols_for_request(user("role2"), 2)
ok("the related field is locked too", got == {"field_20"}, got)
ok("a listed role writes both", F.edit_blocked_cols_for_request(user("role1"), 2) == set())
ok("the owner writes both", F.edit_blocked_cols_for_request(user("owner"), 2) == set())
sys.exit(1 if FAIL else 0)
