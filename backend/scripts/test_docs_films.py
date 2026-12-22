#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2494 -- the films in the documentation (docs_site/films.json, films.py). Without a YouTube id the
published site shows nothing, a preview says "coming soon"; with an id the page holds a picture and a
link, never a player: films.js adds the player after a click. The browser half of the check is
backend/scripts/smoke/verify_t2494_films.cjs."""
import json
import os
import re
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "docs_site"))
import films  # noqa: E402  docs_site/films.py

failed = 0


def check(what, got, want):
    global failed
    ok = got == want
    failed += not ok
    print(f"{'PASS' if ok else 'FAIL'}  {what}" + ("" if ok else f": {got!r} (expected {want!r})"))


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as handle:
        return handle.read()


data = films.load()
check("every film has its four entries", [n for n, f in data.items() if set(f) != {"title", "chapter", "length", "youtube"}], [])
check("every chapter exists in the manual",
      [n for n, f in data.items() if not os.path.isfile(os.path.join(ROOT, "docs/manual/en", f["chapter"]))], [])
check("every recorded film has its picture",
      [n for n, f in data.items() if f["length"] and not os.path.isfile(os.path.join(films.PICTURES, n + ".webp"))], [])
check("no picture without a film", [p for p in os.listdir(films.PICTURES) if data.get(p[:-5], {}).get("length", "") == ""], [])
check("no id stands on two films", len([f for f in data.values() if f["youtube"]]), len({f["youtube"] for f in data.values() if f["youtube"]}))

empty = {"title": "A <b> title", "chapter": "a.md", "length": "1:30", "youtube": ""}
ready = {**empty, "youtube": "abcDEF_-123"}
later = {**ready, "length": ""}
sample = {"empty": empty, "ready": ready, "later": later}
check("published: only films with an id", list(films.shown(sample, False)), ["ready"])
check("preview: also films without an id, never one that is not recorded", list(films.shown(sample, True)), ["empty", "ready"])

soon, link = films.film_html(empty, "../films/empty.webp"), films.film_html(ready, "../films/ready.webp")
check("no id: picture, title, length, coming soon, and nothing to click",
      ("coming soon" in soon, "1:30" in soon, "../films/empty.webp" in soon, "<a" in soon, "youtube" in soon.lower()), (True, True, True, False, False))
check("with an id: a picture and a link, no player and nothing loaded from another server",
      ('data-film="abcDEF_-123"' in link, "<iframe" in link, re.findall(r'src="(https?:[^"]*)', link)), (True, False, []))
check("a title is escaped", "<b> title" in soon or "<b> title" in link, False)

page = "<h1>T</h1>\n<p>Lead.</p>\n<h2>First</h2><p>x</p>"
check("the films stand after the first paragraph", films.insert(page, ["F"]), '<h1>T</h1>\n<p>Lead.</p><div class="films">F</div>\n<h2>First</h2><p>x</p>')
check("a chapter without a lead: right after the title", films.insert("<h1>T</h1><h2>A</h2><p>x</p>", ["F"]), '<h1>T</h1><div class="films">F</div><h2>A</h2><p>x</p>')
check("a chapter without a film is not touched", films.insert(page, []), page)

with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as handle:
    json.dump({"x": {**empty, "youtube": "https://youtu.be/abc"}}, handle)
try:
    films.load(handle.name)
    check("an address in place of an id is refused", "accepted", "refused")
except ValueError:
    check("an address in place of an id is refused", True, True)
os.unlink(handle.name)

script = read("docs_site", "films.js")
check("the player comes from youtube-nocookie.com only, and only in the click handler",
      (re.findall(r"https://[\w.-]+", script), script.index("addEventListener('click'") < script.index("youtube-nocookie")), (["https://www.youtube-nocookie.com"], True))

# The landing page: the same film, prepared, not switched (site/build.py, FILM).
sys.path.insert(0, os.path.join(ROOT, "site"))
import build as site  # noqa: E402  site/build.py
page = read("site", "index.html")
check("landing page: no film from YouTube yet", (site.FILM, "youtube" in page.lower(), "films.js" in page), ("", False, False))
switched = site.with_film(page, "overview", {**data["overview"], "youtube": "abcDEF_-123"})
check("landing page, switched: the film in place of the video, with its script and style",
      (switched.count('data-film="abcDEF_-123"'), "<video" in switched, switched.count("films.js"), switched.count("films.css"), "<iframe" in switched),
      (1, False, 1, 1, False))

sys.exit(1 if failed else 0)
