#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2568: what a reader sees names things as the PUBLISHED code does.

The documentation is built from our own tree; the published tree has some names rewritten.
So a name that the rewriting would change must not stand in anything a reader gets: the
manual and the other sources of the website, PDF and llms files, the pictures' recipes,
the films' scenarios, the installation files and the landing page. Give such a name its
public form in the code itself (old values keep working), then write that one.

The patterns are spelled with [x] so that the rewriting does not rewrite this test.
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

# The owner's name as licensor, publisher and trademark owner: public on purpose.
ALLOWED = ("Edgar Dąbrowski, trading as EDAB Automation", "Built on edablo by EDAB Automation",
           "by EDAB Automation", '"name": "EDAB Automation"')
PRIVATE = re.compile(r"(?i:eda[b](?!lo|le))|Edga[r]|/home/ubunt[u]|57\.12[9]\.")
READ = ("docs/manual", "docs/examples", "docs_site", "selfhosted/README.md", "selfhosted/.env.example",
        "CHANGELOG.md", "site")
# Code that puts words into pictures and films: only the two names a picture showed wrongly.
SHOWN = ("backend/scripts/screenshots/recipes", "backend/scripts/video/scenarios")
OLD_FORM = re.compile(r"eda[b]k_|X-EDA[B]-Secret")
TEXT = {".md", ".json", ".html", ".css", ".js", ".cjs", ".py", ".sh", ".txt", ".yml", ".example", ".xml", ".svg"}
SKIP = ("docs_site/.venv/", "docs_site/_out/", "site/_out/",
        "site/build.py")      # builds the landing page, no part of it

failed = 0


def check(name, ok, detail=""):
    global failed
    failed += not ok
    print(("PASS  " if ok else "FAIL  ") + name + ("" if ok or not detail else f" -- {detail}"))


def private_names(text):
    for allowed in ALLOWED:
        text = text.replace(allowed, "")
    return [(n, m.group(0)) for n, line in enumerate(text.split("\n"), 1) for m in PRIVATE.finditer(line)]


def files():
    for entry in READ:
        path = ROOT / entry
        for f in [path] if path.is_file() else sorted(path.rglob("*")):
            rel = f.relative_to(ROOT).as_posix()
            if f.is_file() and f.suffix in TEXT and not rel.startswith(SKIP):
                yield rel, f.read_text(encoding="utf-8")


def read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


seen = dict(files())
check("the sources are there", "docs/manual/en/administration/connect-n8n.md" in seen and "site/index.html" in seen)
hits = [f"{rel}:{n} {word}" for rel, text in seen.items() for n, word in private_names(text)]
check("no name that the published tree would rewrite", not hits, "; ".join(hits[:20]))
old = [f.name for d in SHOWN for f in sorted((ROOT / d).glob("*.cjs")) if OLD_FORM.search(f.read_text(encoding="utf-8"))]
check("no old key or header in what the pictures and films show", not old, ", ".join(old))
check("a rewritten name is seen", private_names("X-" + "Northwind-Secret, eda" + "bk_x, Edga" + "r") != [])
check("the licensor is allowed", private_names("by EDAB Automation") == [])

# The two names that had two forms: the manual shows what the code really does.
from backend.integrations import SECRET_HEADER, SECRET_HEADERS   # noqa: E402  (standard library only)
check("the manual names the header the panel sends",
      f"Name: `{SECRET_HEADER}`" in read("docs/manual/en/administration/connect-n8n.md")
      and SECRET_HEADER in SECRET_HEADERS)
prefix = re.search(r'token = "([a-z_]+)" \+ secrets', read("backend/router_automation_keys.py")).group(1)
check("the manual shows the start of a new automation key",
      f"`{prefix}...`" in read("docs/manual/en/administration/permissions.md"), prefix)
if (ROOT / "private").is_dir():   # our tree only: workflows set up earlier check the older name
    check("the older header is still sent", "X-EDA" + "B-Secret" in SECRET_HEADERS)

sys.exit(1 if failed else 0)
