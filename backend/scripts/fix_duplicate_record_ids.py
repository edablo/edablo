#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2263: repair record layouts / record forms whose section id or widget key
occurs more than once in one table's collection.

    python3 backend/scripts/fix_duplicate_record_ids.py <file.json> [...]          # dry run
    python3 backend/scripts/fix_duplicate_record_ids.py --root <edablo-data>       # dry run, every
                                                                                   #   tenant, live + draft
    ... --apply                                                                    # write

The FIRST occurrence of an id keeps it (every first-match lookup already resolves
to it, so that layout behaves exactly as before); each LATER occurrence gets a
fresh `sec_` / `w_` id and the grid entries of its zone follow. Config, buttons,
views, role allowlists (they live in the section header, T1141) and geometry are
not touched -- see recordlayout_ids.remint_duplicate_inner_ids.

Live and draft are repaired independently but the same way: a new id is DERIVED
from (layout/form id, old id), so the same copy gets the same new id in both
namespaces (section_rules keys one map by section id across both) and a second
run changes nothing.

--apply leaves `<file>.bak-t2263-<stamp>` next to every file it changes (same
owner and mode), bumps the collection revision (an open designer gets the T1025
"reload" 409 instead of writing its stale twins back) and keeps the file owner.
"""
import glob
import json
import os
import shutil
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from backend import recordlayout_schema as R  # noqa: E402
from backend import recordlayout_ids as I  # noqa: E402
from backend.atomic_json import write_json_atomic  # noqa: E402

_KINDS = {"record_layouts": ("layouts", "layoutId", R.stamp_record_layouts_rev),
          "record_forms": ("forms", "formId", R.stamp_record_forms_rev)}


def _kind_of(path, cfg):
    parent = os.path.basename(os.path.dirname(os.path.abspath(path)))
    if parent in _KINDS:
        return parent
    if isinstance(cfg, dict) and isinstance(cfg.get("forms"), list):
        return "record_forms"
    return "record_layouts"


def _files(root):
    out = []
    for ns in ("live", "draft"):
        for kind in _KINDS:
            out += sorted(glob.glob(os.path.join(root, "*", ns, kind, "*.json")))
    return out


def fix_file(path, apply, stamp):
    with open(path, encoding="utf-8") as fh:
        cfg = json.load(fh)
    kind = _kind_of(path, cfg)
    coll, idk, restamp = _KINDS[kind]
    dsec, dwid = I.duplicate_inner_ids(cfg, coll, idk)
    if not dsec and not dwid:
        return 0, 0
    stored = json.loads(json.dumps(cfg))
    changes = I.remint_duplicate_inner_ids(cfg, coll, idk)
    asec, awid = I.duplicate_inner_ids(cfg, coll, idk)
    print("%s: %d section + %d widget id(s) duplicated -> %d re-minted%s"
          % (path, len(dsec), len(dwid), len(changes), "" if apply else "  [dry run]"))
    for item, what, old, new in changes:
        print("   %-28s %-7s %s -> %s" % (item[:28], what, old, new))
    if asec or awid:
        print("   REFUSING: still duplicated after the repair:", sorted(asec), sorted(awid), file=sys.stderr)
        return len(changes), 1
    if not apply:
        return len(changes), 0
    st = os.stat(path)
    bak = "%s.bak-t2263-%s" % (path, stamp)
    shutil.copy2(path, bak)
    cfg = restamp(cfg, stored)
    write_json_atomic(path, cfg, ensure_ascii=False, indent=2)
    for p in (path, bak):
        try:
            os.chown(p, st.st_uid, st.st_gid)
            os.chmod(p, st.st_mode & 0o7777)
        except PermissionError:
            pass
    print("   written; backup:", bak)
    return len(changes), 0


def main(argv):
    apply = "--apply" in argv
    paths, it = [], iter(argv)
    for a in it:
        if a == "--apply":
            continue
        if a == "--root":
            paths += _files(next(it, ""))
            continue
        paths.append(a)
    if not paths:
        print(__doc__)
        return 2
    stamp = time.strftime("%Y%m%d-%H%M%S")
    total = files = rc = 0
    for p in paths:
        try:
            n, bad = fix_file(p, apply, stamp)
        except (OSError, ValueError) as exc:
            print("ERR %s: %s" % (p, exc), file=sys.stderr)
            rc = 1
            continue
        total += n
        files += 1 if n else 0
        rc = rc or bad
    print("== %d file(s) with duplicates, %d id(s) re-minted%s"
          % (files, total, "" if apply else " [dry run -- nothing written]"))
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
