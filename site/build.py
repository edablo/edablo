#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2383 -- writes the generated parts of site/index.html. Run it after changing either below.

1. Documentation links. Every <a data-doc="<repo path>"> gets its href from doc_url(): the
   page of that file on the documentation site DOCS (docs_site/build.py names the pages).
   the maintainer 2026-12-15 13:42 (T2390): every link points at its FINAL target already, there is
   no preview/public switch any more; a link that is dead in the beta preview is accepted.
2. The "widgets" section: every page-widget type the frontend ships, read from the registry
   by backend/scripts/screenshots/catalog.cjs (not a hand-written list), each with a
   thumbnail of its picture in docs/screenshots and a link to the manual chapter that covers it.
3. The "compare" section, from site/comparison.json: every cell names its source, and the date
   the sources were read. Read them again before you change a number, then change "checked".

    python3 site/build.py           rewrite index.html and the thumbnails (needs Pillow)
    python3 site/build.py --compare-md   print the comparison as Markdown (README, posts)
    python3 site/build.py --check   exit 1 when index.html is not what the code says
"""
import html
import json
import os
import re
import subprocess
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SITE = os.path.join(ROOT, "site")
PAGE = os.path.join(SITE, "index.html")
THUMBS = "img/widgets"
MANUAL = "docs/manual/en"
DOCS = "https://docs.edablo.com/"
THUMB_WIDTH = 560
STRIP = 0.2   # a picture lower than 1:5 is a strip that reads as empty at thumbnail size: icon instead


def staged_name(repo_path):
    """Where a repository file lands in the documentation site. The same rule as staged_name()
    in docs_site/build.py, which cannot be imported here (it loads weasyprint and markdown);
    only the two kinds of path this page links to."""
    if repo_path == "selfhosted/README.md":
        return "install.md"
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


# The data widget is a copy of the table entry in the registry; on the page it needs its own name.
NAMES = {"data": "Data widget"}


def manual_chapters():
    """widget key -> repository path of the manual chapter whose first line covers it."""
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
                if key.startswith("widget:"):
                    found[key[len("widget:"):]] = os.path.relpath(path, ROOT)
    return found


def widgets():
    with open(os.path.join(ROOT, "frontend/src/widgets/registry.js"), encoding="utf-8") as handle:
        reg = handle.read()
    with open(os.path.join(ROOT, "docs/screenshots/manifest.json"), encoding="utf-8") as handle:
        shots = json.load(handle)["keys"]
    chapters = manual_chapters()
    out = []
    for wtype in widget_keys():
        label, icon = registry_entry(reg, wtype)
        pictures = [p for p in shots.get("widget:" + wtype) or [] if not is_strip(p)]
        out.append({"type": wtype, "name": NAMES.get(wtype, label), "icon": icon,
                    "picture": pictures[0] if pictures else None,
                    "chapter": chapters.get(wtype)})
    return sorted(out, key=lambda w: w["name"].lower())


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
    return ("<!-- widgets:start (generated by site/build.py from the widget registry; do not edit) -->\n"
            f'    <h2 id="widgets-title">Every widget, ready to configure <span class="count">{len(items)}</span></h2>\n'
            '    <p class="section-lead">Each one is set up in the browser, on any of your tables. Click one to read its chapter of the manual.</p>\n'
            '    <ul class="widgets">\n' + "\n".join(rows) + "\n    </ul>\n"
            "    <!-- widgets:end -->")


def comparison():
    with open(os.path.join(SITE, "comparison.json"), encoding="utf-8") as handle:
        return json.load(handle)


COMPARE_TITLE = "How edablo compares"
COMPARE_LEAD = ("Facts from each vendor's own public pages. List prices in US dollars, without tax; "
                "they change, so follow the link before you decide.")
FITS_TITLE = "When another tool may fit better"
COMPARE_NOTE = ("Airtable, Retool, AppSheet and Power Apps are trademarks of their owners. "
                "edablo is not connected with them. Something out of date? Write to contact@edablo.com.")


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
            url = cell.get("url") or doc_url(cell["doc"])
            doc = f'data-doc="{cell["doc"]}" ' if "doc" in cell else ""
            out.append(f'        <td role="cell"><b class="who" aria-hidden="true">{esc(name)}</b>{esc(cell["text"])} '
                       f'<small>from docs, {data["checked"]}: <a {doc}href="{esc(url)}">{esc(cell["label"])}</a></small></td>')
        out.append("      </tr>")
    out += ["      </tbody>", "    </table>", f'    <h3>{esc(FITS_TITLE)}</h3>', '    <ul class="facts">']
    out += [f"      <li><b>{esc(n)}</b>: {esc(why)}</li>" for n, why in data["fits"]]
    out += ["    </ul>", f'    <p class="note">{esc(COMPARE_NOTE)}</p>', "    <!-- compare:end -->"]
    return "\n".join(out)


def compare_markdown(data):
    names = data["products"]
    out = [f"## {COMPARE_TITLE}", "", COMPARE_LEAD, "",
           "| | " + " | ".join(names) + " |", "|---" * (len(names) + 1) + "|"]
    for row in data["rows"]:
        cells = [f'{c["text"]} <sub>[from docs, {data["checked"]}]({c.get("url") or doc_url(c["doc"])})</sub>' for c in row["cells"]]
        out.append(f'| **{row["name"]}** | ' + " | ".join(cells) + " |")
    out += ["", f"**{FITS_TITLE}**", ""] + [f"- **{n}**: {why}" for n, why in data["fits"]] + ["", COMPARE_NOTE]
    return "\n".join(out)


def relink(page):
    """Point every data-doc link at its page on the documentation site."""
    def one(m):
        path, anchor = m.group(2).partition("#")[0], ""
        if "#" in m.group(2):
            anchor = "#" + m.group(2).split("#", 1)[1]
        return f'{m.group(1)}data-doc="{m.group(2)}" href="{html.escape(doc_url(path, anchor))}"'
    return re.sub(r'(<a [^>]*?)data-doc="([^"]+)" href="[^"]*"', one, page)


def render():
    with open(PAGE, encoding="utf-8") as handle:
        page = handle.read()
    items = widgets()
    page, n = re.subn(r"<!-- widgets:start.*?<!-- widgets:end -->", lambda _: section(items), page, flags=re.S)
    if n != 1:
        raise SystemExit("site/build.py: index.html must hold exactly one widgets:start ... widgets:end block")
    page, n = re.subn(r"<!-- compare:start.*?<!-- compare:end -->", lambda _: compare_section(comparison()), page, flags=re.S)
    if n != 1:
        raise SystemExit("site/build.py: index.html must hold exactly one compare:start ... compare:end block")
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


def main():
    if "--compare-md" in sys.argv:
        print(compare_markdown(comparison()))
        return 0
    page, items = render()
    missing = [w["type"] for w in items if w["picture"] and not os.path.isfile(os.path.join(SITE, thumb_name(w["picture"])))]
    if "--check" in sys.argv:
        with open(PAGE, encoding="utf-8") as handle:
            current = handle.read()
        if current != page or missing:
            print("site/index.html is not what the code says (a widget added, renamed or moved, "
                  f"or a documentation link changed); missing thumbnails: {missing or 'none'}. Run: python3 site/build.py")
            return 1
        print(f"site/index.html matches: {len(items)} widgets, links to {DOCS}")
        return 0
    write_thumbs(items)
    with open(PAGE, "w", encoding="utf-8") as handle:
        handle.write(page)
    print(f"site/index.html written: {len(items)} widgets, links to {DOCS}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
