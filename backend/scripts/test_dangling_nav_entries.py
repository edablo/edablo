#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""test_dangling_nav_entries.py -- T1809

`dangling_nav_entries` reports menu entries whose page config does not exist.
It is the mirror of `unlinked_pages`, and the pair has one invariant worth
holding: **no page id may appear in both**. A page cannot simultaneously hang
off no menu entry and be a menu entry with no page, so an overlap means the two
functions have drifted apart about what "in the menu" means -- which is exactly
what would happen if one of them started reading full_config.json directly
instead of going through `sidebar_page_map`.

The other two rules are the ones a caller would get wrong first:
  * the built-in pages (home, default) are NEVER dangling. `sidebar_page_map`
    seeds them deliberately (T1084 S4) and they are reachable without a nav
    entry by design, so counting them would report every healthy tenant.
  * a page present in EITHER namespace is not dangling. Draft-only is a page
    being built; live-only is a page whose draft was never opened.

Runs against synthetic directories under a temp PANEL_DATA_DIR -- no Baserow, no
production data, so it belongs in CI.
"""
import json
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)


def _write(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False)


def _tenant(root, tenant, nav_by_ns, pages_by_ns):
    """nav_by_ns: {ns: [(section, [page ids])]}, pages_by_ns: {ns: [page ids]}"""
    for ns, sections in nav_by_ns.items():
        _write(os.path.join(root, tenant, ns, "sidebar_config", "full_config.json"),
               {"sections": [{"id": sec, "label": sec,
                              "subs": [{"id": p, "label": p.upper()} for p in pages]}
                             for sec, pages in sections]})
    for ns, pages in pages_by_ns.items():
        for p in pages:
            _write(os.path.join(root, tenant, ns, "page_configs", p + ".json"),
                   {"pageId": p, "_v": 3, "views": []})


def main():
    tmp = tempfile.mkdtemp(prefix="t1809-")
    os.environ["PANEL_DATA_DIR"] = tmp
    try:
        from backend.unlinked_pages import dangling_nav_entries
        from backend.tenant_paths import BUILTIN_PAGE_LABELS

        # nav: one section with four entries; files: two of them, split across
        # the namespaces so the "either namespace counts" rule is exercised.
        _tenant(tmp, "t-mix",
                {"draft": [("ops", ["pg_live", "pg_draft", "pg_gone", "pg_also_gone"])],
                 "live":  [("ops", ["pg_live", "pg_draft", "pg_gone", "pg_also_gone"])]},
                {"live": ["pg_live"], "draft": ["pg_draft"]})
        # a clean tenant: every entry has a file
        _tenant(tmp, "t-clean",
                {"live": [("ops", ["pg_a", "pg_b"])]},
                {"live": ["pg_a", "pg_b"]})
        # draft-only entry, file missing -> dangling, and reported as draft only
        _tenant(tmp, "t-draftnav",
                {"draft": [("ops", ["pg_new"])]},
                {"live": []})

        failures = []

        rows = dangling_nav_entries("t-mix")
        ids = sorted(r["page_id"] for r in rows)
        if ids != ["pg_also_gone", "pg_gone"]:
            failures.append("t-mix: expected the two entries with no file in either "
                            "namespace, got %s" % ids)
        else:
            print("ok    an entry with a file in EITHER namespace is not dangling (2 of 4)")

        if any(r["page_id"] in BUILTIN_PAGE_LABELS for r in rows):
            failures.append("t-mix: a built-in page (%s) was reported as dangling; "
                            "sidebar_page_map seeds those on purpose"
                            % ", ".join(sorted(BUILTIN_PAGE_LABELS)))
        else:
            print("ok    built-in pages (%s) are never reported"
                  % ", ".join(sorted(BUILTIN_PAGE_LABELS)))

        row = next((r for r in rows if r["page_id"] == "pg_gone"), {})
        if row.get("section") != "ops" or row.get("label") != "PG_GONE":
            failures.append("t-mix: the row must carry the section and the label as the "
                            "menu reads them, got section=%r label=%r"
                            % (row.get("section"), row.get("label")))
        else:
            print("ok    a row names its section and its menu label, not just the id")

        if dangling_nav_entries("t-clean"):
            failures.append("t-clean: a tenant whose entries all have files must report "
                            "nothing, got %s" % dangling_nav_entries("t-clean"))
        else:
            print("ok    a clean tenant reports nothing")

        draft_rows = dangling_nav_entries("t-draftnav")
        if [r["namespaces"] for r in draft_rows] != [["draft"]]:
            failures.append("t-draftnav: a draft-only entry must be reported as draft "
                            "only (publishing removes it), got %s"
                            % [r.get("namespaces") for r in draft_rows])
        else:
            print("ok    a draft-only entry is marked draft-only")

        # The pair invariant: the two inventories must never name the same page.
        from backend.unlinked_pages import unlinked_pages
        for tenant in ("t-mix", "t-clean", "t-draftnav"):
            both = ({r["page_id"] for r in dangling_nav_entries(tenant)}
                    & {r["page_id"] for r in unlinked_pages(tenant)})
            if both:
                failures.append("%s: %s reported BOTH as an unlinked page and as a "
                                "dangling entry -- the two inventories disagree about "
                                "what 'in the menu' means"
                                % (tenant, ", ".join(sorted(both))))
        if not any("reported BOTH" in f for f in failures):
            print("ok    no page is both an unlinked page and a dangling entry")

        for f in failures:
            print("FAIL  " + f)
        print("\n%d passed, %d failed" % (6 - len(failures), len(failures)))
        return 1 if failures else 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
