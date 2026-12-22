#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2398: default role names are English (the maintainer, 2026-12-17) -- config.py's legacy keys and the
starter labels a new tenant gets. Existing tenants keep their roles: labels are tenant data."""
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)
import config  # noqa: E402
from backend import roles_pool  # noqa: E402

FAILS = []


def check(name, ok, got=""):
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else "  -> %r" % (got,)))
    if not ok:
        FAILS.append(name)


POLISH = {"technik", "biuro", "kierownik", "kadry"}
for name in ("ALL_ROLES", "ROLE_LABELS", "ROLE_SECTIONS", "ROLE_VISIBILITY"):
    keys = set(getattr(config, name))
    check("config.%s has no Polish role key" % name, not (keys & POLISH), keys & POLISH)
check("config.ALL_ROLES is the five English legacy keys",
      config.ALL_ROLES == ["technician", "office", "manager", "hr", "owner"], config.ALL_ROLES)
check("ROLE_LABELS labels every role", set(config.ROLE_LABELS) == set(config.ALL_ROLES), config.ROLE_LABELS)
check("ROLE_SECTIONS / ROLE_VISIBILITY name only known roles",   # the public build keeps owner only
      set(config.ROLE_SECTIONS) <= set(config.ALL_ROLES) and set(config.ROLE_VISIBILITY) <= set(config.ALL_ROLES),
      (set(config.ROLE_SECTIONS), set(config.ROLE_VISIBILITY)))
labels = {v["label"] for k, v in roles_pool.default_roles_config().items() if v.get("active")}
check("a new tenant's starter labels are English",
      labels == {"Owner", "Technician", "Office", "Manager", "HR"}, labels)
check("an unknown language falls back to English", roles_pool.starter_labels("xx")["role1"] == "Technician")

print("\nall ok" if not FAILS else "\n%d FAILED" % len(FAILS))
sys.exit(1 if FAILS else 0)
