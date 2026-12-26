# SPDX-License-Identifier: AGPL-3.0-or-later
"""Documentation website (MkDocs Material) and PDF from the sources in this repository.

Sources: docs/manual/en (its README.md is the table of contents and gives the navigation),
selfhosted/README.md (installation), docs_site/whats-new.md, CHANGELOG.md, NOTICE with LICENSE, TRADEMARKS.md and docs/screenshots.
Every page gets its own description from descriptions.json, see descriptions.py.
For AI assistants the site also carries llms.txt and llms-full.txt, see llms.py.
The sources are copied into one folder with their links rewritten; nothing in the
repository is changed. Run it through docs_site/build.sh.
The films of the chapters come from films.json, see films.py.
"""
import datetime
import html
import os
import posixpath
import re
import shutil
import subprocess
import sys
from pathlib import Path

import descriptions
import films
import llms
from hooks import slugify

# The packages of the build are imported where they are used: the tests read the pages without them.

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = HERE / "_out"
STAGE = OUT / "stage"
MANUAL = "docs/manual/en"
PDF_NAME = "edablo-manual.pdf"
WHATS_NEW = "docs_site/whats-new.md"   # the bigger news; the website only, not the PDF
SUPPORT = "Support and contact"
MARK = ROOT / "frontend/public/favicon.svg"   # the same grid the application shows
REPO_URL = os.environ.get("DOCS_REPO_URL", "https://github.com/edablo/edablo")
SITE_HOST = "docs.edablo.com"   # custom domain of the published site (T2387)
HOME_URL = "https://edablo.com/"
SITE_URL = os.environ.get("DOCS_SITE_URL", f"https://{SITE_HOST}/")
DESCRIPTION = "The manual of edablo, the open-source panel builder for your business data: installation, pages, widgets, automations and roles."
SHARE = ROOT / "site/img/share.png"   # one picture for every page, the landing page's own

LINK = llms.LINK
CODE = re.compile(r"(^```.*?^```[^\n]*$|`[^`\n]*`)", re.S | re.M)
LIST_ITEM = re.compile(r"^(\s*)([-*+]|\d+\.)\s")


def staged_name(repo_path):
    """Where a file of the repository lands in the site, or None when it is not part of it."""
    fixed = {"selfhosted/README.md": "install.md", "CHANGELOG.md": "changelog.md",
             "LICENSE": "license.md", "TRADEMARKS.md": "trademarks.md",
             f"{MANUAL}/README.md": "index.md", WHATS_NEW: "whats-new.md"}
    if repo_path in fixed:
        return fixed[repo_path]
    if repo_path.startswith(MANUAL + "/"):
        return repo_path[len(MANUAL) + 1:]
    if repo_path.startswith("docs/screenshots/"):
        return repo_path[len("docs/"):]
    return None


def lists_for_python_markdown(text):
    """GitHub starts a list right after a paragraph and counts a list item's content from
    the end of its marker (2 or 3 spaces). Python-Markdown wants a blank line before the
    list and 4 spaces per level, so indented code and sub-lists are moved to that."""
    out, levels, fenced, blank = [], [], False, True
    for line in text.split("\n"):
        stripped = line.lstrip(" ")
        indent = len(line) - len(stripped)
        item = None if fenced or (not levels and indent > 3) else LIST_ITEM.match(line)
        if stripped:
            # A shallower line ends the levels, unless it just continues a paragraph.
            if item or blank:
                while levels and indent < levels[-1]:
                    levels.pop()
            if item:
                if not levels and out and out[-1].strip():
                    out.append("")
                line = " " * (4 * len(levels)) + stripped
                levels.append(indent + len(item.group(2)) + 1)
            elif levels and indent >= levels[-1]:
                line = " " * (4 * len(levels) + indent - levels[-1]) + stripped
        if stripped.startswith("```"):
            fenced = not fenced
        blank = not stripped
        out.append(line)
    return "\n".join(out)


def convert(repo_path, problems, python_markdown=True):
    """The text of one page with its links pointing inside the site or at the repository.
    python_markdown=False keeps the lists as written (for llms-full.txt)."""
    text = (ROOT / repo_path).read_text(encoding="utf-8")
    target_dir = posixpath.dirname(staged_name(repo_path))

    def link(match):
        href = match.group(2)
        if re.match(r"[a-z][a-z0-9+.-]*:|#", href, re.I):
            return match.group(0)
        path, _, anchor = href.partition("#")
        found = posixpath.normpath(posixpath.join(posixpath.dirname(repo_path), path))
        if not (ROOT / found).exists():
            problems.append(f"{repo_path}: dead link {href}")
            return match.group(0)
        name = staged_name(found)
        if name is None:
            new = f"{REPO_URL}/{'tree' if (ROOT / found).is_dir() else 'blob'}/main/{found}"
        else:
            new = posixpath.relpath(name, target_dir or ".")
        return match.group(1) + new + ("#" + anchor if anchor else "") + match.group(3)

    # A link inside code is an example. Code is put aside, not cut out: a link's text may be code.
    code = []

    def put_aside(match):
        code.append(match.group(0))
        return f"\x00{len(code) - 1}\x00"

    if repo_path == "CHANGELOG.md" and version():
        # The release date is a build-time value: a release that is not dated yet gets the
        # day of this build, so the changelog and the cover of the PDF always agree.
        text = text.replace(f"## [{version()}] - not yet released",
                            f"## [{version()}] - {datetime.date.today().isoformat()}")
    text = CODE.sub(put_aside, text)
    text = re.sub(r"<!--.*?-->\n?", "", text, flags=re.S)   # notes for the coverage tests
    text = LINK.sub(link, text)
    text = re.sub("\x00(\\d+)\x00", lambda m: code[int(m.group(1))], text)
    return lists_for_python_markdown(text) if python_markdown else text


def licence_page():
    """Plain text with its own line breaks and indents: kept exactly as it is."""
    notice, licence = ((ROOT / name).read_text(encoding="utf-8") for name in ("NOTICE", "LICENSE"))
    return f"# Licence\n\n```text\n{notice}```\n\n## GNU AGPL, version 3\n\n```text\n{licence}```\n"


def index_page(shown, problems, python_markdown=True):
    """The start page: the manual's README, then what the website adds to it."""
    index = convert(f"{MANUAL}/README.md", problems, python_markdown)
    if shown:
        index += "\n\n## Films\n\n[All films, and five to start with](films.md)\n"
    index += f"\n\n## The whole documentation in one file\n\n[Download the PDF]({PDF_NAME})\n"
    return index + f"\nAsk your own AI: give it this address, {SITE_URL}{llms.FULL}\n"


def table_of_contents():
    """[(part, [(title, repo path)])] from the manual's README.md."""
    parts, current = [], None
    for line in (ROOT / MANUAL / "README.md").read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            current = (line[3:].strip(), [])
            parts.append(current)
        entry = re.match(r"- \[([^\]]+)\]\(([^)]+\.md)\)", line)
        if entry and current:
            current[1].append((entry.group(1), f"{MANUAL}/{entry.group(2)}"))
    return parts


def films_of_this_build():
    return films.shown(films.load(), os.environ.get(films.PREVIEW) == "1")


def stage(problems):
    """Copies every source into STAGE; returns the navigation parts."""
    parts = [("Install", [("Self-hosted installation", "selfhosted/README.md")])]
    toc = table_of_contents()
    parts += [part for part in toc if part[0] != SUPPORT]
    parts.append(("About", [("Changelog", "CHANGELOG.md"), ("Licence", "LICENSE"),
                            ("Trademarks", "TRADEMARKS.md")]))
    parts += [part for part in toc if part[0] == SUPPORT]   # the last chapter of the documentation

    shutil.copytree(ROOT / "docs/screenshots", STAGE / "screenshots",
                    ignore=shutil.ignore_patterns("*.json"))
    shutil.copytree(ROOT / MANUAL / "images", STAGE / "images")
    shutil.copyfile(MARK, STAGE / "images/edablo-mark.svg")
    shutil.copyfile(SHARE, STAGE / "images/share.png")
    (STAGE / "stylesheets").mkdir()
    shutil.copyfile(HERE / "brand.css", STAGE / "stylesheets/brand.css")
    chapters = {staged_name(path) for _, pages in parts for _, path in pages}
    for name, film in films.load().items():
        for chapter in [film["chapter"], *film.get("also", [])]:
            if chapter not in chapters:
                problems.append(f"films.json: {name}: no chapter {chapter}")
    shown = films_of_this_build()
    if shown:                                  # a site without films ships nothing for them
        (STAGE / "films").mkdir()
        for name in shown:
            shutil.copyfile(HERE / "films" / f"{name}.webp", STAGE / "films" / f"{name}.webp")
        for name in ("films.css", "films.js"):
            shutil.copyfile(HERE / name, STAGE / "films" / name)
        (STAGE / "films.md").write_text(films.films_page(shown, os.environ.get(films.PREVIEW) == "1"), encoding="utf-8")
    for _, pages in parts:
        for _, repo_path in pages:
            target = STAGE / staged_name(repo_path)
            target.parent.mkdir(parents=True, exist_ok=True)
            text = licence_page() if repo_path == "LICENSE" else convert(repo_path, problems)
            target.write_text(text, encoding="utf-8")
    (STAGE / "whats-new.md").write_text(convert(WHATS_NEW, problems), encoding="utf-8")
    (STAGE / "index.md").write_text(index_page(shown, problems), encoding="utf-8")
    return parts


def llms_pages(parts, problems):
    """Every page of the navigation, in its order, for llms.txt and llms-full.txt. Only the films
    the published site shows, so a preview build writes the same two files."""
    public = films.shown(films.load(), False)
    pages = [llms.Page("", "Home", "index.md", index_page(public, problems, False)),
             llms.Page("", "What's new", "whats-new.md", convert(WHATS_NEW, problems, False))]
    if public:
        pages.append(llms.Page("", "Films", "films.md", llms.films_text(public)))
    for part, items in parts:
        for title, path in items:
            text = licence_page() if path == "LICENSE" else convert(path, problems, False)
            pages.append(llms.Page(part, title, staged_name(path), text))
    return pages, public


def write_llms(parts, site, problems):
    pages, public = llms_pages(parts, problems)
    texts = {llms.INDEX: llms.index_text(pages, SITE_URL, DESCRIPTION, descriptions.load()),
             llms.FULL: llms.full_text(pages, SITE_URL, DESCRIPTION, public, problems)}
    for name, text in texts.items():
        (site / name).write_text(text, encoding="utf-8")
    return texts


def version():
    file = ROOT / "VERSION"
    return file.read_text().strip() if file.exists() else ""


def build_pdf(parts, target):
    import markdown
    from weasyprint import CSS, HTML

    keys = {staged_name(path): "p-" + re.sub(r"\W+", "-", staged_name(path)[:-3])
            for _, pages in parts for _, path in pages}
    keys["index.md"] = "contents"
    toc, articles = [], []
    for part, pages in parts:
        toc.append(f'<li class="part">{html.escape(part)}</li>')
        for number, (title, path) in enumerate(pages):
            name = staged_name(path)
            key, folder = keys[name], posixpath.dirname(name)
            toc.append(f'<li><a href="#{key}">{html.escape(title)}</a></li>')
            body = markdown.markdown(
                (STAGE / name).read_text(encoding="utf-8"),
                extensions=["tables", "toc", "attr_list", "pymdownx.superfences"],
                extension_configs={"toc": {"slugify": slugify}})

            def link(match):
                attr, href = match.group(1), match.group(2)
                if href.startswith("#"):
                    return f'{attr}="#{key}--{href[1:]}"'
                if re.match(r"[a-z][a-z0-9+.-]*:", href, re.I):
                    return match.group(0)
                path, _, anchor = href.partition("#")
                found = posixpath.normpath(posixpath.join(folder or ".", path))
                if attr == "src":
                    return f'src="{found}"'
                if found not in keys:
                    return f'href="{html.escape(found)}"'
                return f'href="#{keys[found]}{"--" + anchor if anchor else ""}"'

            body = re.sub(r'\bid="([^"]+)"', lambda m: f'id="{key}--{m.group(1)}"', body)
            body = re.sub(r'\b(href|src)="([^"]*)"', link, body)
            repeat = " repeat" if number else ""
            articles.append(f'<article id="{key}"><p class="part-title{repeat}">{html.escape(part)}</p>{body}</article>')
    stamp = " · ".join(filter(None, [f"Version {version()}" if version() else "",
                                     datetime.date.today().isoformat()]))
    document = (
        '<!doctype html><html lang="en"><head><meta charset="utf-8"><title>edablo documentation</title></head><body>'
        f'<section class="cover"><img class="mark" src="images/edablo-mark.svg" alt=""><h1>edablo</h1>'
        f'<p class="by">by EDAB Automation</p>'
        f'<p class="subtitle">Installation and user manual</p><p class="stamp">{stamp}</p></section>'
        f'<section class="toc" id="contents"><h1>Contents</h1><ul>{"".join(toc)}</ul></section>'
        f'{"".join(articles)}</body></html>')
    # url() in a stylesheet file is relative to the file, so the running mark is given here.
    running = CSS(string='@page { @top-left { background-image: url("%s"); } @bottom-left { content: "%s"; } }'
                  % ((STAGE / "images/edablo-mark.svg").as_uri(), f"Version {version()}" if version() else "edablo"))
    HTML(string=document, base_url=str(STAGE) + "/").write_pdf(
        target, stylesheets=[str(HERE / "pdf.css"), running])


def mkdocs_config(parts):
    nav = [{"Home": "index.md"}, {"What's new": "whats-new.md"}]
    if films_of_this_build():
        nav.append({"Films": "films.md"})
    nav += [{part: [{title: staged_name(path)} for title, path in pages]} for part, pages in parts]
    config = {
        "site_name": "edablo documentation",
        "docs_dir": str(STAGE),
        "site_dir": str(OUT / "site"),
        "site_url": SITE_URL,
        "site_description": DESCRIPTION,
        "repo_url": REPO_URL,
        "repo_name": REPO_URL.split("github.com/")[-1],
        "edit_uri": "",
        # The way back to the website. The private preview leads to the private preview of the website.
        "extra": {"home_url": "/site-preview/" if os.environ.get(films.PREVIEW) == "1" else HOME_URL},
        # Pages as folder/index.html would need a server that serves the index of a folder.
        "use_directory_urls": False,
        "theme": {
            "name": "material",
            "custom_dir": str(HERE / "overrides"),
            "font": False,                    # no web fonts from another server
            "language": "en",
            "logo": "images/edablo-mark.svg",
            "favicon": "images/edablo-mark.svg",
            "features": ["navigation.top", "navigation.footer", "search.highlight", "search.suggest"],
            "palette": [
                {"media": "(prefers-color-scheme: light)", "scheme": "default", "primary": "white",
                 "toggle": {"icon": "material/weather-night", "name": "Dark mode"}},
                {"media": "(prefers-color-scheme: dark)", "scheme": "slate", "primary": "black",
                 "toggle": {"icon": "material/weather-sunny", "name": "Light mode"}},
            ],
        },
        "extra_css": ["stylesheets/brand.css"],
        "plugins": ["search"],
        "hooks": [str(HERE / "hooks.py")],
        "markdown_extensions": [
            "tables", "attr_list", "pymdownx.superfences",
            {"toc": {"permalink": True}},
        ],
        "validation": {"links": {"anchors": "warn"}},
        "nav": nav,
    }
    if films_of_this_build():
        config["extra_css"].append("films/films.css")
        config["extra_javascript"] = ["films/films.js"]
    import yaml

    text = yaml.safe_dump(config, sort_keys=False, allow_unicode=True)
    # safe_dump cannot write a reference to a function.
    text = text.replace("permalink: true\n", "permalink: true\n    slugify: !!python/name:hooks.slugify ''\n")
    (OUT / "mkdocs.yml").write_text(text, encoding="utf-8")


def check_descriptions(parts):
    """A page without a description, and a description without a page, stop the build."""
    pages = {"index.md", "whats-new.md", *(staged_name(path) for _, items in parts for _, path in items)}
    if films_of_this_build():
        pages.add("films.md")
    return descriptions.problems(descriptions.load(), pages, optional={"films.md"})


def check_share_tags(site):
    """Every page must carry what a shared link is previewed from (404.html is nobody's link)."""
    bad = []
    for page in sorted(site.rglob("*.html")):
        if page.name == "404.html":
            continue
        text = page.read_text(encoding="utf-8")
        if not all(part in text for part in ('property="og:title"', 'rel="canonical"',
                                             f'property="og:image" content="{SITE_URL}images/share.png"')):
            bad.append(str(page.relative_to(site)))
    if bad:
        sys.exit("pages without share tags: " + ", ".join(bad))


def main():
    shutil.rmtree(OUT, ignore_errors=True)
    STAGE.mkdir(parents=True)
    problems = []
    parts = stage(problems)
    problems += check_descriptions(parts)
    if problems:
        sys.exit("\n".join(problems))
    build_pdf(parts, STAGE / PDF_NAME)
    mkdocs_config(parts)
    env = dict(os.environ, PYTHONPATH=str(HERE), NO_MKDOCS_2_WARNING="1")
    subprocess.run([sys.executable, "-m", "mkdocs", "build", "--strict", "-f", str(OUT / "mkdocs.yml")],
                   check=True, env=env)
    check_share_tags(OUT / "site")
    texts = write_llms(parts, OUT / "site", problems)
    for name, text in texts.items():
        problems += [f"{name}: no such page or heading: {url}"
                     for url in llms.broken_links(text, SITE_URL, OUT / "site")]
    if problems:
        sys.exit("\n".join(problems))
    shutil.copyfile(STAGE / PDF_NAME, OUT / PDF_NAME)
    # GitHub Pages reads the custom domain from this file; without it every deploy drops the domain.
    (OUT / "site" / "CNAME").write_text(SITE_HOST + "\n", encoding="utf-8")
    (OUT / "site" / ".nojekyll").write_text("", encoding="utf-8")
    (OUT / "site" / "robots.txt").write_text(f"User-agent: *\nAllow: /\n\nSitemap: {SITE_URL}sitemap.xml\n",
                                             encoding="utf-8")
    print(f"site: {OUT / 'site'}\npdf:  {OUT / PDF_NAME}")


if __name__ == "__main__":
    main()
