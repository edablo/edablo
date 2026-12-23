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
check("comparison: every cell has a key word and one source", [c["text"] for c in cells if ("url" in c) == ("doc" in c) or not c.get("label") or not c.get("big")], [])
check("comparison: every source is the maker's own https page",
      [c["url"] for c in cells if "url" in c and not re.match(
          r"https://(support\.airtable\.com|(?:docs\.)?retool\.com|about\.appsheet\.com|www\.microsoft\.com|github\.com/edablo|learn\.microsoft\.com)/", c["url"])], [])
block = page[page.index("<!-- compare:start"):page.index("<!-- compare:end")]
under = block[block.index("</table>"):]
check("comparison: every source stands under the table, once, with the date",
      ([url for _, links in build.compare_sources(data) for _, url, _ in links if under.count(f'href="{url}"') != 1],
       f'Sources, all read on {data["checked"]}:' in under), ([], True))
check("comparison: every key word is on the page", block.count("<strong>"), len(cells))
check("comparison: Free is said of the self-hosted edablo only, and the server's cost with it",
      [c["text"] for r in data["rows"] for c in r["cells"][:1] if c["big"] == "Free"],
      ["Self-hosted, open source. The server you run it on costs money."])
check("comparison: a date", bool(re.fullmatch(r"\d{4}-\d\d-\d\d", data["checked"])), True)

# "Fields that do more" (T2383): real pictures, chapters that exist, and Baserow gets its due.
block = page[page.index("<!-- fields:start"):page.index("<!-- fields:end")]
check("fields: six to eight tiles", 6 <= len(build.FIELD_TILES) <= 8 and block.count('class="tile"') == len(build.FIELD_TILES), True)
check("fields: every tile is cut from a picture of the product, and the cut-out is there",
      [t[3] for t in build.FIELD_TILES if not os.path.isfile(os.path.join(ROOT, "docs/screenshots", t[3]))
       or not os.path.isfile(os.path.join(ROOT, "site", build.field_thumb(t[3])))], [])


def has_heading(chapter):
    path, _, anchor = chapter.partition("#")
    with open(os.path.join(ROOT, build.MANUAL, path), encoding="utf-8") as handle:
        slugs = [re.sub(r"[\s-]+", "-", re.sub(r"[^\w\s-]", "", h.lower())).strip("-") for h in re.findall(r"^#+ (.+)$", handle.read(), re.M)]
    return not anchor or anchor in slugs


check("fields: every tile leads to a heading that exists", [t[2] for t in build.FIELD_TILES if not has_heading(t[2])], [])
check("fields: the page names Baserow with thanks and never says what it cannot do",
      ("thankful" in block, [w for w in ("Baserow cannot", "Baserow can't", "Baserow does not") if w in block]), (True, []))
with open(os.path.join(ROOT, build.FIELD_CHAPTER), encoding="utf-8") as handle:
    beyond = handle.read()
marks, listed = set(re.findall(r"\[(\d+)\]", beyond)), set(re.findall(r"^(\d+)\. \[", beyond, re.M))
check("fields: every source number of the Baserow chapter is listed, and every listed one used", marks, listed)

# the maintainer approved this sentence word for word (2026-12-23).
check("the sentence about your own assistant stands on the page once, as approved", page.count(
    "Build with the AI assistant you already work with: if it has worked with you for a while, "
    "it often knows your business better than an AI that starts from nothing."), 1)

# T2387: Server stats is a window of our own developers only -- not a page of the public documentation.
manual = os.path.join(ROOT, "docs/manual/en")
found = [os.path.relpath(os.path.join(d, f), ROOT) for d, _, names in os.walk(manual) for f in names
         if f == "server-stats.md" or (f.endswith(".md") and "server-stats" in open(os.path.join(d, f), encoding="utf-8").read())]
check("no Server stats page or link in the public manual", found, [])

# Hosting is something to ask about on this page, not an offer.
check("the page sells no hosting", [s for s in ("for a fee", "hosted by us", "We host edablo", "or hosted<") if s in page], [])
check("the offer of a commercial licence stays in the manual",
      "commercial licence" in open(os.path.join(ROOT, "docs/manual/en/support.md"), encoding="utf-8").read(), True)

# A shared link gets a title, a text and a picture (crawlers need absolute addresses).
from struct import unpack  # noqa: E402
tags = dict(re.findall(r'<meta (?:property|name)="((?:og|twitter):[^"]+)" content="([^"]*)">', page))
title = re.search(r"<title>(.*?)</title>", page).group(1)
text = re.search(r'<meta name="description" content="([^"]*)">', page).group(1)
check("share: canonical address", re.findall(r'<link rel="canonical" href="([^"]*)">', page), ["https://edablo.com/"])
check("share: title and description are the page's own",
      (tags.get("og:title"), tags.get("twitter:title"), tags.get("og:description"), tags.get("twitter:description")),
      (title, title, text, text))
check("share: og:url and the large Twitter card", (tags.get("og:url"), tags.get("twitter:card")), ("https://edablo.com/", "summary_large_image"))
check("share: the picture's address is absolute", (tags.get("og:image"), tags.get("twitter:image")),
      ("https://edablo.com/img/share.png",) * 2)
check("share: the picture has an alt text", bool(tags.get("og:image:alt")) and tags.get("twitter:image:alt") == tags.get("og:image:alt"), True)
picture = os.path.join(ROOT, "site/img/share.png")
check("share: the picture exists", os.path.isfile(picture), True)
if os.path.isfile(picture):
    with open(picture, "rb") as handle:
        size = unpack(">II", handle.read(24)[16:24])
    check("share: the picture is 1200 x 630, as the tags say",
          (size, tags.get("og:image:width"), tags.get("og:image:height")), ((1200, 630), "1200", "630"))
    check("share: the picture is under 300 KB", os.path.getsize(picture) < 300_000, True)
check("a phone keeps the Docs link in the header", '<a class="top-docs" data-doc=' in page and ".top-nav a.top-docs { display: inline-flex; }" in css, True)
with open(os.path.join(ROOT, "docs_site/overrides/main.html"), encoding="utf-8") as handle:
    docs_head = handle.read()
check("docs site: the same tags, a title per page (docs_site/build.py checks every built page)",
      [k for k in ("og:title", "og:description", "og:url", "og:image", "og:image:width", "og:image:height",
                   "og:image:alt", "twitter:card", "twitter:image") if f'"{k}"' not in docs_head] +
      ([] if "page.title" in docs_head else ["page.title"]), [])

sys.exit(1 if failed else 0)
