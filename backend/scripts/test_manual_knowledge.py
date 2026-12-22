#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2380: the manual is the one knowledge source, and every reader of it works.

  1. search finds the right chapter for ordinary questions (and nothing for nonsense);
  2. every chapter and every section resolves: index -> article, search -> page, links;
  3. a path cannot leave the manual (with a file that really exists as the target);
  4. /ask sends matching sections only, offers the search tool, and shows as a source only
     a section the model was given. The model is a fake: no key, no cost.

Replaces test_help_article_paths (T1747) and test_help_title_excerpt (T1884), whose
subject, the help/ articles, is gone.  Run: python3 backend/scripts/test_manual_knowledge.py
"""
import os
import re
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)

from fastapi import HTTPException                                      # noqa: E402

from backend import manual, router_docs, router_help as rh             # noqa: E402

FAILS = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else "  -- %s" % (detail,)))
    if not cond:
        FAILS.append(name)


# ── 1. search ────────────────────────────────────────────────────────────────
QUESTIONS = {
    "How do I publish changes?": "designer/publishing.md",
    "How do I hide a field from a role?": "administration/permissions.md",
    "How do I import an Excel file?": "database/import.md",
    "create a personal API token": "administration/api-access.md",
    "keyboard shortcuts": "daily/search.md",
    "restore data from a backup": "administration/snapshots.md",
    "How do I set up a kanban board?": "views/kanban.md",
    "two-factor authentication": "administration/account.md",
    "How does the Help button answer questions?": "administration/help.md",
}
for q, want in QUESTIONS.items():
    got = [s["path"] for s in manual.search(q, 5)]
    check("search %r finds %s" % (q, want), want in got, got)
check("search finds nothing for words the manual does not have", manual.search("xyzzy plugh", 5) == [])
check("search on an empty question is empty", manual.search("", 5) == [])
check("a result is small enough for a prompt",
      max(len(s["text"]) for s in manual._manual().sections) < 2 * manual.PART_CHARS)

long_table = "| A | B |\n|---|---|\n" + "".join("| row %d | %s |\n" % (i, "x" * 80) for i in range(90))
parts = manual._parts(long_table)
check("a cut table repeats its header and loses no row",
      len(parts) > 2 and all(p.startswith("| A | B |\n|---|---|\n") for p in parts)
      and sum(p.count("| row ") for p in parts) == 90, len(parts))

# ── 2. every name resolves ───────────────────────────────────────────────────
pages = manual.pages()
on_disk = {p.relative_to(manual.MANUAL_DIR).as_posix() for p in manual.MANUAL_DIR.rglob("*.md")}
check("every chapter on disk is read (%d)" % len(pages),
      {p["path"] for p in pages} == on_disk - {"README.md"} and len(pages) > 100)
check("every chapter stands in a part of the contents", all(p["part"] for p in pages),
      [p["path"] for p in pages if not p["part"]])
listed = rh.help_index("", current={})["articles"]
check("the guide lists every chapter", len(listed) == len(pages))
check("a listed chapter opens under the same title",
      all(rh.help_article(a["path"], current={})["title"] == a["title"] for a in listed))
check("the help registry's way to write a path works too",
      rh.help_article("docs/manual/en/views/kanban.md", current={})["path"] == "views/kanban.md")
check("no picture and no note for the tests is left in a chapter",
      not [p["path"] for p in pages if "<!--" in p["content"] or "](../" in p["content"]
           or ".png)" in p["content"]])


def prose(md):
    return re.sub(r"`[^`\n]*`", "", re.sub(r"^```.*?^```", "", md, flags=re.S | re.M))


dead = [(p["path"], href) for p in pages
        for href in re.findall(r"\]\(([^)\s]+\.md)[^)]*\)", prose(p["content"]))
        if not href.startswith("http") and not manual.page(href)]
check("every link between chapters opens a chapter", not dead, dead[:5])

MARKS = re.compile(r"\*\*|__|`|\]\(|(^|\s)#{1,6}\s")
for q in ("", "token", "filter", "publish", "hide field role"):
    rows = rh.help_index(q, current={})["articles"]
    check("excerpts for %r are text, not markdown (%d rows)" % (q, len(rows)),
          rows and not [a for a in rows if MARKS.search(a["excerpt"])],
          [a["excerpt"] for a in rows if MARKS.search(a["excerpt"])][:2])

# ── 3. only the manual ───────────────────────────────────────────────────────
assert os.path.isfile(os.path.join(ROOT, "INSTRUKCJA.md")) or os.path.isfile(os.path.join(ROOT, "CHANGELOG.md"))
for path in ("../../../CHANGELOG.md", "views/../../../../CHANGELOG.md", "/etc/passwd",
             "docs/manual/en/../../../config.py", "README.md"):
    for name, call in (("help", lambda p: rh.help_article(p, current={})), ("docs", router_docs.docs_page)):
        try:
            call(path)
            status = 200
        except HTTPException as e:
            status = e.status_code
        check("%s: %s is 404" % (name, path), status == 404, status)

# ── the endpoints for an outside assistant ───────────────────────────────────
os.environ.pop("EDABLO_DOCS_URL", None)
found = router_docs.docs_search("publish changes", 3)["results"]
check("/api/docs/search gives the agreed keys", len(found) == 3 and set(found[0]) ==
      {"path", "title", "section", "anchor", "text", "score", "url"}, found and set(found[0]))
check("no documentation website: url is empty", found[0]["url"] == "")
os.environ["EDABLO_DOCS_URL"] = "https://docs.example.com/"
check("with one: url names the page and the heading",
      manual.url("views/kanban.md", "on-the-page") == "https://docs.example.com/views/kanban.html#on-the-page")
os.environ.pop("EDABLO_DOCS_URL")
check("/api/docs/page without a path is the contents", len(router_docs.docs_page("")["pages"]) == len(pages))
check("/api/docs/page gives a chapter", "# " in router_docs.docs_page("views/kanban.md")["content"])

# ── 4. /ask with a fake model ────────────────────────────────────────────────
rh.require_ai = lambda current, feature: None
calls = {}


def fake_tools(model, system, messages, tools, handlers, **kw):
    calls.update(system=system, messages=messages, tools=tools, kw=kw)
    calls["found"] = handlers["search_manual"]({"query": "restore backup"})
    calls["more"] = [handlers["search_manual"]({"query": "roles"}) for _ in range(4)]
    return {"text": "Open **Recovery**.\nSOURCES: administration/snapshots.md#recovery, "
                    "made/up.md#nothing, administration/snapshots.md#recovery"}


rh.call_tools = fake_tools
out = rh.help_ask(rh.AskRequest(question="Jak odzyskać dane?", history=[
    {"role": "user", "content": "How do I publish changes?"},
    {"role": "assistant", "content": "Press Publish."}]), current={})
sent = calls["messages"][-1]["content"]
system = calls["system"][0]["text"]
check("the answer comes without the SOURCES line", out["answer"] == "Open **Recovery**.", out["answer"])
check("a source is a section the model was given, once; a made-up one is dropped",
      [(s["path"], s["anchor"]) for s in out["sources"]] == [("administration/snapshots.md", "recovery")],
      out["sources"])
check("the prompt has the question and the sections of the question before it",
      sent.endswith("Jak odzyskać dane?") and "id=designer/publishing.md" in sent)
total = sum(len(p["content"]) for p in pages)
check("the manual is not pasted: rules and contents %d, sections %d of %d characters"
      % (len(system), len(sent), total), len(system) < 15000 and len(sent) < 40000 < total / 10)
check("the model can search, and its result reaches it", "id=administration/snapshots.md" in calls["found"])
check("searches are limited", calls["more"][-1].startswith("No more searches"))
check("the repeated part is cached", calls["system"][0]["cache_control"]["ttl"] == "1h")

print("\n%d failed" % len(FAILS))
sys.exit(1 if FAILS else 0)
