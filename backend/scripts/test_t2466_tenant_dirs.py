#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_t2466_tenant_dirs.py -- T2466.

On 2026-12-18 a one-off check listed the data root and asked page_configs_dir()
for every name in it. The session files became tenants: ".sessions.json" lost its
dots and "sessionsjson/live/page_configs" was created on the production volume.

  A. Asking for a path never creates a tree for a name that is no workspace:
     session files, logs, service folders, an id nobody registered, a registry
     that does not answer.
  B. A real workspace keeps working: its folders are still made on demand, and a
     registered one whose root is missing (a fresh volume) gets it.
  C. tenant_dirs_on_disk() lists workspaces only, and lists without writing.
"""
import os
import sys
import tempfile

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from backend import tenant_paths as tp                  # noqa: E402

# The test's own default workspace (T2551): ours and the public tree's differ.
DEFAULT = tp.DEFAULT_TENANT = "alpha"

FAILS = []


def check(name, cond, detail=""):
    print(f"  {'ok  ' if cond else 'FAIL'} {name} {'' if cond else detail}")
    if not cond:
        FAILS.append(name)


TMP = tempfile.TemporaryDirectory()
ROOT = tp.DATA_ROOT = TMP.name
FILES = (".sessions.json", ".sessions.json.lock", ".sessions.json.revoked.json",
         ".beta-sessions.json", "demo-public-reset.log")
for f in FILES:
    open(os.path.join(ROOT, f), "w").close()
for d in ("_backup_t2105", "_runtime", DEFAULT, "demo-ux"):
    os.mkdir(os.path.join(ROOT, d))

REGISTERED = {DEFAULT, "demo-ux", "fresh"}
tp._is_registered = lambda t: t in REGISTERED
HELPERS = [lambda t: tp.page_configs_dir(t, tp.NS_LIVE), lambda t: tp.sidebar_config_dir(t, tp.NS_DRAFT),
           tp.record_layouts_dir, tp.record_forms_dir, tp.manual_orders_dir, tp.field_meta_dir,
           tp.tenant_settings_dir, tp.raw_views_dir, tp.import_presets_dir,
           tp.conditional_rollups_dir, tp.interface_versions_dir]


def tree():
    return sorted(os.path.relpath(os.path.join(b, d), ROOT) for b, ds, _ in os.walk(ROOT) for d in ds)


print("A. a name that is no workspace")
before = tree()
for name in sorted(os.listdir(ROOT)):
    if name not in REGISTERED:
        for h in HELPERS:
            h(name)
check("walking the data root creates nothing", tree() == before, sorted(set(tree()) - set(before)))
for h in HELPERS:
    h("nobody")
check("an unregistered id creates nothing", tree() == before, sorted(set(tree()) - set(before)))

print("B. a real workspace")
d = tp.page_configs_dir("demo-ux", tp.NS_LIVE)
check("its folder is made on demand", os.path.isdir(d) and d == os.path.join(ROOT, "demo-ux", "live", "page_configs"), d)
check("upper case is the same workspace", tp.page_configs_dir("Demo-UX") == d)
check("registered, root missing: made", os.path.isdir(tp.field_meta_dir("fresh")))
check("no id: the default workspace", os.path.isdir(tp.raw_views_dir("")) and tp.raw_views_dir("").startswith(os.path.join(ROOT, DEFAULT)))

print("C. the listing")
os.mkdir(os.path.join(ROOT, "Odd.Name"))
before = tree()
check("workspaces only", tp.tenant_dirs_on_disk(ROOT) == [DEFAULT, "demo-ux", "fresh"], tp.tenant_dirs_on_disk(ROOT))
check("listing writes nothing", tree() == before)
check("a missing root is an empty list", tp.tenant_dirs_on_disk(os.path.join(ROOT, "nope")) == [])

print("D. the registry does not answer")
import importlib                                        # noqa: E402
importlib.reload(tp)
tp.DATA_ROOT = ROOT
try:
    from backend import tenant_manager as tm
except Exception as e:                                  # noqa: BLE001
    print(f"  skip (tenant_manager unavailable: {e})")
else:
    ASKED = []

    def down():
        ASKED.append(1)
        raise RuntimeError("no database")
    tm._load_tenants = down
    before = tree()
    tp.page_configs_dir("nobody")
    check("nothing is created, nothing raised", tree() == before)
    for _ in range(50):
        tp.page_configs_dir("nobody")
    check("a registry that is down is asked once, not on every call", len(ASKED) == 1, len(ASKED))
    tp._registry_retry_at = 0.0
    tm._load_tenants = lambda: {"late": {"active": False}}
    tp.page_configs_dir("late")
    check("a suspended workspace is still a workspace", os.path.isdir(os.path.join(ROOT, "late", "live", "page_configs")))

TMP.cleanup()
if FAILS:
    print(f"FAIL test_t2466_tenant_dirs: {len(FAILS)} failed")
    sys.exit(1)
print("PASS test_t2466_tenant_dirs")
