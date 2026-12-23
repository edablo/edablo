#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2529 -- every page of the documentation site has its own description (docs_site/descriptions.json),
and the build (docs_site/build.py) reports a page without one and a description without a page."""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "docs_site"))
import descriptions  # noqa: E402  docs_site/descriptions.py

failed = 0


def check(what, got, want):
    global failed
    ok = got == want
    failed += not ok
    print(f"{'PASS' if ok else 'FAIL'}  {what}" + ("" if ok else f": {got!r} (expected {want!r})"))


# the pages of the site: every chapter of the manual, and what build.py adds from elsewhere
manual = ROOT / "docs/manual/en"
pages = {p.relative_to(manual).as_posix() for p in manual.rglob("*.md")} - {"README.md"}
pages |= {"index.md", "install.md", "changelog.md", "license.md", "trademarks.md", "whats-new.md", "films.md"}
check("every page has its own short description, and no description is left over",
      descriptions.problems(descriptions.load(), pages), [])

check("a page without a description is reported",
      descriptions.problems({"a.md": "About a."}, {"a.md", "b.md"}),
      ["descriptions.json: no description for the page b.md"])
check("a description without a page is reported",
      descriptions.problems({"a.md": "About a.", "gone.md": "About it."}, {"a.md"}),
      ["descriptions.json: a description without a page: gone.md"])
check("a page that is not in every build may be missing",
      descriptions.problems({"films.md": "Films."}, set(), optional={"films.md"}), [])
check("two pages with one text are reported",
      descriptions.problems({"a.md": "Same.", "b.md": "Same."}, {"a.md", "b.md"}),
      ["descriptions.json: b.md: the same text as a.md"])
check("a text that is too long or empty is reported",
      descriptions.problems({"a.md": "x" * 156, "b.md": " "}, {"a.md", "b.md"}),
      ["descriptions.json: a.md: 156 characters, at most 155", "descriptions.json: b.md: empty"])

with tempfile.TemporaryDirectory() as folder:
    twice = os.path.join(folder, "d.json")
    Path(twice).write_text('{"a.md": "One.", "a.md": "Two."}', encoding="utf-8")
    try:
        descriptions.load(twice)
        got = "loaded"
    except ValueError as error:
        got = str(error)
    check("a page written twice is refused", got, "descriptions.json: written twice: a.md")

check("build.py asks before it builds", "problems += check_descriptions(parts)" in
      (ROOT / "docs_site/build.py").read_text(encoding="utf-8"), True)

sys.exit(1 if failed else 0)
