#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_version_history_excluded.py -- T1517: an interface version
freezes the CONFIGS, never the Designer's undo bin; and restoring one never takes
today's bin away.

Why this is a test and not a one-line diff. `page_configs/.history` is a ROTATING
bin: every save_page_config drops a snapshot there and keeps the last 20. Publish
froze that whole bin into each of the 20 retained versions, so the store held a bin
of bins. Measured on the live volume 2026-09-06, before the fix:

    edablo-data total                429 MB / 24 256 files
    versions/<id>/*/.history         325 MB / 18 792 files   = 76% of bytes, 77% of files
    one northwind version                  17 MB, of which 14 MB was .history

and every byte of it went offsite HOURLY (cron.d/edablo-data-mirror) plus once more
in the nightly dump. Nothing ever read it: a rollback restores configs, and the undo
a user reaches for is the one in the tree they are editing.

The second half is the part that bites back. rollback reuses the publish swap, which
makes the destination an EXACT mirror of its source -- so the moment a snapshot stops
carrying .history, a rollback would delete the live (and with reset_draft, the draft)
bin outright. That is KL-662's shape: a cleanup that quietly destroys an undo. Hence
`preserve=('.history',)`, and hence the CONTROLs below, which fail if the exclusion
is ever "fixed" by simply letting the swap wipe the bin.

Pure python, no server: PANEL_DATA_DIR points at a tmpdir and the tenant tree is
built by hand.
    python3 backend/scripts/test_version_history_excluded.py
"""
import json
import os
import shutil
import sys
import tempfile

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
from backend.scripts.skip_policy import skip_import  # noqa: E402

_DIR = tempfile.mkdtemp(prefix="verhist_")
os.environ["PANEL_DATA_DIR"] = _DIR

try:
    from backend import interface_versions as IV
    from backend.tenant_paths import interface_dir, interface_versions_dir, NS_DRAFT, NS_LIVE
except Exception as e:   # noqa: BLE001 -- a missing dependency is a skip, not a failure
    skip_import("test_version_history_excluded", e)

TENANT = "t1517"
passed = failed = 0


def ok(label, cond, extra=''):
    global passed, failed
    passed += bool(cond)
    failed += (not cond)
    print(("PASS" if cond else "FAIL") + "  " + label + (("  => " + str(extra)) if (extra and not cond) else ""))


def write(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f)


def read(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def bin_dir(ns):
    return os.path.join(interface_dir(TENANT, "page_configs", ns), ".history")


def seed(ns, marker):
    """A namespace with one page config and a two-entry undo bin."""
    write(os.path.join(interface_dir(TENANT, "page_configs", ns), "p1.json"), {"v": marker})
    for stamp in ("1000", "2000"):
        write(os.path.join(bin_dir(ns), "p1", stamp + ".json"), {"v": marker + "-old-" + stamp})


seed(NS_LIVE, "live1")
seed(NS_DRAFT, "draft1")

# ---------------------------------------------------------------- the snapshot
entry = IV.record_publish_version(TENANT, title="first")
vdir = os.path.join(interface_versions_dir(TENANT), entry["version_id"])

ok("a version was written", os.path.isdir(vdir), vdir)
ok("it froze the page config", read(os.path.join(vdir, "page_configs", "p1.json")) == {"v": "live1"})
ok("...and it did NOT freeze the undo bin",
   not os.path.exists(os.path.join(vdir, "page_configs", ".history")),
   sorted(os.listdir(os.path.join(vdir, "page_configs"))))
ok("no .history survives ANYWHERE under the version (not just page_configs)",
   [p for p, _d, _f in os.walk(vdir) if os.path.basename(p) == ".history"] == [])

# CONTROL: excluding is not the same as moving. The tree being published must keep
# the bin it had -- a snapshot reads, it does not consume.
ok("CONTROL: the LIVE bin is untouched by taking a snapshot",
   sorted(os.listdir(os.path.join(bin_dir(NS_LIVE), "p1"))) == ["1000.json", "2000.json"])

# ---------------------------------------------------------------- the rollback
# Move both trees on: a new config value and a THIRD bin entry that exists only now.
write(os.path.join(interface_dir(TENANT, "page_configs", NS_LIVE), "p1.json"), {"v": "live2"})
write(os.path.join(interface_dir(TENANT, "page_configs", NS_DRAFT), "p1.json"), {"v": "draft2"})
for ns in (NS_LIVE, NS_DRAFT):
    write(os.path.join(bin_dir(ns), "p1", "3000.json"), {"v": ns + "-newest"})

IV.rollback_to_version(TENANT, entry["version_id"], reset_draft=True)

ok("rollback restored the frozen config to LIVE",
   read(os.path.join(interface_dir(TENANT, "page_configs", NS_LIVE), "p1.json")) == {"v": "live1"})
ok("rollback with reset_draft restored it to DRAFT too",
   read(os.path.join(interface_dir(TENANT, "page_configs", NS_DRAFT), "p1.json")) == {"v": "live1"})

# THE REGRESSION THIS FILE EXISTS FOR. The swap mirrors its source; the source no
# longer has a bin; without `preserve` both of these are empty directories now.
for ns in (NS_LIVE, NS_DRAFT):
    got = sorted(os.listdir(os.path.join(bin_dir(ns), "p1"))) if os.path.isdir(os.path.join(bin_dir(ns), "p1")) else None
    ok("the %s undo bin SURVIVED the rollback, newest entry included" % ns,
       got == ["1000.json", "2000.json", "3000.json"], got)
    if got and "3000.json" in got:
        ok("...and it is THIS tree's bin, not a copy frozen at publish time",
           read(os.path.join(bin_dir(ns), "p1", "3000.json")) == {"v": ns + "-newest"})

# An OLD snapshot (taken before this fix) still carries a bin. Restoring one must
# not push that stale bin over today's -- same `preserve`, opposite direction.
legacy = IV.record_publish_version(TENANT, title="legacy-shaped")
lvid = legacy["version_id"]
write(os.path.join(interface_versions_dir(TENANT), lvid, "page_configs", ".history", "p1", "9.json"),
      {"v": "stale-frozen"})
write(os.path.join(bin_dir(NS_LIVE), "p1", "4000.json"), {"v": "live-newest"})
IV.rollback_to_version(TENANT, lvid)
cur = sorted(os.listdir(os.path.join(bin_dir(NS_LIVE), "p1")))
ok("restoring a PRE-FIX version does not overwrite today's bin with its frozen one",
   "4000.json" in cur and "9.json" not in cur, cur)

# CONTROL: `preserve` must be a no-op where there is nothing to preserve -- a first
# publish, or a subdir with no bin at all. It must not invent a directory.
shutil.rmtree(bin_dir(NS_LIVE), ignore_errors=True)
fresh = IV.record_publish_version(TENANT, title="no bin at all")
IV.rollback_to_version(TENANT, fresh["version_id"])
ok("CONTROL: a tree with no bin rolls back cleanly and gains no empty .history",
   not os.path.exists(bin_dir(NS_LIVE)) and
   read(os.path.join(interface_dir(TENANT, "page_configs", NS_LIVE), "p1.json")) == {"v": "live1"})

print("\n%d passed, %d failed" % (passed, failed))
shutil.rmtree(_DIR, ignore_errors=True)
sys.exit(1 if failed else 0)
