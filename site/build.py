#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2383 -- writes the generated parts of site/index.html. Run it after changing either below.

1. Documentation links. Every <a data-doc="<repo path>"> gets its href from doc_url(): the
   page of that file on the documentation site DOCS (docs_site/build.py names the pages).
   the maintainer 2026-12-15 13:42 (T2390): every link points at its FINAL target already, there is
   no preview/public switch any more; a link that is dead in the beta preview is accepted.
2. The "widgets" section: every page-widget type the frontend ships, read from the registry
   by backend/scripts/screenshots/catalog.cjs (not a hand-written list), and every view a data
   widget offers, read from frontend/src/widgets/viewTypes.js (T2685). Each has a
   thumbnail of its picture in docs/screenshots and a link to the manual chapter that covers it.
3. The "compare" section, from site/comparison.json: every cell names its source; the page
   lists them under the table with the date they were read. Read them again before you change a number, then change "checked".

4. The video, when FILM names a film of docs_site/films.json that has a YouTube id: the same
   picture-then-player as in the documentation takes the place of our own mp4. FILM is empty
   today: prepared, not switched. The switch also needs the server that sends edablo.com to
   allow the player: frame-src https://www.youtube-nocookie.com.

5. The "fields" section, from FIELD_TILES: a cut-out of a picture in docs/screenshots, one
   sentence and the manual chapter. What Baserow has of it, with sources: the chapter
   docs/manual/en/database/beyond-baserow.md.

6. The pictures of the first screen and of "What you build with it", from SHOTS: every
   <img data-shot="<file in docs/screenshots>"> gets its WebP copies in two widths, so a phone
   does not load the picture of a computer.

7. The share tags (Open Graph, Twitter, canonical) from the page's own <title> and description,
   for the picture img/share.png. --share draws that picture again (site/share.cjs).

8. "Run it on your own server" without a terminal (T2594), from EASY_PROVIDERS: two steps per
   server provider, (1) get a server there, (2) start edablo on it from the address of our one
   compose file. EASY = False leaves the block empty. A provider is listed only after its whole
   path was tried on a new server.

9. The section "What can you run on it?", from USE_TILES. A tile that names a demo leads to it at
   edablo.com/demo/<id>, but only while backend/demo_site.py lists that demo as ready; every
   other tile is plain text (T2620).

10. The link to the form "Report a bug or send an idea" (T2638) in the FAQ and in the footer, from
   REPORT_FORM: empty = no link anywhere. privacy.html is written from privacy.src.html
   and linked in the footer while REPORT_FORM or NEWSLETTER is on, each with its own part of the text;
   both off = the page does not exist. It is never written into this folder: who runs the site (name and
   postal address) stands in a file on our server only, and edablo-web-refresh there calls --privacy.

11. The sign-up for the newsletter (T2641), last on the page, while NEWSLETTER is on; its script
   newsletter.js is newsletter.src.js behind the panel's own utils/formProof.js. Off = neither the block
   nor the file exists. The words are CONSENT_TEXTS of backend/newsletter.py: what people agree to.

    python3 site/build.py --privacy <file with the operator's line> <target>   the finished privacy page
    python3 site/build.py --share       draw img/share.png again (needs Playwright, Pillow)
    python3 site/build.py           rewrite index.html and the thumbnails (needs Pillow)
    python3 site/build.py --compare-md   print the comparison as Markdown (README, posts)
    python3 site/build.py --check   exit 1 when index.html is not what the code says"""
import ast
import html
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.parse

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SITE = os.path.join(ROOT, "site")
sys.path.insert(0, os.path.join(ROOT, "docs_site"))
import films  # noqa: E402  docs_site/films.py
PAGE = os.path.join(SITE, "index.html")
THUMBS = "img/widgets"
MANUAL = "docs/manual/en"
DOCS = "https://docs.edablo.com/"
URL = "https://edablo.com/"            # the address the page is published at
SHARE = "img/share.png"                # what a chat or a social network shows next to a link
SHARE_SIZE = (1200, 630)
SHARE_ALT = "edablo: build your company's panel with your own AI. Next to it a board of rental bookings with pictures of the machines."
THUMB_WIDTH = 560
FIELD_THUMBS = "img/fields"
FIELD_WIDTH = 720                      # the cut-outs are read, so they are larger than the widget thumbnails
FILM = ""     # "overview" switches the video section to that film
AI_FILM = "ai-build-page"              # the film on top of "Build it by talking"; its picture img/<name>.webp is 1280 x 720
# T2638: the public address of the form "Report a bug or send an idea" (https://.../f/...).
# Empty = the link stands nowhere on the page. Set it only when the form is open.
REPORT_FORM = "https://edablo.example.com/f/xyp3K1EemYmz3ZZYrAoZFvmTU0SA2SS8-Tk2GegdrCE"
NEWSLETTER = True                      # T2641: the sign-up for the newsletter; True only while /newsletter/challenge answers
OPERATOR_MARK = "{{OPERATOR}}"         # in privacy.src.html; a page that still holds it is never written
PRIVACY = "privacy.html"               # exists only while REPORT_FORM or NEWSLETTER is on
EASY = True   # False empties the block without a terminal in "Run it on your own server"
# Our own addresses, the files of the released version (edablo-web-refresh, EASY_FILES). Not GitHub's:
# a control panel can take a github address for a repository and start another file of it.
EASY_COMPOSE = "https://edablo.com/easy/docker-compose.yml"
EASY_TRAEFIK = "https://edablo.com/easy/traefik/docker-compose.yml"      # where Traefik holds the ports 80 and 443
EASY_CHAPTER = "docs/manual/en/own-server.md"       # the chapter the block links to
# One entry per provider. "page" is where the button leads. "code" is optional: with one the button leads to
# "code_page" ({code} is replaced) and "notice" stands next to it; a code without both stops the build.
EASY_PROVIDERS = [{
    "name": "Hostinger",
    "page": "https://www.hostinger.com/docker-hosting",
    "code": "", "code_page": "", "notice": "",
    "server": "Choose <b>KVM 1</b> (4 GB of RAM) or a larger one. Choose the period yourself before you pay. "
              "If the page asks for a system, take <b>Docker and Traefik</b>.",
    "clicks": "Open your server, then <b>Docker Manager</b>, then <b>Compose</b>.",
    "file": EASY_TRAEFIK,
}]
SHOT_FOLDER = "img/shots"
HERO = "ai-page-rentals.png"
HERO_WIDTHS = (800, 1440)              # the whole screen
FROM_RIGHT = {"admin-assistant-ask.png": 560}   # the right end of a picture, this wide, instead of its top left
TILE_WIDTHS = (560, 1120)              # the top left 16:10 of the picture, as the tile shows it
HERO_SIZES = "(min-width: 1120px) 560px, (min-width: 960px) 50vw, calc(100vw - 40px)"
TILE_SIZES = "(min-width: 1120px) 492px, (min-width: 640px) calc(50vw - 60px), calc(100vw - 70px)"
STRIP = 0.2   # a picture lower than 1:5 is a strip that reads as empty at thumbnail size: icon instead


def staged_name(repo_path):
    """Where a repository file lands in the documentation site. The same rule as staged_name()
    in docs_site/build.py, which cannot be imported here (it loads weasyprint and markdown);
    only the kinds of path this page links to."""
    if repo_path == "selfhosted/README.md":
        return "install.md"
    if repo_path == "docs_site/whats-new.md":
        return "whats-new.md"
    if repo_path == f"{MANUAL}/README.md":
        return "index.md"
    if repo_path.startswith(MANUAL + "/"):
        return repo_path[len(MANUAL) + 1:]
    return None


def doc_url(repo_path, anchor=""):
    """The page of a repository file on the documentation site; its start page is the site itself."""
    name = staged_name(repo_path)
    if name is None:
        raise SystemExit(f"site/build.py: {repo_path} is not part of the documentation site")
    return DOCS + ("" if name == "index.md" else name[:-3] + ".html") + anchor


def widget_keys():
    code = ("const c=require(process.argv[1]);"
            "process.stdout.write(JSON.stringify(c.expectedKeys(process.argv[2])))")
    out = subprocess.run(["node", "-e", code, os.path.join(ROOT, "backend/scripts/screenshots/catalog.cjs"), ROOT],
                         check=True, capture_output=True, text=True).stdout
    return [k[len("widget:"):] for k in json.loads(out) if k.startswith("widget:")]


def registry_entry(src, wtype):
    """label and icon of one widget, read from frontend/src/widgets/registry.js."""
    m = re.search(rf"^(?:  {wtype}: \{{|WIDGET_REGISTRY\.{wtype} = (?:\{{|\{{ \.\.\.WIDGET_REGISTRY\.(\w+)))(.*?)^\}}?;?$",
                  src, re.S | re.M)
    body = m.group(2) if m else ""
    if m and m.group(1):                       # a copy of another entry
        return registry_entry(src, m.group(1))
    label = re.search(r"label: '([^']+)'", body)
    icon = re.search(r"icon: '(<svg.*?</svg>)'", body)
    return (label.group(1) if label else wtype.replace("_", " ").capitalize(),
            icon.group(1).replace("fillRule", "fill-rule").replace("clipRule", "clip-rule") if icon else "")   # React's names mean nothing in plain HTML


# The data widget is only the frame its views stand in. A visitor looks for a calendar or a kanban,
# so the page shows the views and leaves the frame out (the maintainer 2026-12-28, T2685).
FRAME = "data"
# Widgets whose own picture is one line of text get a picture made for their tile
# (backend/scripts/screenshots/recipes/site.cjs, T2689) instead of an icon.
TILE_PICTURES = {"widget:text": "tile-text.png", "widget:section_header": "tile-section-header.png"}


def view_types():
    """(type, name) of every view a page offers, in the order of the picker; a beta view is not shown."""
    with open(os.path.join(ROOT, "frontend/src/widgets/viewTypes.js"), encoding="utf-8") as handle:
        block = re.search(r"PLANNED_VIEW_TYPES = \[(.*?)\n\];", handle.read(), re.S)
    found = re.findall(r"^  \{ type: '([a-z_]+)',\s*label: '([^']+)'(.*)$", block.group(1) if block else "", re.M)
    if len(found) < 10:
        raise SystemExit(f"site/build.py: only {len(found)} views read from viewTypes.js -- it changed shape")
    return [(vtype, label) for vtype, label, rest in found if "beta: true" not in rest]


def manual_chapters():
    """"widget:<type>" or "view:<type>" -> repository path of the manual chapter whose first line covers it."""
    found = {}
    base = os.path.join(ROOT, MANUAL)
    for folder, _, files in os.walk(base):
        for name in files:
            if not name.endswith(".md"):
                continue
            path = os.path.join(folder, name)
            with open(path, encoding="utf-8") as handle:
                first = handle.readline()
            m = re.match(r"<!-- covers:(.*)-->", first)
            for key in (m.group(1).split(",") if m else []):
                key = key.strip()
                if key.startswith(("widget:", "view:")):
                    found[key] = os.path.relpath(path, ROOT)
    return found


def widgets():
    """The tiles: Table, then the views that are not a widget of the same name, then the other widgets."""
    with open(os.path.join(ROOT, "frontend/src/widgets/registry.js"), encoding="utf-8") as handle:
        reg = handle.read()
    with open(os.path.join(ROOT, "docs/screenshots/manifest.json"), encoding="utf-8") as handle:
        shots = json.load(handle)["keys"]
    chapters = manual_chapters()

    def tile(key, name, icon=""):
        pictures = [TILE_PICTURES[key]] if key in TILE_PICTURES else [p for p in shots.get(key) or [] if not is_strip(p)]
        return {"type": key, "name": name, "icon": icon,
                "picture": pictures[0] if pictures else None, "chapter": chapters.get(key)}
    out = [tile("widget:" + wtype, *registry_entry(reg, wtype)) for wtype in widget_keys() if wtype != FRAME]
    out.sort(key=lambda w: (w["type"] != "widget:table", w["name"].lower()))
    names = {w["name"].lower() for w in out}
    out[1:1] = [tile("view:" + vtype, label) for vtype, label in view_types() if label.lower() not in names]
    return out


def is_strip(picture):
    from struct import unpack
    with open(os.path.join(ROOT, "docs/screenshots", picture), "rb") as handle:
        width, height = unpack(">II", handle.read(24)[16:24])    # PNG header, no Pillow needed
    return height < width * STRIP


def thumb_name(picture):
    return f"{THUMBS}/{os.path.splitext(picture)[0]}.webp"


def section(items):
    rows = []
    for w in items:
        if w["picture"]:
            art = (f'<img src="{thumb_name(w["picture"])}" loading="lazy" alt="" '
                   f'width="{THUMB_WIDTH}" height="350">')
        else:
            art = f'<span class="widget-icon" aria-hidden="true">{w["icon"]}</span>'
        name = html.escape(w["name"])
        if w["chapter"]:
            rows.append(f'        <li><a class="widget" data-doc="{w["chapter"]}" href="{doc_url(w["chapter"])}">'
                        f'{art}<span>{name}</span></a></li>')
        else:
            rows.append(f'        <li><span class="widget">{art}<span>{name}</span></span></li>')
    return ("<!-- widgets:start (generated by site/build.py from the widget registry and the view types; do not edit) -->\n"
            f'    <h2 id="widgets-title">Every view and widget, ready to configure <span class="count">{len(items)}</span></h2>\n'
            '    <p class="section-lead">Each one is set up in the browser; those that show data work on any of your tables. Click one to read its chapter of the manual.</p>\n'
            '    <ul class="widgets">\n' + "\n".join(rows) + "\n    </ul>\n"
            "    <!-- widgets:end -->")


# title, sentence, chapter, picture, (left, top, width) of its 16:10 cut-out, alt text
FIELD_TILES = [
    ("Add up only what counts", "A rollup, count or lookup with conditions: only unpaid invoices, only this year. You click them together.",
     "database/field-types.md#filter-linked-records", "field-rollup-options.png", (0, 275, 460), "A rollup with the condition Status is Reserved"),
    ("Joined text, in your order", "The numbers of all linked bookings in one cell, the earliest first, with the separator you choose.",
     "database/field-types.md#join-text-in-order", "field-rollup-join.png", (0, 176, 460), "Join text with a comma, sorted by the start date"),
    ("Numbers as progress bars", "A percentage becomes a bar, a value or both. You choose the maximum and the colours.",
     "database/field-display.md#progress-bar", "field-display-numbers.png", (655, 0, 300), "A table with progress bars in green and yellow"),
    ("Addresses on a map", "Search an address or drag the pin. Map and route widgets use the same field.",
     "daily/location.md", "field-display-location.png", (120, 215, 600), "An address with its pin on a street map"),
    ("Dates that make sense", "Only today and later, or only the past. In the calendar, the other days are grey.",
     "database/field-rules.md#date-allowance", "field-date-allowance.png", (0, 60, 368), "A calendar in which past days are grey"),
    ("AI fills in the field", "It reads a file or other fields of the record. It never replaces what a person typed without asking.",
     "database/field-rules.md#ai-fill", "field-ai-fill.png", (0, 60, 460), "AI fill with a file as its source and an instruction"),
]
# (title, text, id of the demo or "")
USE_TILES = [
    ("Equipment rental", "What is out, with whom and until when. A calendar for each machine, returns of the day, invoices.", "rental"),
    ("Production", "Orders, parts lists and operations. Everyone sees what can start now and what is waiting.", "production"),
    ("Service and repairs", "Tickets, devices and visits. The customer signs on the phone, the report is a PDF.", "service"),
    ("Property management", "Flats and offices, tenants, leases, rent and repairs. See which lease ends next and which rent is late.", "property"),
    ("Clinics and practices", "Appointments by practitioner, reminders and a price list. It plans the day; it does not replace medical records.", "clinic"),
    ("Catering and bakeries", "Orders by delivery day, what to cook or bake tomorrow, and the driver's route.", "kitchen"),
    ("Retreats and courses", "Registrations, rooms, the programme and the team. Who has paid, who arrives when and who needs a pick-up.", "retreat"),
    ("Construction and installation", "Sites, crews, materials and photos from the site, all on one project card.", "construction"),
    ("Warehouse and trade", "Stock, deliveries and issues with barcodes, and what has to be ordered.", "warehouse"),
    ("Agencies and projects", "Clients, projects, tasks and hours. Each person starts the day with their own list.", "agency"),
]
DEMO = URL + "demo/"                    # the public demo page (T2620)
FIELD_CHAPTER = f"{MANUAL}/database/beyond-baserow.md"
FIELD_LEAD = ("The database underneath is Baserow, and we are thankful for it. "
              "On top of its fields, edablo adds settings for daily work.")


def ready_demos():
    """The demos the demo page shows: DEMOS of backend/demo_site.py, read without importing the panel."""
    with open(os.path.join(ROOT, "backend/demo_site.py"), encoding="utf-8") as handle:
        tree = ast.parse(handle.read())
    for node in tree.body:
        if isinstance(node, ast.Assign) and [getattr(t, "id", "") for t in node.targets] == ["DEMOS"]:
            return [d["id"] for d in ast.literal_eval(node.value) if d["ready"]]
    raise SystemExit("site/build.py: backend/demo_site.py has no DEMOS")


def uses_section(ready=None):
    ready = ready_demos() if ready is None else ready
    out = ["<!-- uses:start (generated by site/build.py from USE_TILES; do not edit) -->",
           '    <h2 id="uses-title">What can you run on it?</h2>',
           '    <p class="section-lead">Any work with customers, orders, dates and people. A few examples:</p>',
           '    <div class="tiles tiles-3 uses">']
    for title, text, demo in sorted(USE_TILES, key=lambda tile: tile[2] not in ready):   # the demos first
        words = f"<h3>{html.escape(title, quote=False)}</h3><p>{html.escape(text, quote=False)}</p>"
        out.append(f'      <a class="tile" href="{DEMO}{demo}">{words}<span class="link">Try the demo</span></a>' if demo in ready
                   else f'      <article class="tile">{words}</article>')
    out += ["    </div>", '    <p class="more">Your business is not here? Bring your own tables, or start from a ready template and change it.</p>',
            f'    <p class="more"><a href="{DEMO}">Try every example yourself</a>, without an account. '
            f'Or first <a href="{DOCS}films.html">watch a short film</a>.</p>',
            "    <!-- uses:end -->"]
    return "\n".join(out)


def field_thumb(picture):
    return f"{FIELD_THUMBS}/{os.path.splitext(picture)[0]}.webp"


def fields_section():
    esc = html.escape
    out = ["<!-- fields:start (generated by site/build.py from FIELD_TILES; do not edit) -->",
           '    <h2 id="fields-title">Fields that do more</h2>',
           f'    <p class="section-lead">{esc(FIELD_LEAD)}</p>',
           '    <div class="tiles tiles-3">']
    for title, text, chapter, picture, _, alt in FIELD_TILES:
        doc = f"{MANUAL}/{chapter}"
        path, _, anchor = doc.partition("#")
        out.append(f'      <a class="tile" data-doc="{doc}" href="{doc_url(path, "#" + anchor if anchor else "")}">'
                   f'<img src="{field_thumb(picture)}" width="{FIELD_WIDTH}" height="{FIELD_WIDTH * 5 // 8}" loading="lazy" alt="{esc(alt)}">'
                   f'<h3>{esc(title)}</h3><p>{esc(text)}</p></a>')
    out += ["    </div>",
            f'    <p class="more"><a class="link" data-doc="{FIELD_CHAPTER}" href="{doc_url(FIELD_CHAPTER)}">'
            "What edablo adds to Baserow, field by field</a></p>", "    <!-- fields:end -->"]
    return "\n".join(out)


def write_field_thumbs():
    from PIL import Image
    folder = os.path.join(SITE, FIELD_THUMBS)
    os.makedirs(folder, exist_ok=True)
    size = (FIELD_WIDTH, FIELD_WIDTH * 5 // 8)
    for _, _, _, picture, cut, _ in FIELD_TILES:
        with Image.open(os.path.join(ROOT, "docs/screenshots", picture)) as im:
            im = im.convert("RGB")
            if cut:
                left, top, width = cut
                out = im.crop((left, top, left + width, top + width * 5 // 8)).resize(size, Image.LANCZOS)
            else:                                               # whole, on white
                scale = min(size[0] / im.width, size[1] / im.height)
                small = im.resize((int(im.width * scale), int(im.height * scale)), Image.LANCZOS)
                out = Image.new("RGB", size, "white")
                out.paste(small, ((size[0] - small.width) // 2, (size[1] - small.height) // 2))
            out.save(os.path.join(SITE, field_thumb(picture)), "WEBP", quality=84, method=6)
    wanted = {os.path.basename(field_thumb(t[3])) for t in FIELD_TILES}
    for name in set(os.listdir(folder)) - wanted:
        os.remove(os.path.join(folder, name))


def shot_plan(picture):
    """Width and height of the cut-out of one picture, and the widths written; never enlarged."""
    from struct import unpack
    with open(os.path.join(ROOT, "docs/screenshots", picture), "rb") as handle:
        width, height = unpack(">II", handle.read(24)[16:24])
    if picture == HERO:
        return width, height, list(HERO_WIDTHS)
    crop = FROM_RIGHT.get(picture) or min(width, height * 8 // 5)
    return crop, crop * 5 // 8, [w for w in TILE_WIDTHS if w < crop] + ([crop] if crop < TILE_WIDTHS[-1] else [])


def shot_name(picture, width):
    return f"{SHOT_FOLDER}/{os.path.splitext(picture)[0]}-{width}.webp"


def page_shots(page):
    return re.findall(r'<img data-shot="([^"]+)"', page)


def place_shots(page):
    def one(m):
        picture = m.group(1)
        width, height, widths = shot_plan(picture)
        hero = picture == HERO
        srcset = ", ".join(f"{shot_name(picture, w)} {w}w" for w in widths)
        return (f'<img data-shot="{picture}" src="{shot_name(picture, widths[-1])}" srcset="{srcset}" '
                f'sizes="{HERO_SIZES if hero else TILE_SIZES}" width="{width}" height="{height}" '
                f'{"fetchpriority" if hero else "loading"}="{"high" if hero else "lazy"}" alt="{m.group(2)}">')
    return re.sub(r'<img data-shot="([^"]+)"[^>]*? alt="([^"]*)">', one, page)


def write_shots(page):
    from PIL import Image
    folder = os.path.join(SITE, SHOT_FOLDER)
    os.makedirs(folder, exist_ok=True)
    wanted = set()
    for picture in page_shots(page):
        width, height, widths = shot_plan(picture)
        with Image.open(os.path.join(ROOT, "docs/screenshots", picture)) as im:
            left = im.width - width if picture in FROM_RIGHT else 0
            cut = im.convert("RGB").crop((left, 0, left + width, height))
            for w in widths:
                target = os.path.join(SITE, shot_name(picture, w))
                wanted.add(os.path.basename(target))
                cut.resize((w, round(height * w / width)), Image.LANCZOS).save(target, "WEBP", quality=84, method=6)
    for name in set(os.listdir(folder)) - wanted:
        os.remove(os.path.join(folder, name))


def comparison():
    with open(os.path.join(SITE, "comparison.json"), encoding="utf-8") as handle:
        return json.load(handle)


COMPARE_TITLE = "How edablo compares"
COMPARE_LEAD = ("The lowest paid plan of each, as its maker lists it. US dollars, without tax. "
                "Prices change, so look at the sources before you decide.")
MAIL = "contact@edablo.com"
MAIL_LINK = f'<a href="mailto:{MAIL}">{MAIL}</a>'
FITS_TITLE = "When another tool may fit better"
COMPARE_NOTE = ("Airtable, Retool, AppSheet and Power Apps are trademarks of their owners. "
                "edablo is not connected with them. Something out of date? Write to contact@edablo.com.")


def read_on(data):
    """When the sources were read; a row with a "checked" of its own was read on that day."""
    return f'all read on {data["checked"]}' + "".join(
        f'; the row "{row["name"]}" on {row["checked"]}' for row in data["rows"] if "checked" in row)


def compare_section(data):
    esc = html.escape
    names = data["products"]
    out = ["<!-- compare:start (generated by site/build.py from site/comparison.json; do not edit) -->",
           f'    <h2 id="compare-title">{esc(COMPARE_TITLE)}</h2>',
           f'    <p class="section-lead">{esc(COMPARE_LEAD)}</p>',
           '    <table class="compare" role="table">',
           '      <thead role="rowgroup"><tr role="row"><td role="cell"></td>'
           + "".join(f'<th role="columnheader" scope="col">{esc(n)}</th>' for n in names) + "</tr></thead>",
           '      <tbody role="rowgroup">']
    for row in data["rows"]:
        out.append(f'      <tr role="row"><th role="rowheader" scope="row">{esc(row["name"])}</th>')
        for name, cell in zip(names, row["cells"], strict=True):
            out.append(f'        <td role="cell"><b class="who" aria-hidden="true">{esc(name)}</b>'
                       f'<strong>{esc(cell["big"])}</strong> <span>{esc(cell["text"])}</span></td>')
        out.append("      </tr>")
    out += ["      </tbody>", "    </table>", f'    <h3>{esc(FITS_TITLE)}</h3>', '    <ul class="facts">']
    out += [f"      <li><b>{esc(n)}</b>: {esc(why)}</li>" for n, why in data["fits"]]
    out += ["    </ul>", f'    <p class="note">Sources, {esc(read_on(data))}:']
    for name, links in compare_sources(data):
        out.append(f'      <span class="src"><b>{esc(name)}</b>: ' + ", ".join(
            f'<a {doc}href="{esc(url)}">{esc(label)}</a>' for doc, url, label in links) + ".</span>")
    out += ["    </p>", f'    <p class="note">{esc(COMPARE_NOTE).replace(MAIL, MAIL_LINK)}</p>', "    <!-- compare:end -->"]
    return "\n".join(out)


def compare_sources(data):
    """[(product, [(data-doc attribute or "", url, label)])]: every page the cells of a product come from, once."""
    out = []
    for i, name in enumerate(data["products"]):
        links = []
        for row in data["rows"]:
            cell = row["cells"][i]
            doc = f'data-doc="{cell["doc"]}" ' if "doc" in cell else ""
            link = (doc, cell.get("url") or doc_url(cell["doc"]), cell["label"])
            if link not in links:
                links.append(link)
        out.append((name, links))
    return out


def compare_markdown(data):
    names = data["products"]
    out = [f"## {COMPARE_TITLE}", "", COMPARE_LEAD, "",
           "| | " + " | ".join(names) + " |", "|---" * (len(names) + 1) + "|"]
    for row in data["rows"]:
        cells = [f'**{c["big"]}** {c["text"]}' for c in row["cells"]]
        out.append(f'| **{row["name"]}** | ' + " | ".join(cells) + " |")
    out += ["", f"**{FITS_TITLE}**", ""] + [f"- **{n}**: {why}" for n, why in data["fits"]]
    out += ["", f'Sources, {read_on(data)}: ' + "; ".join(
        f"{name}: " + ", ".join(f"[{label}]({url})" for _, url, label in links)
        for name, links in compare_sources(data)) + ".", "", COMPARE_NOTE]
    return "\n".join(out)


def share_block(page):
    """The tags a shared link is previewed from; title and description are the page's own."""
    title = re.search(r"<title>(.*?)</title>", page, re.S).group(1)
    text = re.search(r'<meta name="description" content="([^"]*)">', page).group(1)
    image = URL + SHARE
    properties = [("og:type", "website"), ("og:site_name", "edablo"), ("og:title", title),
                  ("og:description", text), ("og:url", URL), ("og:image", image),
                  ("og:image:width", SHARE_SIZE[0]), ("og:image:height", SHARE_SIZE[1]), ("og:image:alt", SHARE_ALT)]
    names = [("twitter:card", "summary_large_image"), ("twitter:title", title),
             ("twitter:description", text), ("twitter:image", image), ("twitter:image:alt", SHARE_ALT)]
    # title and description are copied from the page's HTML, so they are escaped already
    out = ["<!-- share:start (generated by site/build.py; do not edit) -->", f'<link rel="canonical" href="{URL}">']
    out += [f'<meta property="{k}" content="{v}">' for k, v in properties]
    out += [f'<meta name="{k}" content="{v}">' for k, v in names]
    return "\n".join(out + ["<!-- share:end -->"])


def plain(fragment):
    """The text a visitor reads in a piece of the page's HTML."""
    return " ".join(html.unescape(re.sub(r"<[^>]+>", "", fragment)).split())


def faq_pairs(page):
    """The questions and answers as they stand in the #faq section."""
    found = re.search(r'<section id="faq".*?</section>', page, re.S)
    pairs = re.findall(r"<h3>(.*?)</h3>\s*<p>(.*?)</p>", found.group(0), re.S) if found else []
    if not pairs:
        raise SystemExit("site/build.py: index.html has no FAQ to mark up")
    return [(plain(q), plain(a)) for q, a in pairs]


def data_block(page):
    """Structured data (T2529 G2). Only what the page says: no ratings, no reviews, and the FAQ
    is read from the visible section, so the two cannot differ."""
    app = {"@type": "SoftwareApplication", "name": "edablo", "url": URL,
           "description": plain(re.search(r'<meta name="description" content="([^"]*)">', page).group(1)),
           "image": URL + SHARE, "applicationCategory": "BusinessApplication", "operatingSystem": "Linux",
           "license": "https://www.gnu.org/licenses/agpl-3.0.html",
           "offers": {"@type": "Offer", "price": "0", "priceCurrency": "USD"},
           "publisher": {"@type": "Organization", "name": "EDAB Automation"}}
    faq = {"@type": "FAQPage", "mainEntity": [
        {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in faq_pairs(page)]}
    text = json.dumps({"@context": "https://schema.org", "@graph": [app, faq]}, indent=1, ensure_ascii=False)
    text = text.replace("<", "\\u003c")                         # nothing may close the script element
    return ("<!-- data:start (generated by site/build.py; do not edit) -->\n"
            f'<script type="application/ld+json">\n{text}\n</script>\n<!-- data:end -->')


def crawler_files():
    """robots.txt and sitemap.xml of edablo.com: one public page. /panel/ is NOT disallowed: a
    crawler that may not read a page never sees its noindex."""
    return {"robots.txt": f"User-agent: *\nAllow: /\n\nSitemap: {URL}sitemap.xml\n",
            "sitemap.xml": ('<?xml version="1.0" encoding="UTF-8"?>\n'
                            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                            f"  <url><loc>{URL}</loc></url>\n</urlset>\n")}


def stale_files():
    out = []
    for name, want in crawler_files().items():
        path = os.path.join(SITE, name)
        if not os.path.isfile(path):
            out.append(name)
            continue
        with open(path, encoding="utf-8") as handle:
            if handle.read() != want:
                out.append(name)
    return out


def draw_share():
    """img/share.png from site/share.cjs, brought to 256 colours so that it stays small."""
    from PIL import Image
    target = os.path.join(SITE, SHARE)
    subprocess.run(["node", os.path.join(SITE, "share.cjs"), target, *map(str, SHARE_SIZE)], check=True)
    with Image.open(target) as im:
        small = im.convert("RGB").quantize(colors=256, method=Image.MEDIANCUT)
    small.save(target, "PNG", optimize=True)
    print(f"site/{SHARE}: {os.path.getsize(target)} bytes")


def relink(page):
    """Point every data-doc link at its page on the documentation site."""
    def one(m):
        path, anchor = m.group(2).partition("#")[0], ""
        if "#" in m.group(2):
            anchor = "#" + m.group(2).split("#", 1)[1]
        return f'{m.group(1)}data-doc="{m.group(2)}" href="{html.escape(doc_url(path, anchor))}"'
    return re.sub(r'(<a [^>]*?)data-doc="([^"]+)" href="[^"]*"', one, page)


def with_film(page, name, film):
    """The video section with a film from YouTube in place of our own file (docs_site/films.py)."""
    if not film["youtube"]:
        raise SystemExit(f"site/build.py: {name} has no YouTube id in docs_site/films.json")
    block = f'<div class="video">\n      {films.film_html(film, f"img/{name}.webp")}\n    </div>'
    page, n = re.subn(r'<div class="video">.*?</div>', lambda _: block, page, count=1, flags=re.S)
    if n != 1:
        raise SystemExit("site/build.py: index.html has no video block")
    page = re.sub(r'<p class="note">Two and a half minutes, with voice and captions\. ', '<p class="note">With voice and captions. ', page)
    return page


def ai_film_block():
    """The film of the AI section: a picture until the click, then the player of YouTube (films.js)."""
    film = films.load()[AI_FILM]
    if not film["youtube"]:
        raise SystemExit(f"site/build.py: {AI_FILM} has no YouTube id in docs_site/films.json")
    return ("<!-- ai-film:start (generated by site/build.py; do not edit) -->\n"
            f'    <div class="ai-film">{films.film_html(film, f"img/{AI_FILM}.webp")}</div>\n    <!-- ai-film:end -->')


def write_film(name):
    """What the page needs for its films; site/ is served on its own, so the files are copied here."""
    if name:
        shutil.copyfile(os.path.join(films.PICTURES, f"{name}.webp"), os.path.join(SITE, "img", f"{name}.webp"))
    for part in ("films.css", "films.js"):
        shutil.copyfile(os.path.join(films.HERE, part), os.path.join(SITE, part))
        shutil.copyfile(os.path.join(films.HERE, part), os.path.join(ROOT, "frontend/src/demo", part))   # T2746: the image is built from frontend/ alone


def easy_button(provider):
    """(address of the button, the notice next to it). There is a notice exactly when the address carries a code."""
    code, page, notice = provider["code"], provider["code_page"], provider["notice"]
    if not code:
        return provider["page"], ""
    if not re.fullmatch(r"[A-Za-z0-9_-]+", code) or "{code}" not in page or not notice:
        raise SystemExit(f"site/build.py: {provider['name']}: a code needs plain characters, code_page and notice")
    return page.format(code=code), notice


def easy_address(address):
    return (f'<div class="code" role="group" aria-label="Address of the file"><pre><code>'
            f'<span data-copy="Copy the address">{html.escape(address)}</span></code></pre></div>')


def easy_provider(provider):
    esc = html.escape
    name = esc(provider["name"])
    url, notice = easy_button(provider)
    rel = "sponsored noopener" if notice else "noopener"
    note = f' <span class="note">{esc(notice)}</span>' if notice else ""
    return f"""    <div class="easy-steps">
      <div>
        <h4>1. Get a server at {name}</h4>
        <p>{provider["server"]}</p>
        <p class="provider"><a class="btn btn-primary" href="{esc(url)}" rel="{rel}">Get a server at {name}</a>{note}</p>
      </div>
      <div>
        <h4>2. Start edablo on it</h4>
        <ol class="by-hand">
          <li>{provider["clicks"]}</li>
          <li>Choose <b>Compose from URL</b> and paste this address:
            {easy_address(provider["file"])}</li>
          <li>Type the name <b>edablo</b> and press <b>Deploy</b>.</li>
          <li>Wait about two minutes, then open the address of your server in the browser.</li>
        </ol>
        <p><strong>One warning from your browser is expected.</strong> A new server has no certificate yet. Check that the address is the one your provider shows, then continue.</p>
      </div>
    </div>"""


def easy_section(on=None):
    """The block between easy:start and easy:end: empty while EASY is off."""
    if not (EASY if on is None else on):
        return "<!-- easy:start -->\n  <!-- easy:end -->"
    steps = "\n".join(map(easy_provider, EASY_PROVIDERS))
    return f"""<!-- easy:start -->
  <div class="wrap easy">
    <h3 id="no-terminal">No terminal? Two steps in the browser</h3>
    <p>You get a server at a provider and start edablo on it from one file. Then a page asks for the name of your company, your e-mail and a password. edablo is free. You pay only for the server, directly to the provider.</p>
{steps}
    <div class="easy-other">
      <h4>Another provider?</h4>
      <p>The same two steps fit a server with 4 GB of RAM or more whose control panel starts a Docker Compose file from an address. Names there differ. If Traefik already runs on the server, use the address above, otherwise this one:</p>
      {easy_address(EASY_COMPOSE)}
    </div>
    <p><a class="link" data-doc="{EASY_CHAPTER}" href="{DOCS}">Every step, to the finished account &rarr;</a></p>
  </div>
  <!-- easy:end -->"""


def report_links(page, address=None, newsletter=None):
    """The form for bugs and ideas, next to the two GitHub links: in the FAQ answer about help
    and in the footer. Nothing while there is no address."""
    address = REPORT_FORM if address is None else address
    newsletter = NEWSLETTER if newsletter is None else newsletter
    if address and not re.fullmatch(r"https://[a-z0-9.-]+/f/[A-Za-z0-9_-]+", address):
        raise SystemExit("site/build.py: REPORT_FORM is not the address of a public form")
    faq = f', or <a href="{address}">report a bug or send an idea</a> without an account' if address else ""
    foot = f'\n      <a href="{address}" title="No account needed">Report a bug or send an idea</a>' if address else ""
    if address or newsletter:
        foot += f'\n      <a href="{PRIVACY}">Privacy</a>'
    for name, text in (("faq", faq), ("foot", foot)):
        page, n = re.subn(rf"<!-- report-{name}:start -->.*?<!-- report-{name}:end -->",
                          lambda _: f"<!-- report-{name}:start -->{text}<!-- report-{name}:end -->", page, flags=re.S)
        if n != 1:
            raise SystemExit(f"site/build.py: index.html must hold exactly one report-{name} block")
    return page


def newsletter_block(on=None):
    """The section and its script tag; ("", "") while NEWSLETTER is off."""
    if not (NEWSLETTER if on is None else on):
        return "", ""
    return ("""<!-- newsletter:start (generated by site/build.py; do not edit) -->
<section id="newsletter" class="band" aria-labelledby="newsletter-title">
  <div class="wrap">
    <h2 id="newsletter-title">Want to know about updates?</h2>
    <p class="section-lead">Sign up for our newsletter. Only big news, a few times a year.</p>
    <form id="newsletter-form" class="signup" method="post">
      <label for="newsletter-email">Your email</label>
      <input id="newsletter-email" name="email" type="email" autocomplete="email" maxlength="254" required>
      <div class="signup-info" aria-hidden="true"><input name="info" type="text" tabindex="-1" autocomplete="off" data-1p-ignore data-lpignore="true" data-bwignore></div>
      <button class="btn btn-primary" type="submit">Sign up</button>
    </form>
    <p id="newsletter-status" class="signup-status" role="status"></p>
    <noscript><p class="note">The sign-up needs JavaScript.</p></noscript>
    <p class="note">We'll ask you to confirm by email. Unsubscribe any time. <a href="%s">Privacy</a>.</p>
  </div>
</section>
<!-- newsletter:end -->

""" % PRIVACY, '<script src="newsletter.js" type="module"></script><!-- newsletter -->\n')


def place_newsletter(page, on=None):
    """Last in <main>. No marker stays behind while it is off."""
    page = re.sub(r"<!-- newsletter:start.*?<!-- newsletter:end -->\n\n", "", page, flags=re.S)
    page = re.sub(r"<script [^>]*></script><!-- newsletter -->\n", "", page)
    block, script = newsletter_block(on)
    if page.count("</main>") != 1 or page.count("</head>") != 1:
        raise SystemExit("site/build.py: index.html must hold exactly one </main> and one </head>")
    return page.replace("</main>", block + "</main>").replace("</head>", script + "</head>")


def newsletter_script(on=None):
    """The text of newsletter.js; None while NEWSLETTER is off."""
    if not (NEWSLETTER if on is None else on):
        return None
    parts = []
    for path in ("frontend/src/utils/formProof.js", "site/newsletter.src.js"):
        with open(os.path.join(ROOT, path), encoding="utf-8") as handle:
            parts.append(handle.read())
    return "// Written by site/build.py from frontend/src/utils/formProof.js and site/newsletter.src.js.\n" + "\n".join(parts)


def switched_files():
    """{file in site/: its text, or None when a switch is off and it must not exist}"""
    return {PRIVACY: None, "newsletter.js": newsletter_script()}   # the privacy page: see --privacy


def render():
    with open(PAGE, encoding="utf-8") as handle:
        page = handle.read()
    items = widgets()
    page, n = re.subn(r"<!-- widgets:start.*?<!-- widgets:end -->", lambda _: section(items), page, flags=re.S)
    if n != 1:
        raise SystemExit("site/build.py: index.html must hold exactly one widgets:start ... widgets:end block")
    page, n = re.subn(r"<!-- fields:start.*?<!-- fields:end -->", lambda _: fields_section(), page, flags=re.S)
    if n != 1:
        raise SystemExit("site/build.py: index.html must hold exactly one fields:start ... fields:end block")
    page, n = re.subn(r"<!-- uses:start.*?<!-- uses:end -->", lambda _: uses_section(), page, flags=re.S)
    if n != 1:
        raise SystemExit("site/build.py: index.html must hold exactly one uses:start ... uses:end block")
    page, n = re.subn(r"<!-- compare:start.*?<!-- compare:end -->", lambda _: compare_section(comparison()), page, flags=re.S)
    if n != 1:
        raise SystemExit("site/build.py: index.html must hold exactly one compare:start ... compare:end block")
    page, n = re.subn(r"<!-- easy:start.*?<!-- easy:end -->", lambda _: easy_section(), page, flags=re.S)
    if n != 1:
        raise SystemExit("site/build.py: index.html must hold exactly one easy:start ... easy:end block")
    page = report_links(page)                                    # before data_block: it reads the FAQ
    page, n = re.subn(r"<!-- share:start.*?<!-- share:end -->", lambda _: share_block(page), page, flags=re.S)
    if n != 1:
        raise SystemExit("site/build.py: index.html must hold exactly one share:start ... share:end block")
    page, n = re.subn(r"<!-- data:start.*?<!-- data:end -->", lambda _: data_block(page), page, flags=re.S)
    if n != 1:
        raise SystemExit("site/build.py: index.html must hold exactly one data:start ... data:end block")
    page, n = re.subn(r"<!-- ai-film:start.*?<!-- ai-film:end -->", lambda _: ai_film_block(), page, flags=re.S)
    if n != 1:
        raise SystemExit("site/build.py: index.html must hold exactly one ai-film:start ... ai-film:end block")
    page = place_newsletter(place_shots(page))
    if FILM and "data-film=" not in page:
        page = with_film(page, FILM, films.load()[FILM])
    return relink(page), items


def write_thumbs(items):
    from PIL import Image
    os.makedirs(os.path.join(SITE, THUMBS), exist_ok=True)
    wanted = set()
    for w in items:
        if not w["picture"]:
            continue
        target = os.path.join(SITE, thumb_name(w["picture"]))
        wanted.add(os.path.basename(target))
        with Image.open(os.path.join(ROOT, "docs/screenshots", w["picture"])) as im:
            im = im.convert("RGB")
            box_h = int(THUMB_WIDTH * 0.625)                     # the 16:10 frame of the grid
            if im.height >= im.width * 0.625:                   # tall: the top of the screen
                out = im.crop((0, 0, im.width, int(im.width * 0.625))).resize((THUMB_WIDTH, box_h), Image.LANCZOS)
            else:                                               # a strip: whole, centred, never enlarged
                scale = min(THUMB_WIDTH / im.width, box_h / im.height, 1.0)
                small = im.resize((max(1, int(im.width * scale)), max(1, int(im.height * scale))), Image.LANCZOS)
                out = Image.new("RGB", (THUMB_WIDTH, box_h), "white")
                out.paste(small, ((THUMB_WIDTH - small.width) // 2, (box_h - small.height) // 2))
            out.save(target, "WEBP", quality=82, method=6)
    for name in os.listdir(os.path.join(SITE, THUMBS)):
        if name not in wanted:
            os.remove(os.path.join(SITE, THUMBS, name))


class NoOperator(Exception):
    """Without a name and an address there is no privacy page."""


def read_operator(path):
    """The one line that says who runs the website, from a file outside the repository."""
    try:
        with open(path, encoding="utf-8") as handle:
            lines = [line.strip() for line in handle if line.strip()]
    except (OSError, UnicodeDecodeError) as error:
        raise NoOperator(f"{path} cannot be read ({type(error).__name__})") from None
    if len(lines) != 1 or not 20 <= len(lines[0]) <= 300 or not lines[0].endswith(".") or re.search(r"[<>{}]", lines[0]):
        raise NoOperator(f"{path} must hold one line of 20 to 300 characters that ends with a full stop, without < > {{ }}")
    return lines[0]


def privacy_page(address=None, newsletter=None, operator=None):
    """The text of privacy.html with the parts whose switch is on; None while both are off."""
    on = {"REPORT_FORM": REPORT_FORM if address is None else address,
          "NEWSLETTER": NEWSLETTER if newsletter is None else newsletter}
    if not any(on.values()):
        return None
    with open(os.path.join(SITE, "privacy.src.html"), encoding="utf-8") as handle:
        page = handle.read()
    page = re.sub(r"<!-- T2638: the source.*?-->", "<!-- written by site/build.py from privacy.src.html -->", page, count=1, flags=re.S)
    if not operator or page.count(OPERATOR_MARK) != 1:
        raise NoOperator("nobody is named as the one who runs the website")
    page = page.replace(OPERATOR_MARK, html.escape(operator))
    return re.sub(r" *<!-- only (\w+) -->\n(.*?) *<!-- end -->\n\n?", lambda m: m.group(2) + "\n" if on[m.group(1)] else "", page, flags=re.S)


def privacy_file(name=PRIVACY):
    """What stands in that file of site/ now; None = no such file."""
    path = os.path.join(SITE, name)
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def write_switched():
    for name, text in switched_files().items():
        path = os.path.join(SITE, name)
        if text is not None:
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(text)
        elif os.path.isfile(path):
            os.remove(path)


def make_privacy(source, target):
    """What edablo-web-refresh calls on our server. 0 = written, or both switches are off."""
    if not (REPORT_FORM or NEWSLETTER):
        print("privacy page: off")
        return 0
    try:
        text = privacy_page(operator=read_operator(source))
    except NoOperator as reason:
        print(f"NO privacy page is built: {reason}")      # never the content of the file
        return 1
    with open(target, "w", encoding="utf-8") as handle:
        handle.write(text)
    print("privacy page: written")
    return 0


def main():
    if "--privacy" in sys.argv:
        return make_privacy(*sys.argv[sys.argv.index("--privacy") + 1:][:2])
    if "--compare-md" in sys.argv:
        print(compare_markdown(comparison()))
        return 0
    if "--share" in sys.argv:
        draw_share()
        return 0
    page, items = render()
    missing = [w["type"] for w in items if w["picture"] and not os.path.isfile(os.path.join(SITE, thumb_name(w["picture"])))]
    missing += [t[3] for t in FIELD_TILES if not os.path.isfile(os.path.join(SITE, field_thumb(t[3])))]
    missing += [shot_name(p, w) for p in page_shots(page) for w in shot_plan(p)[2]
                if not os.path.isfile(os.path.join(SITE, shot_name(p, w)))]
    if "--check" in sys.argv:
        with open(PAGE, encoding="utf-8") as handle:
            current = handle.read()
        stale = stale_files() + [name for name, text in switched_files().items() if privacy_file(name) != text]
        if stale:
            print(f"site/: not what the code says: {', '.join(stale)}. Run: python3 site/build.py")
            return 1
        if current != page or missing:
            print("site/index.html is not what the code says (a widget added, renamed or moved, "
                  f"or a documentation link changed); missing pictures: {missing or 'none'}. Run: python3 site/build.py")
            return 1
        print(f"site/index.html matches: {len(items)} views and widgets, links to {DOCS}")
        return 0
    write_thumbs(items)
    write_field_thumbs()
    write_shots(page)
    write_film(FILM)
    write_switched()
    with open(PAGE, "w", encoding="utf-8") as handle:
        handle.write(page)
    for name, text in crawler_files().items():
        with open(os.path.join(SITE, name), "w", encoding="utf-8") as handle:
            handle.write(text)
    print(f"site/index.html written: {len(items)} views and widgets, links to {DOCS}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
