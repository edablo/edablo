#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2383 -- the landing page (site/) says what the code says: its widget grid is every
page-widget type of the registry, each documentation link points at a file that exists,
and every documentation link points at its final page on docs.edablo.com (the maintainer 13:42, T2390)."""
import os
import subprocess
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "site"))
import build  # noqa: E402  site/build.py

failed = 0


def check(what, got, want):
    global failed
    ok = got == want
    failed += not ok
    print(f"{'PASS' if ok else 'FAIL'}  {what}: {got}" + ("" if ok else f" (expected {want})"))


out = subprocess.run([sys.executable, os.path.join(ROOT, "site/build.py"), "--check"], capture_output=True, text=True)
check("index.html matches the registry and the docs links (else: python3 site/build.py)", out.returncode, 0)
if out.returncode:
    print(out.stdout + out.stderr)

items = build.widgets()
check("every widget of the registry is on the page", len(items), len(build.widget_keys()))
check("no widget without a manual chapter", [w["type"] for w in items if not w["chapter"]], [])
with open(build.PAGE, encoding="utf-8") as handle:
    page = handle.read()
import re  # noqa: E402
docs = sorted(set(re.findall(r'data-doc="([^"#]+)', page)))
check("every data-doc target exists in the repository", [d for d in docs if not os.path.isfile(os.path.join(ROOT, d))], [])
check("every data-doc target is part of the documentation site", [d for d in docs if build.staged_name(d) is None], [])

check("manual chapter", build.doc_url("docs/manual/en/widgets/map.md"), "https://docs.edablo.com/widgets/map.html")
check("manual start = the documentation site", build.doc_url("docs/manual/en/README.md"), "https://docs.edablo.com/")
check("self-hosting guide", build.doc_url("selfhosted/README.md"), "https://docs.edablo.com/install.html")
check("no preview link on the page", "/docs-preview/" in page, False)
check("no link into the repository's files instead of the docs", "github.com/edablo/edablo/blob/" in page or "github.com/edablo/edablo/tree/" in page, False)
check("GitHub button points at the project", 'href="https://github.com/edablo/edablo"' in page, True)
check("no public demo at the start: nothing links to demo.edablo.com (the maintainer 2026-12-22)", "demo.edablo.com" in page, False)
check("'Watch the video' jumps to the video section of the page",
      '<a class="btn" href="#video">Watch the video</a>' in page and page.count('id="video"') == 1, True)
with open(os.path.join(ROOT, "site/style.css"), encoding="utf-8") as handle:
    css = handle.read()
check("light only, also in a browser set to dark",
      "color-scheme: only light;" in css and '<meta name="color-scheme" content="only light">' in page and "prefers-color-scheme" not in css, True)
check("React's attribute names do not reach the plain HTML", "fillRule" in page or "clipRule" in page, False)
check("the demo video is on the page, muted, no autoplay, poster first",
      bool(re.search(r'<video[^>]*src="img/demo\.mp4"', page)) and "autoplay" not in page and 'poster="img/demo-poster.png"' in page
      and 'preload="none"' in page and all(os.path.isfile(os.path.join(ROOT, "site/img", f)) for f in ("demo.mp4", "demo-poster.png")), True)

# The comparison: no fact without its source and the date it was read (the maintainer 2026-12-21).
data = build.comparison()
cells = [c for r in data["rows"] for c in r["cells"]]
check("comparison: every row has a cell for every product", {len(r["cells"]) for r in data["rows"]}, {len(data["products"])})
check("comparison: every cell has one source", [c["text"] for c in cells if ("url" in c) == ("doc" in c) or not c.get("label")], [])
check("comparison: every source is the maker's own https page",
      [c["url"] for c in cells if "url" in c and not re.match(
          r"https://(support\.airtable\.com|retool\.com|about\.appsheet\.com|www\.microsoft\.com|github\.com/edablo|learn\.microsoft\.com)/", c["url"])], [])
check("comparison: every cell on the page is marked 'from docs' with the date",
      page.count(f'<small>from docs, {data["checked"]}: <a '), len(cells))
check("comparison: a date", bool(re.fullmatch(r"\d{4}-\d\d-\d\d", data["checked"])), True)

sys.exit(1 if failed else 0)
