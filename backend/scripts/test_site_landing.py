#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2383 -- the landing page (site/) says what the code says: its widget grid is every
page-widget type of the registry and every view a data widget offers, each documentation link points at a file that exists,
and every documentation link points at its final page on docs.edablo.com (the maintainer 13:42, T2390)."""
import os
import subprocess
import sys
from xml.etree import ElementTree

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
types, names = [w["type"] for w in items], [w["name"].lower() for w in items]
check("every widget of the registry is on the page, except the frame of the views",
      sorted(t for t in types if t.startswith("widget:")), sorted("widget:" + k for k in build.widget_keys() if k != build.FRAME))
check("every view has a tile, of its own or of the widget of the same name (T2685)",
      [label for _, label in build.view_types() if label.lower() not in names], [])
check("no name stands there twice", sorted({n for n in names if names.count(n) > 1}), [])
check("Calendar and Kanban are tiles of their own", {"view:calendar", "view:kanban"} <= set(types), True)
check("the views come right after Table",
      types[0] == "widget:table" and [t.startswith("view:") for t in types[1:]] == sorted((t.startswith("view:") for t in types[1:]), reverse=True), True)
check("no tile without a picture (T2689)", [w["type"] for w in items if not w["picture"]], [])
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
check("the orange button of the first screen jumps to the install command (the maintainer 2026-12-23)",
      '<a class="btn btn-primary" href="#self-host">Install it on your server</a>' in page and page.count('id="self-host"') == 1
      and page.index('id="self-host"') < page.index("curl -fsSL https://edablo.com/install.sh"), True)
check("no public demo at the start: nothing links to demo.edablo.com (the maintainer 2026-12-22)", "demo.edablo.com" in page, False)
# T2620: the demos at edablo.com/demo, open to everyone.
check("the first screen offers the demo right after the install button",
      bool(re.search(r'href="#self-host">Install it on your server</a>\s*<a class="btn" href="https://edablo\.com/demo/">Try a demo</a>', page)), True)
uses = page[page.index("<!-- uses:start"):page.index("<!-- uses:end")]
check("each demo that is ready has its tile, and no tile leads to another one",
      sorted(re.findall(r'<a class="tile" href="https://edablo\.com/demo/([^"]*)">', uses)), sorted(build.ready_demos()))
check("under the tiles: first try the demos, then the films (T2746)",
      re.findall(r'<a href="([^"]+)">', uses), ["https://edablo.com/demo/", "https://docs.edablo.com/films.html"])
check("a tile without a demo has no link", uses.count("<article ") + uses.count('<a class="tile"'), len(build.USE_TILES))
# every tile has its demo since T2665, so the order is asked with only the last one ready
one = build.uses_section([build.USE_TILES[-1][2]])
check("the tiles with a demo come first", (one.count('<a class="tile"'), one.index('<a class="tile"') < one.index("<article ")), (1, True))
check("a demo that is not ready loses its link, not its tile",
      (build.uses_section([]).count('<a class="tile"'), build.uses_section([]).count("<article ")), (0, len(build.USE_TILES)))
with open(os.path.join(ROOT, "frontend/src/demo/demoContext.js"), encoding="utf-8") as handle:
    demo_app = handle.read()
    check("'Use this template' in the demo leads to the install section of this page, not to a sign-in",
          "base === '/demo' ? '/' : '/site-preview/'" in demo_app and "siteHref(base) + '#self-host'" in demo_app and page.count('id="self-host"') == 1, True)
check("'Watch the video' jumps to the video section of the page",
      '<a class="btn" href="#video">Watch the video</a>' in page and page.count('id="video"') == 1, True)
with open(os.path.join(ROOT, "site/style.css"), encoding="utf-8") as handle:
    css = handle.read()
check("light only, also in a browser set to dark",
      "color-scheme: only light;" in css and '<meta name="color-scheme" content="only light">' in page and "prefers-color-scheme" not in css, True)
check("React's attribute names do not reach the plain HTML", "fillRule" in page or "clipRule" in page, False)
check("the demo video is on the page, no autoplay, poster first",
      bool(re.search(r'<video[^>]*src="img/demo\.mp4"', page)) and "autoplay" not in page and 'poster="img/demo-poster.png"' in page
      and 'preload="none"' in page and all(os.path.isfile(os.path.join(ROOT, "site/img", f)) for f in ("demo.mp4", "demo-poster.png")), True)

ai_part = page[page.index('<section id="ai"'):page.index('<section id="features"')]
check("the film about building with AI opens its section: a picture first, the player after a click",
      (ai_part.count("data-film="), ai_part.index("data-film=") < ai_part.index('class="tiles"'), "<iframe" in page), (1, True, False))
check("... its script, its look and its picture are there, the first two as in the documentation",
      ('src="films.js"' in page, 'href="films.css"' in page, os.path.isfile(os.path.join(ROOT, "site/img/ai-build-page.webp")),
       all(open(os.path.join(ROOT, "site", f), "rb").read() == open(os.path.join(ROOT, "docs_site", f), "rb").read()
           for f in ("films.js", "films.css"))), (True, True, True, True))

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
       f'Sources, {build.read_on(data)}:'.replace('"', "&quot;") in under), ([], True))
check("comparison: a row read on another day says so", [r["checked"] in build.read_on(data) for r in data["rows"] if "checked" in r], [True])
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

# T2571: the learning table. The maintainer 2026-12-24: it must say indexed, weight and keeps learning,
# and claim nothing the guide does not say, so the guide's first lines carry the same words.
tile = page[page.index('id="learning"'):page.index("</article>", page.index('id="learning"'))]
with open(os.path.join(ROOT, "docs/manual/en/administration/ai-learning.md"), encoding="utf-8") as handle:
    guide = handle.read().split("\n1. ")[0]
check("learning: the tile says keeps learning, indexed and weight, and links the guide",
      [w for w in ("keeps learning", "indexed table", "has a weight", 'data-doc="docs/manual/en/administration/ai-learning.md"') if w not in tile], [])
check("learning: the guide's first lines say the same", [w for w in ("**indexed**", "**weight**", "keeps learning") if w not in guide], [])

# T2661: "Build it by talking". The first screen, the section, and nothing that is not proven.
HEADLINE = "Build your company's panel with your own AI"
hero = page[page.index('<section class="hero">'):page.index("</section>")]
talk = page[page.index('<section id="ai"'):page.index("</section>", page.index('<section id="ai"'))]
check("first screen: the headline, and the name above it in lowercase",
      (page.count("<h1>"), f"<h1>{HEADLINE}</h1>" in hero, hero.index(">edablo</span>") < hero.index("<h1>")), (1, True, True))
check("title, share preview and share picture say the same",
      [t for t in re.findall(r'<title>(.*?)</title>|<meta property="og:title" content="(.*?)">|<meta property="og:image:alt" content="(.*?)">', page)
       if HEADLINE.lower() not in "".join(t).lower().replace("&#x27;", "'")], [])
check("description, share preview and structured data name Claude and the server",
      [d for d in re.findall(r'<meta (?:name="description"|property="og:description") content="(.*?)">|"description": "(.*?)"', page)
       if "Tell Claude what you need" not in "".join(d) or "own server" not in "".join(d)], [])
check("first screen: it asks before it changes, and a person publishes", ("Nothing has changed yet" in hero, "then publish it" in hero), (True, True))
# the maintainer 2026-12-28: ChatGPT may be named for work with data; building stays Claude only until it is proven (T2661 S1).
# So every text that names it stands here, word for word; the comparison is about the other makers.
without_table = page.replace(page[page.index("<!-- compare:start"):page.index("<!-- compare:end")], "")
check("no other AI is named", [w for w in ("Copilot", "Gemini") if w in without_table], [])
check("ChatGPT: not in the head of the page, not on the first screen", ("ChatGPT" in build.plain(hero), "ChatGPT" in page[:page.index("<script")]), (False, False))
sections = re.findall(r'<section id="([a-z-]+)"', page)
check("order: video, build by talking, what you build", sections[sections.index("video"):][:3], ["video", "ai", "features"])
check("menu: AI comes first and leads to the section", re.search(r'id="top-links">\s*<a href="([^"]+)">([^<]+)<', page).groups(), ("#ai", "AI"))
check("AI: how to connect it, and that it is optional",
      ('data-doc="docs/manual/en/connect-your-ai.md"' in talk, "AI is optional. Everything can also be set up by hand." in talk, 'id="learning"' in talk), (True, True, True))
said = [build.plain(p) for p in re.findall(r"<(?:p|li|h3)\b[^>]*>(.*?)</(?:p|li|h3)>", without_table, re.S)]
answers = dict(build.faq_pairs(page))
check("ChatGPT: named for work with data only, in these four texts", [s for s in said if "ChatGPT" in s], [
    '"Which deliveries go out on Monday?" Ask in the panel, or ask Claude or ChatGPT. They can also find, add and change records. Nothing is saved before you say yes.',
    "You build with Claude. For work with your data you can also connect ChatGPT.",
    answers["Where is my data?"], answers["Do I have to use AI, and what does it cost?"]])
check("ChatGPT: the FAQ gives building to Claude alone",
      "Claude builds tables and pages, and Claude or ChatGPT works with your data." in answers["Do I have to use AI, and what does it cost?"], True)
check("no sentence of the page stands on it twice", sorted({s for s in said if len(s) > 40 and said.count(s) > 1}), [])

# T2387: Server stats is a window of our own developers only -- not a page of the public documentation.
manual = os.path.join(ROOT, "docs/manual/en")
found = [os.path.relpath(os.path.join(d, f), ROOT) for d, _, names in os.walk(manual) for f in names
         if f == "server-stats.md" or (f.endswith(".md") and "server-stats" in open(os.path.join(d, f), encoding="utf-8").read())]
check("no Server stats page or link in the public manual", found, [])

# Hosting is something to ask about on this page, not an offer.
check("the page sells no hosting", [s for s in ("for a fee", "hosted by us", "We host edablo", "or hosted<") if s in page], [])
check("the offer of a commercial licence stays in the manual",
      "commercial licence" in open(os.path.join(ROOT, "docs/manual/en/support.md"), encoding="utf-8").read(), True)

# The form for bugs and ideas (T2638): in two places or nowhere. A key of a public link has 43
# characters, so a shortened address or a stand-in for it is caught here.
# Any host: the public copy of this repository names an example host instead of ours (T2643).
check("report form: the page links it exactly when the switch holds an address",
      page.count(f'href="{build.REPORT_FORM}"') if build.REPORT_FORM else page.count("/f/"), 2 if build.REPORT_FORM else 0)
check("report form: the address is whole", bool(re.fullmatch(r"|https://[a-z0-9-]+(?:\.[a-z0-9-]+)+/f/[A-Za-z0-9_-]{43}", build.REPORT_FORM)), True)


def without_form(text):
    """The page as it is without the form, its structured data too: what the checks below start from."""
    text = build.report_links(text, "")
    return re.sub(r"<!-- data:start.*?<!-- data:end -->", lambda _: build.data_block(text), text, count=1, flags=re.S)


page = without_form(page)

# The FAQ (T2526): the maintainer accepted this text on 2026-12-23, word for word.
# 2026-12-25: the sentence about hosting partners added with his consent.
# T2661: two answers name the two ways to AI (your own Claude, the AI inside the panel).
FAQ = [
    ('Is edablo really free?',
     'Yes. The self-hosted version is free, with no limit on users or records. You pay only for your server and, if you use AI, for the AI.'),
    ('May I use it in my business, or host it for my customers?',
     'Yes, both, also for money. If you change edablo and others use your version, offer them its source code under the same licence, and give it your own name. The line "Built on edablo by EDAB Automation" stays. The licence text decides, not this summary.'
     ' Want to become an official hosting partner? Write to contact@edablo.com.'),
    ('Do I need to know how to program?',
     'Not to build tables and pages: you do that in the browser. To install it you need a Linux server and one command. '
     'You can also do it without a terminal, in the control panel of a server provider, for example Hostinger.'),
    ('What server do I need?',
     'Linux on x86-64 with 2 CPU cores, 4 GB of RAM and 30 GB of disk to start. 8 GB of RAM is comfortable.'),
    ('Do I need Baserow?',
     'You do not install it yourself. It comes in the package as the database engine, and your team works in edablo.'),
    ('Where is my data?',
     'In the database on your own server. Some features ask outside services: AI sends the request and the data it needs to Anthropic, or to OpenAI if you connect ChatGPT; maps and address search use public map servers. '
     'The self-hosting guide lists them all and says which ones you can replace with your own or switch off.'),
    ('Do I have to use AI, and what does it cost?',
     'No, everything can also be set up by hand. If you want AI, there are two ways. Your own AI, through the connector: Claude builds tables and pages, and Claude or ChatGPT works with your data. That runs on your account with them, and edablo needs no key for it. '
     'The AI inside the panel, such as the assistant and reading documents, needs your own Anthropic key: you pay Anthropic directly, and you can set a monthly limit.'),
    ('Can I bring my data from Excel or Airtable?',
     'Yes, from Excel and CSV files, with a preview before anything is written. From Airtable, export each table to CSV first. Links between tables can be imported too; attached files cannot, you add them by hand.'),
    ('How do updates and backups work?',
     'Nothing updates by itself. The owner sees a notice about a new version, reads the changelog and runs one command, which makes a backup first. Scripts for backup, nightly backup and restore are included.'),
    ('Where do I get help or report a security problem?',
     'Questions and bugs: GitHub. Security problems: privately to security@edablo.com. Hosting or help with a rollout: contact@edablo.com.'),
]
faq_block = page[page.index('<section id="faq"'):page.index('<section id="hosting"')]
plain = [(q, re.sub(r"<[^>]+>", "", a)) for q, a in re.findall(r"<h3>(.*?)</h3>\s*<p>(.*?)</p>", faq_block, re.S)]
check("FAQ: the accepted questions and answers, word for word", plain, FAQ)
check("FAQ: once, right above 'Rather not run a server?'",
      (page.count('id="faq"'), page[page.index('<section id="faq"') + 1:].split("<section ")[1].startswith('id="hosting"')), (1, True))
check("FAQ: the brand is written lowercase", "Edablo" in page, False)

# The form for bugs and ideas (T2638), switched on: the structured data still says what the page says.
check("report form: no link while there is no address", ("send an idea" in page, "/f/" in page), (False, False))
with_form = build.report_links(page, "https://x.example.com/f/abc_DEF-1")
check("report form, on: in the FAQ and in the footer", with_form.count('href="https://x.example.com/f/abc_DEF-1"'), 2)
check("report form, on: the answer says that no account is needed", dict(build.faq_pairs(with_form))[FAQ[-1][0]],
      FAQ[-1][1].replace("GitHub.", "GitHub, or report a bug or send an idea without an account."))
check("report form, on: structured data = visible text", FAQ[-1][1].replace("GitHub.", "GitHub, or report a bug or send an idea without an account.")
      in build.data_block(with_form), True)
check("report form: switched off again leaves the page as it was", build.report_links(with_form, "") == page, True)

# What's new (T2526): a page of the documentation site, linked from the top and the foot of this one.
check("What's new: linked from the header and the footer", page.count('href="https://docs.edablo.com/whats-new.html">What\'s new</a>'), 2)
with open(os.path.join(ROOT, "docs_site/whats-new.md"), encoding="utf-8") as handle:
    news = handle.read()
entries = news.split("\n## ")[1:]
oldest = entries[-1]
check("What's new: the oldest entry is edablo 1.0 with its date and the overview film",
      (oldest.startswith("edablo 1.0\n"), "Version 1.0.0 · 2026-12-27" in oldest, "\n[film:overview]\n" in oldest), (True, True, True))
dates = [re.search(r"^\*\*Version \d+\.\d+\.\d+ · (\d{4}-\d\d-\d\d)\*\*$", entry, re.M) for entry in entries]
check("What's new: every entry has its version and date", [entry.split("\n")[0] for entry, found in zip(entries, dates) if not found], [])
check("What's new: the newest entry comes first", [d.group(1) for d in dates if d], sorted((d.group(1) for d in dates if d), reverse=True))
with open(os.path.join(ROOT, "docs_site/build.py"), encoding="utf-8") as handle:
    check("What's new: in the navigation of the documentation", '{"What\'s new": "whats-new.md"}' in handle.read(), True)
mark = "<p>[film:overview]</p>"
film = {"title": "T", "length": "1:00", "youtube": "abcDEF_-123", "chapter": "overview.md"}
check("What's new: the marker becomes the film, or nothing in a build that hides it",
      ('data-film="abcDEF_-123"' in build.films.place_marked(mark, {"overview": film}),
       build.films.place_marked(mark, {"overview": dict(film, youtube="")})), (True, ""))

# T2553: the copy button takes the command alone, and pictures come in the width a screen needs.
with open(os.path.join(ROOT, "selfhosted/README.md"), encoding="utf-8") as handle:
    command = re.search(r"^    (curl -fsSL https://edablo\.com/install\.sh \| sh)$", handle.read(), re.M).group(1)
check("install: the text the button copies is the command of the self-hosting guide", re.findall(r"<span data-copy>(.*?)</span>", page), [command])
check("install: the button's script is loaded and exists", 'src="copy.js"' in page and os.path.isfile(os.path.join(ROOT, "site/copy.js")), True)
shots = build.page_shots(page)
check("pictures: the first screen and nine tiles, each from docs/screenshots, none twice", (len(shots), len(set(shots)), shots[0]), (10, 10, build.HERO))
check("pictures: only the first screen loads at once", len(re.findall(r'<img data-shot=[^>]*fetchpriority="high"', page)), 1)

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
check("a phone keeps the Docs link in the header", '<a class="top-docs" data-doc=' in page and ".top-nav a:not(.btn) { display: inline-flex;" in css, True)
with open(os.path.join(ROOT, "site/copy.js"), encoding="utf-8") as handle:
    check("a phone reaches the other links of the header, What's new too, with the menu button",
          'aria-controls="top-links" hidden>' in page and ">What's new</a>" in page[page.index('id="top-links"'):page.index('class="top-docs"')]
          and "querySelector('.top-menu')" in handle.read(), True)
with open(os.path.join(ROOT, "docs_site/overrides/main.html"), encoding="utf-8") as handle:
    docs_head = handle.read()
check("docs site: the same tags, a title per page (docs_site/build.py checks every built page)",
      [k for k in ("og:title", "og:description", "og:url", "og:image", "og:image:width", "og:image:height",
                   "og:image:alt", "twitter:card", "twitter:image") if f'"{k}"' not in docs_head] +
      ([] if "page.title" in docs_head else ["page.title"]), [])

# Search engines (T2529 G2): robots.txt, sitemap.xml and structured data.
import json  # noqa: E402
with open(os.path.join(ROOT, "site/robots.txt"), encoding="utf-8") as handle:
    robots = handle.read()
check("robots.txt: everything may be read, the sitemap is at edablo.com",
      ("Disallow" in robots, "Allow: /\n" in robots, f"Sitemap: {'https://edablo.com/'}sitemap.xml\n" in robots), (False, True, True))
tree = ElementTree.parse(os.path.join(ROOT, "site/sitemap.xml")).getroot()
check("sitemap.xml: the one public page, as its canonical address",
      [e.text for e in tree.iter("{http://www.sitemaps.org/schemas/sitemap/0.9}loc")], ["https://edablo.com/"])
blocks = re.findall(r'<script type="application/ld\+json">(.*?)</script>', page, re.S)
check("structured data: one block that is JSON", len(blocks), 1)
graph = {node["@type"]: node for node in json.loads(blocks[0])["@graph"]}
check("structured data: the application and the FAQ", sorted(graph), ["FAQPage", "SoftwareApplication"])
app = graph["SoftwareApplication"]
check("structured data: no rating or review is made up", [k for k in ("aggregateRating", "review") if k in app], [])
check("structured data: free, as the page says", (app["offers"]["price"], app["offers"]["priceCurrency"]), ("0", "USD"))
check("structured data: the FAQ repeats the visible text exactly",
      [(q["name"], q["acceptedAnswer"]["text"]) for q in graph["FAQPage"]["mainEntity"]], FAQ)

sys.exit(1 if failed else 0)
