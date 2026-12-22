# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_help.py
# The Help button: an assistant for DESIGNERS and owners, and a guide everybody can read.
# Both use the user manual (docs/manual/en, read through manual.py) and nothing else --
# T2380 retired the separate help/ articles.
#   POST /api/help/ask  { question, history? }
#        -> { answer, sources:[{path, anchor, title, section, url}], model }
#   GET  /api/help/index, /api/help/article   the guide, for any signed-in person
#
# /ask puts only the sections that match the question into the prompt. The manual is in
# English and a question may be in any language, so the model also has a search tool and
# looks again with English words when the first sections do not answer.
# The manual is the only authority on PANEL behavior; general database knowledge may come
# from the model, marked as such. The gate is ai_gate.require_ai("help-ask") and uses the
# REAL role, so View-As never grants Help. Model: HELP_MODEL, key: ANTHROPIC_API_KEY (.env).
import os
import re
from contextlib import contextmanager

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from . import manual
from .ai_gate import require_ai                # T1753 S4: the one AI permission gate
from .ai_settings import MODEL_SONNET
from .anthropic_client import cached_system, call_tools
from .deps import get_current_user
from .limits import RateLimiter, StreamSlots, caller_key

router = APIRouter(prefix="/api/help", tags=["help"])

_DEFAULT_MODEL = MODEL_SONNET
# T1753 S7 -- prompt version; bump it when the prompt text changes.
# Why, and what pins it: backend/scripts/test_ai_evals.py, section 1.
HELP_PROMPT_VERSION = 3

_MAX_TOKENS = 1024
_MAX_HISTORY = 12      # cap prior turns echoed back to the model
_FIRST_SECTIONS = 8    # sections sent with the question
_TOOL_SECTIONS = 6     # sections per search the model makes itself
_MAX_SEARCHES = 3      # each round of the loop is a paid request

_SEARCH_TOOL = {
    "name": "search_manual",
    "description": "Search the edablo manual. Returns the best matching sections. The manual is "
                   "in English: search with English words, the way a heading would say it.",
    "input_schema": {
        "type": "object",
        "properties": {"query": {"type": "string", "description": "A few English words, e.g. "
                                                                  "'hide field from role'"}},
        "required": ["query"],
    },
}


def _system_prompt(pages):
    """The part that is the same for every question: the rules and the table of contents."""
    contents = "\n".join("%s -- %s" % (p["path"], p["title"]) for p in pages)
    return (
        "You are the in-panel Help assistant for edablo, a panel where a company keeps its data "
        "in tables and works with it on pages built from widgets.\n"
        "Knowledge policy (two tiers):\n"
        "1. PANEL BEHAVIOR -- the sections of the edablo manual you are given are the ONLY "
        "authority on how edablo works: features, gestures, button labels, settings, limits, "
        "shortcuts. Never contradict them and never invent or guess panel behavior they do not "
        "state. Each question comes with the sections a word search found. The manual is in "
        "English, so for a question in another language that search finds little. When the "
        "sections do not answer the question, call search_manual with English words before you "
        "answer. If the manual still does not cover it, say plainly that the manual does not "
        "cover it and name the closest chapter if one is relevant.\n"
        "2. GENERAL BACKGROUND -- for generic concepts the manual does not explain (what a median "
        "or a relational database is), you MAY answer from general knowledge, but clearly mark "
        "those parts as general background (e.g. 'General background:') and never present a guess "
        "about edablo as fact.\n"
        "Keep answers short, concrete and task-oriented. Answer in the user's language; name "
        "controls exactly as the manual does, whatever the language of the answer.\n\n"
        "After your answer, output one final line beginning with 'SOURCES:' followed by a "
        "comma-separated list of the ids of the sections you relied on "
        "(e.g. SOURCES: daily/search.md#keyboard-shortcuts). List only sections you were given "
        "and used. If none apply, output exactly 'SOURCES:' with nothing after it.\n\n"
        "=== CHAPTERS OF THE MANUAL ===\n" + contents
    )


def _source_id(section):
    return section["path"] + ("#" + section["anchor"] if section["anchor"] else "")


def _as_prompt(sections):
    if not sections:
        return "No section of the manual matches these words."
    return "\n\n".join(
        "===SECTION id=%s chapter=%s heading=%s===\n%s"
        % (_source_id(s), s["title"], s["section"] or s["title"], manual.plain(s["text"]))
        for s in sections)


MAX_QUESTION, MAX_HISTORY_CHARS = 2000, 8000


class AskRequest(BaseModel):
    question: str
    history: list = []  # optional [{role:'user'|'assistant', content:str}, ...]


def _parse_sources(text, given):
    """Split the trailing SOURCES: line off the answer. Only a section the model was really
    given (`given`: id -> section) becomes a source, so a made-up name is never shown."""
    m = re.search(r"(?im)^[ \t]*SOURCES:[ \t]*(.*)$", text)
    if not m:
        return text.strip(), []
    sources = []
    for name in dict.fromkeys(s.strip() for s in m.group(1).split(",")):
        s = given.get(name)
        if s:
            sources.append({"path": s["path"], "anchor": s["anchor"], "title": s["title"],
                            "section": s["section"], "url": manual.url(s["path"], s["anchor"])})
    return text[:m.start()].strip(), sources


def _turns(history):
    out = []
    for turn in (history or [])[-_MAX_HISTORY:]:
        if not isinstance(turn, dict):
            continue
        role = turn.get("role")
        content = (turn.get("content") or "").strip()
        if role in ("user", "assistant") and content:
            if out and out[-1]["role"] == role:   # T2430: the API wants strict alternation
                out[-1]["content"] += "\n\n" + content
            else:
                out.append({"role": role, "content": content})
    while out and out[0]["role"] != "user":    # a conversation starts with the user ...
        out.pop(0)
    if out and out[-1]["role"] == "user":      # ... and the new question follows an ANSWER
        out.pop()
    return out


# T2461: the daily limit is checked before the model call and counted after it, so
# questions sent at the same moment all passed the check. One answer at a time per
# person (the Help panel sends one) makes the check see the question before it; the
# company slots bound the overspend of a company budget, as in router_ai_chat.
ASK_USER_SLOTS = StreamSlots("help answers per person", 1)
ASK_TENANT_SLOTS = StreamSlots("help answers per company", 6)
_ask_rate = RateLimiter("help questions", 10, 60)


@contextmanager
def _one_answer(current):
    """The places one answer takes while it runs, or 429."""
    who = caller_key(current)
    mine = ASK_USER_SLOTS.open(who, "Help is still answering your last question. Wait for it to finish.")
    try:
        theirs = ASK_TENANT_SLOTS.open(current.get("tenant_id") or "",
                                       "Your company already has several answers running. Try again in a moment.")
        try:
            _ask_rate.require(who, "Too many questions. Wait a minute and try again.")
            yield
        finally:
            theirs.release()
    finally:
        mine.release()


@router.post("/ask")
def help_ask(req: AskRequest, current=Depends(get_current_user)):
    with _one_answer(current):      # T2461: the limit is read INSIDE, after the question before it was counted
        # T1753 S4 + T1747 pt. 1 (the maintainer, 2026-09-19): designers and owners, with a per-user
        # daily limit. require_ai also applies the workspace switch and the daily budget.
        require_ai(current, "help-ask")
        return _answer(req, current)


def _answer(req, current):
    q = (req.question or "").strip()
    if not q:
        raise HTTPException(status_code=400, detail="Empty question")
    # T2410: a question is a sentence, not a document. 2,000 characters is ~10x a long
    # real one; a refusal names the limit instead of cutting the text.
    if len(q) > MAX_QUESTION:
        raise HTTPException(status_code=413, detail=f"The question is too long (limit {MAX_QUESTION} characters).")
    # Only the turns the model will see are measured (the panel sends the whole chat).
    if not isinstance(req.history, list) or any(
            len(str(h.get("content", "") if isinstance(h, dict) else h)) > MAX_HISTORY_CHARS
            for h in req.history[-_MAX_HISTORY:]):
        raise HTTPException(status_code=413, detail="The conversation is too long. Start a new question.")
    pages = manual.pages()
    if not pages:
        raise HTTPException(status_code=503, detail="The manual is missing on this server")
    model = os.environ.get("HELP_MODEL", _DEFAULT_MODEL)

    given, searches = {}, []

    def find(query, limit):
        found = manual.search(query, limit)
        for s in found:
            given.setdefault(_source_id(s), s)
        return _as_prompt(found)

    def search_manual(args):
        searches.append(args)
        if len(searches) > _MAX_SEARCHES:
            return "No more searches for this question. Answer from the sections you have."
        return find(str((args or {}).get("query") or ""), _TOOL_SECTIONS)

    turns = _turns(req.history)
    # "And how do I undo that?" names nothing by itself: the question before it does.
    before = next((t["content"] for t in reversed(turns) if t["role"] == "user"), "")
    sections = find(q, _FIRST_SECTIONS)
    if before:
        sections += "\n\n" + find(before + " " + q, _TOOL_SECTIONS)
    messages = turns + [{"role": "user", "content":
                         "Sections of the manual found for this question:\n\n" + sections
                         + "\n\n=== QUESTION ===\n" + q}]

    # T1753 S6: the rules and the contents repeat on every question, so they carry the cache
    # breakpoint. 1h because a Help session is a person reading and asking again, not a burst.
    result = call_tools(
        model, cached_system(_system_prompt(pages), ttl="1h"), messages,
        [_SEARCH_TOOL], {"search_manual": search_manual},
        max_tokens=_MAX_TOKENS, timeout=45, service="Help", max_rounds=_MAX_SEARCHES + 2,
        missing_key_detail="Help assistant not configured (ANTHROPIC_API_KEY missing)",
        feature="help-ask", current=current,        # T1753 S3
    )
    answer, sources = _parse_sources(result["text"], given)
    if not answer:
        raise HTTPException(status_code=502, detail="Help did not find an answer. Please ask in other words.")
    return {"answer": answer, "sources": sources, "model": model}


# --- the guide: the manual, readable by any signed-in user ------------------
# It costs nothing per reading and holds no company data, so it is not gated
# (T1747 pt. 1, the maintainer 2026-09-19: reading the guide is for EVERY role).
# T1884: the list shows the excerpt as TEXT, so the inline marks are stripped here, once.
_MD_MARKS = re.compile(r"(\*\*|__|\*|`)")
_MD_LEAD = re.compile(r"^\s*(?:[-*+]\s+|\d+\.\s+|>\s*|#+\s+)")


def _plain(s):
    """Per LINE, so a search snippet spanning a heading or a list item loses its
    leading marks too; lines are then joined with a space."""
    lines = (_MD_MARKS.sub("", _MD_LEAD.sub("", ln)).replace("|", " ").strip()
             for ln in manual.plain(s or "").split("\n"))
    return " ".join(ln for ln in lines if ln)


def _first_sentence(content):
    return next((t for t in (ln.strip() for ln in content.split("\n"))
                 if t and t[0] not in "#|"), "")


@router.get("/index")
def help_index(q: str = "", current=Depends(get_current_user)):
    """The chapters in the order of the contents; with `q`, the ones whose TEXT holds it.

    A search in titles alone answers "did you already know what this chapter is called",
    which is the one thing a reader who needs help does not know. The exact text comes first
    because it also works while a word is still being typed; words that stand nowhere side by
    side ("hide field role") fall back to the ranked search."""
    needle = (q or "").strip().lower()
    rows = []
    for p in manual.pages():
        content, i = manual.plain(p["content"]), -1
        if needle:
            i = content.lower().find(needle)
            if i < 0 and needle not in p["title"].lower():
                continue
        snippet = (content[max(0, i - 60):i + len(needle) + 90] if i >= 0
                   else _first_sentence(content))
        rows.append((p, snippet))
    if needle and not rows:
        best = {}
        for s in manual.search(needle, 20):
            best.setdefault(s["path"], s)
        rows = [(manual.page(path), s["text"]) for path, s in best.items()]
    return {"articles": [{"path": p["path"], "title": p["title"], "section": p["part"],
                          "excerpt": _plain(snippet)[:220]} for p, snippet in rows]}


@router.get("/article")
def help_article(path: str, current=Depends(get_current_user)):
    """One chapter as markdown. `path` as /index gives it, or as the frontend's help
    registry writes it (docs/manual/en/...)."""
    found = manual.page(path)
    if not found:
        raise HTTPException(status_code=404, detail="Article not found")
    return {"path": found["path"], "title": found["title"], "content": found["content"],
            "url": manual.url(found["path"])}
