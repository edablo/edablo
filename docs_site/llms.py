# SPDX-License-Identifier: AGPL-3.0-or-later
"""The documentation as plain text for AI assistants (T2567), after https://llmstxt.org.

llms.txt lists every page of the navigation with its address and description; llms-full.txt is
the text of all of them as clean Markdown, in the same order. build.py gives the pages
(llms_pages) and writes both into the site. Only the standard library: the test runs without
the build's packages.
"""
import posixpath
import re
from typing import NamedTuple

import films as _films
from hooks import slugify

INDEX = "llms.txt"
FULL = "llms-full.txt"

# A Markdown link or picture; one level of brackets inside its text. build.py uses it too.
LINK = re.compile(r"(!?\[(?:[^\[\]]|\[[^\]]*\])*\]\()([^)\s]+)([^)]*\))")
# Fenced blocks (also indented in a list) and code spans (also broken over two lines): examples,
# never rewritten.
CODE = re.compile(r"(^[ \t]*(?P<fence>```|~~~).*?^[ \t]*(?P=fence)[^\n]*$"
                  r"|(?<!`)(?P<tick>`+)(?!`)(?:[^\n]|\n(?![ \t]*\n))*?(?<!`)(?P=tick)(?!`))", re.S | re.M)
# Real HTML only: "<id>" in an example of a command is a placeholder.
TAG = re.compile(r"<!--|</?(?:a|abbr|b|br|button|center|code|dd|details|div|dl|dt|em|font|h[1-6]|hr|i|iframe|img|kbd|li|"
                 r"mark|ol|p|picture|pre|s|script|small|source|span|strong|style|sub|summary|sup|svg|table|tbody|"
                 r"td|th|thead|tr|u|ul|video)\b[^<>\n]*>", re.I)


class Page(NamedTuple):
    part: str          # the chapter of the navigation, "" for the pages above the chapters
    title: str
    name: str          # where the page stands in the site, e.g. "views/kanban.md"
    markdown: str      # links relative inside the site


def address(site_url, name):
    return site_url if name == "index.md" else site_url + (name[:-3] + ".html" if name.endswith(".md") else name)


def _outside_code(text, change):
    """`change` applied to everything but the code of `text`."""
    code = []

    def put_aside(match):
        code.append(match.group(0))
        return f"\x00{len(code) - 1}\x00"

    text = change(CODE.sub(put_aside, text))
    return re.sub("\x00(\\d+)\x00", lambda m: code[int(m.group(1))], text)


def film_line(film):
    return f"Film: [{film['title']}](https://www.youtube.com/watch?v={film['youtube']}) ({film['length']})"


def _with_films(text, name, public):
    """The public films of a chapter where the website shows them: under the title or under
    their heading; "[film:name]" is that film, or nothing when it is not public."""
    text = re.sub(r"^\[film:([a-z0-9-]+)\][ \t]*$",
                  lambda m: film_line(public[m.group(1)]) if m.group(1) in public else "", text, flags=re.M)
    for section, names in _films.of_chapter(public, name).items():
        block = "\n".join(f"- {film_line(public[film])}" for film in names)
        headings = re.finditer(r"^(#{1,4})[ \t]+(.+?)[ \t]*$", text, re.M)
        found = next((h for h in headings
                      if (slugify(re.sub(r"[`*]", "", h[2])) == section if section else len(h[1]) == 1)), None)
        cut = found.end() if found else 0
        text = f"{text[:cut]}\n\n{block}\n{text[cut:]}"
    return text


def films_text(public):
    """The page "Films" by playlist, titles and links only."""
    playlists = {}
    for film in public.values():
        playlists.setdefault(film["playlist"], []).append(f"- {film_line(film)}")
    return "\n\n".join(["# Films", *(f"## {name}\n\n" + "\n".join(lines) for name, lines in playlists.items())])


def clean(page, site_url, names, public, problems):
    """One page as it stands in llms-full.txt."""
    folder, own = posixpath.dirname(page.name), address(site_url, page.name)

    def link(match):
        opening, href, closing = match.groups()
        if opening.startswith("!"):                     # the picture goes, its text stays
            alt = opening[2:-2].strip()
            return f"(Picture: {alt})" if alt else ""
        if re.match(r"[a-z][a-z0-9+.-]*:", href, re.I):
            return match.group(0)
        path, _, anchor = href.partition("#")
        target = posixpath.normpath(posixpath.join(folder, path)) if path else page.name
        if target.endswith(".md") and target not in names:
            problems.append(f"{FULL}: {page.name}: a link to {href}, which is not a page of the file")
        url = own if not path else address(site_url, target)
        return f"{opening}{url}{'#' + anchor if anchor else ''}{closing}"

    def change(text):
        text = re.sub(r"<!--.*?-->\n?", "", text, flags=re.S)
        # Pictures first: a picture may be the text of a link.
        text = re.sub(r"!\[[^\[\]]*\]\([^)]*\)", lambda m: link(LINK.match(m[0])), text)
        text = LINK.sub(link, text)
        for tag in TAG.findall(text):
            problems.append(f"{FULL}: {page.name}: HTML in the text: {tag} (write it as `code`)")
        return text

    text = _outside_code(_with_films(page.markdown, page.name, public), change)
    text = "\n".join(line.rstrip() for line in text.split("\n"))
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def index_text(pages, site_url, summary, descriptions):
    lines = ["# edablo documentation", "", f"> {summary}", "",
             f"The whole manual in one plain file: [{FULL}]({site_url}{FULL})"]
    part = None
    for page in pages:
        if page.part != part:
            part = page.part
            lines += ["", f"## {part or 'Overview'}", ""]
        lines.append(f"- [{page.title}]({address(site_url, page.name)}): {descriptions[page.name]}")
    return "\n".join(lines) + "\n"


def full_text(pages, site_url, summary, public, problems):
    names = {page.name for page in pages}
    text = [f"# edablo documentation\n\n> {summary}\n\nEvery page of {site_url} in the order of its "
            "navigation. Before each page: its title and its address."]
    for page in pages:
        head = [f"Page: {page.title}", f"Chapter: {page.part}" if page.part else "",
                f"Address: {address(site_url, page.name)}"]
        text.append("---\n" + "\n".join(filter(None, head)) + "\n---\n\n"
                    + clean(page, site_url, names, public, problems))
    return "\n\n".join(text) + "\n"


def broken_links(text, site_url, site):
    """Addresses of the site in `text` that the built site (a folder) does not answer."""
    bad, ids = [], {}
    for found in sorted(set(re.findall(re.escape(site_url) + r"[^\s)\]>\"'`,]*", text))):
        path, _, anchor = found[len(site_url):].partition("#")
        target = site / (path.rstrip(".") or "index.html")
        if not target.is_file():
            bad.append(found)
        elif anchor:
            if target not in ids:
                ids[target] = set(re.findall(r'\bid="?([^"\s>]+)', target.read_text(encoding="utf-8")))
            if anchor.rstrip(".:") not in ids[target]:
                bad.append(found)
    return bad
