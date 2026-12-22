#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""test_page_missing_flag.py -- T1809

`router_pageconfig.page_missing` decides whether a reader is told "This page no
longer exists" (the maintainer 2026-09-25) instead of "This page is still empty". It must
agree with `unlinked_pages.dangling_nav_entries`, which drives the designer's
"Menu entries with no page" panel -- otherwise the panel and the page tell two
stories about the same menu entry. Held here:

  * a page with a file in EITHER namespace is not missing (draft-only = being
    built, live-only = draft never opened) -- and gets no `_missing` key;
  * a page with no file anywhere IS missing, and `_unsaved_page` carries the flag;
  * the built-in pages (home, default) are never missing;
  * AGREEMENT: every dangling menu entry is `page_missing`, and no page with a
    file is. Checked over the same synthetic tenant both functions read.

Synthetic directories under a temp PANEL_DATA_DIR -- no Baserow, no production
data, so it belongs in CI.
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


def main():
    tmp = tempfile.mkdtemp(prefix="t1809miss-")
    os.environ["PANEL_DATA_DIR"] = tmp
    try:
        from backend.router_pageconfig import page_missing, _unsaved_page
        from backend.unlinked_pages import dangling_nav_entries
        from backend.tenant_paths import BUILTIN_PAGE_LABELS

        t = "t-mix"
        nav = ["pg_live", "pg_draft", "pg_gone", "pg_also_gone"]
        for ns in ("draft", "live"):
            _write(os.path.join(tmp, t, ns, "sidebar_config", "full_config.json"),
                   {"sections": [{"id": "ops", "label": "ops",
                                  "subs": [{"id": p, "label": p.upper()} for p in nav]}]})
        _write(os.path.join(tmp, t, "live", "page_configs", "pg_live.json"), {"pageId": "pg_live", "_v": 3, "views": []})
        _write(os.path.join(tmp, t, "draft", "page_configs", "pg_draft.json"), {"pageId": "pg_draft", "_v": 3, "views": []})

        failures = []
        expect = {"pg_live": False, "pg_draft": False, "pg_gone": True, "pg_also_gone": True}
        for pid, want in expect.items():
            got = page_missing(pid, t)
            if got is not want:
                failures.append("page_missing(%s) = %r, expected %r" % (pid, got, want))
            flag = _unsaved_page(pid, t).get("_missing", False)
            if flag is not want:
                failures.append("_unsaved_page(%s)['_missing'] = %r, expected %r" % (pid, flag, want))

        for pid in BUILTIN_PAGE_LABELS:
            if page_missing(pid, t):
                failures.append("built-in page %s reported missing" % pid)
            if "_missing" in _unsaved_page(pid, t):
                failures.append("built-in page %s carries _missing" % pid)

        dangling = {r["page_id"] for r in dangling_nav_entries(t)}
        for pid in nav:
            if (pid in dangling) != page_missing(pid, t):
                failures.append("DISAGREEMENT on %s: dangling=%s page_missing=%s"
                                % (pid, pid in dangling, page_missing(pid, t)))

        if failures:
            for f in failures:
                print("FAIL  " + f)
            print("test_page_missing_flag: %d failure(s)" % len(failures))
            return 1
        print("test_page_missing_flag: OK (%d pages, %d built-ins, agrees with dangling_nav_entries)"
              % (len(expect), len(BUILTIN_PAGE_LABELS)))
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
