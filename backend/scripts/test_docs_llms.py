#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2567 -- llms.txt and llms-full.txt (docs_site/llms.py): every page of the documentation in both
once, clean Markdown, only public films, nothing internal. Made from the real sources; it needs
none of the packages of the build (the build itself checks every address against the built site)."""
import ipaddress
import os
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "docs_site"))
if not (ROOT / "docs_site/llms.py").is_file() or not (ROOT / "LICENSE").is_file():
    print("SKIP test_docs_llms: this tree does not build the documentation")
    sys.exit(0)
import build  # noqa: E402  docs_site/build.py
import descriptions  # noqa: E402
import llms  # noqa: E402

failed = 0


def check(what, got, want):
    global failed
    ok = got == want
    failed += not ok
    print(f"{'PASS' if ok else 'FAIL'}  {what}" + ("" if ok else f": {got!r} (expected {want!r})"))


SITE = build.SITE_URL


def make():
    """The two files, as the build makes them."""
    problems = []
    with tempfile.TemporaryDirectory() as folder:
        build.STAGE = Path(folder) / "stage"
        build.STAGE.mkdir()
        parts = build.stage(problems)
        site = Path(folder) / "site"
        site.mkdir()
        texts = build.write_llms(parts, site, problems)
        written = {name: (site / name).read_text(encoding="utf-8") for name in texts}
    return written, problems


os.environ.pop("DOCS_FILMS_PREVIEW", None)
texts, problems = make()
index, full = texts["llms.txt"], texts["llms-full.txt"]
check("the sources give no problem (dead link, HTML in a page)", problems, [])

# every page of the navigation, counted from the sources and not from the generator
manual = ROOT / "docs/manual/en"
names = {p.relative_to(manual).as_posix() for p in manual.rglob("*.md")} - {"README.md"}
names |= {"index.md", "install.md", "changelog.md", "license.md", "trademarks.md", "whats-new.md", "films.md"}
want = sorted(llms.address(SITE, name) for name in names)
listed = re.findall(r"^- \[[^\]]+\]\(([^)]+)\): ", index, re.M)
check("llms.txt lists every page once, and no other", sorted(listed), want)
check("llms-full.txt has every page once, and no other",
      sorted(re.findall(r"^---\nPage: .+\n(?:Chapter: .+\n)?Address: (\S+)\n---$", full, re.M)), want)
check("both in the same order", listed, re.findall(r"^Address: (\S+)$", full, re.M))
chapters = [line[3:] for line in (manual / "README.md").read_text(encoding="utf-8").splitlines() if line.startswith("## ")]
found = [line[3:] for line in index.splitlines() if line.startswith("## ")]
check("the chapters of the navigation, in its order", [c for c in found if c in chapters], chapters)
texts_of = descriptions.load()
check("each page with its own description",
      [line for name in sorted(names) for line in [f"({llms.address(SITE, name)}): {texts_of[name]}\n"]
       if line not in index], [])
check("title, summary and the link to the whole manual stand at the top",
      index.startswith(f"# edablo documentation\n\n> {build.DESCRIPTION}\n\n")
      and index.index(f"({SITE}llms-full.txt)") < index.index("\n## "), True)
check("the start page tells a visitor about it", f"give it this address, {SITE}llms-full.txt" in full, True)

prose = llms.CODE.sub("CODE", full)
check("no HTML, no picture, no comment", (llms.TAG.findall(prose), "![" in prose), ([], False))
check("every link is a full address",
      [m[1] for m in llms.LINK.findall(prose) if not re.match(r"(https?|mailto):", m[1])], [])
check("the same input gives the same files", make()[0], texts)
os.environ["DOCS_FILMS_PREVIEW"] = "1"
check("a preview build writes the same two files", make()[0], texts)
os.environ.pop("DOCS_FILMS_PREVIEW")

films = build.films.load()
hidden = [name for name, film in films.items() if not (film["youtube"] and film["length"])]
check("a film that is not public is nowhere", [n for n in hidden if f"Film: [{films[n]['title']}]" in full], [])
check("a public film stands with its title and link",
      [n for n, f in films.items() if f["youtube"] and f["length"] and f"watch?v={f['youtube']}" not in full], [])

both = index + full
addresses = []
for text in set(re.findall(r"(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?![\w.]*\d)", both)):
    try:
        if ipaddress.ip_address(text).is_global and not all(int(n) < 10 for n in text.split(".")):
            addresses.append(text)
    except ValueError:
        pass
check("no address of a server", addresses, [])
check("no home folder of a server", re.findall(r"(?<![\w/.-])/home/(?!YOU\b|user\b|me\b|edablo\b|node\b)[a-z][\w-]*/", both), [])
check("no host of ours but the public ones",
      sorted(set(re.findall(r"\b(?:dev|beta|errors|n8n|baserow|files)\.eda\w*\.com\b", both))), [])

# one page through the rules
page = llms.Page("Views", "A", "views/a.md", """# A

Intro <!-- note -->[b](b.md#x), [top](#a), [home](../index.md), [out](https://example.com/p).
![The board](../images/a.png) [![Small](../images/s.png)](b.md)

`[no](link.md)` and `designer-token revoke
<id>`.

    ```
    ![kept](x.png) <br>
    ```

## Second part
[film:one]

[film:two]
""")
film = {"title": "T", "length": "1:00", "youtube": "abcdefghijk", "chapter": "views/a.md",
        "section": "second-part", "playlist": "P"}
problems = []
out = llms.clean(page, "https://d.example/", {"index.md", "views/a.md", "views/b.md"}, {"one": film}, problems)
line = "Film: [T](https://www.youtube.com/watch?v=abcdefghijk) (1:00)"
check("links, pictures, code and films of a page", out, f"""# A

Intro [b](https://d.example/views/b.html#x), [top](https://d.example/views/a.html#a), [home](https://d.example/), [out](https://example.com/p).
(Picture: The board) [(Picture: Small)](https://d.example/views/b.html)

`[no](link.md)` and `designer-token revoke
<id>`.

    ```
    ![kept](x.png) <br>
    ```

## Second part

- {line}

{line}""")
check("nothing to report on it", problems, [])
problems = []
llms.clean(page._replace(markdown="[gone](gone.md) <div>x</div>"), "https://d.example/", {"views/a.md"}, {}, problems)
check("a link to a page that is not there and HTML are reported", len(problems), 3)

with tempfile.TemporaryDirectory() as folder:
    Path(folder, "index.html").write_text('<h1 id="top">x</h1>', encoding="utf-8")
    check("an address or heading the site does not have is found",
          llms.broken_links("[a](https://d.example/#top) https://d.example/. (https://d.example/#no) "
                            "https://d.example/gone.html", "https://d.example/", Path(folder)),
          ["https://d.example/#no", "https://d.example/gone.html"])

sys.exit(1 if failed else 0)
