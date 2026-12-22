# SPDX-License-Identifier: AGPL-3.0-or-later
"""The user manual (docs/manual/en) as a knowledge source: chapters, sections, search.

One source for everybody who answers questions about edablo (T2380): the Help button
(router_help.py) and an outside AI assistant (router_docs.py, called by the MCP server).
The manual is product documentation and holds no data of any company.

A CHAPTER is one .md file, named by its path inside docs/manual/en ("views/kanban.md").
A SECTION is the text under one heading; long ones are cut into parts between paragraphs
or table rows, because a search result has to be small enough to put into a prompt.
Search is BM25 over words, with the chapter title and the heading counting more than the
text. No index file and no service: the manual is about a hundred short files.
"""
import math
import os
import posixpath
import re
import threading
from collections import Counter
from pathlib import Path

MANUAL_DIR = Path(__file__).resolve().parent.parent / "docs" / "manual" / "en"
REPO_PREFIX = "docs/manual/en/"     # how the help registry of the frontend names a chapter
_CONTENTS = "README.md"

PART_CHARS = 2600                   # longest text of one search result (a single row may exceed it)
_HEADING_WEIGHT = 4                 # a word in the title or heading counts like this many in the text
_K1, _B = 1.4, 0.6                  # BM25

_FENCE = re.compile(r"^\s*```")
_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
_COMMENT = re.compile(r"<!--.*?-->\n?", re.S)
_LABEL = r"\[((?:[^\[\]]|\[[^\]]*\])*)\]"          # a label may hold brackets: "Paid [EUR]"
_IMAGE = re.compile("!" + _LABEL + r"\([^)]*\)")
_LINK = re.compile("(?<!!)" + _LABEL + r"\(([^)\s]+)\)")
_ENTRY = re.compile(r"^- \[([^\]]+)\]\(([^)#]+\.md)\)")
_WORD = re.compile(r"\w+")
_STOP = frozenset("""a an and are as at be but by can do does for from has have how i if in into is it
its me my no not of on one or our so that the their them then there these they this to was we what when
where which who why will with you your""".split())


def _stem(word):
    """Just enough to make "filters", "filtered" and "filtering" meet."""
    for end in ("ing", "ies", "ed", "es", "s"):
        if word.endswith(end) and len(word) - len(end) >= 3 and not word.endswith("ss"):
            word = word[:-len(end)] + ("y" if end == "ies" else "")
            break
    return word[:-1] if len(word) > 3 and word.endswith("e") else word


def words(text):
    return [_stem(w) for w in _WORD.findall(text.lower()) if w not in _STOP]


def anchor(heading):
    """GitHub's heading anchor, the same as docs_site/hooks.py makes for the website."""
    return re.sub(r"[^\w\s-]", "", heading.strip().lower()).replace(" ", "-")


def plain(text):
    """Markdown links reduced to their text."""
    return _LINK.sub(r"\1", text)


def _clean(md, path):
    """The chapter without pictures and notes for our tests; links name chapters from the
    root of the manual. A link that leaves the manual keeps only its text."""
    def link(match):
        label, href = match.groups()
        if re.match(r"https?:|#", href):
            return match.group(0)
        target, _, hash_ = href.partition("#")
        target = posixpath.normpath(posixpath.join(posixpath.dirname(path), target))
        if target.startswith("..") or not target.endswith(".md"):
            return label
        return "[%s](%s%s)" % (label, target, "#" + hash_ if hash_ else "")

    out, fenced = [], False
    for line in _COMMENT.sub("", md).split("\n"):
        if _FENCE.match(line):
            fenced = not fenced
        elif not fenced:
            had_image = _IMAGE.search(line)
            line = _LINK.sub(link, _IMAGE.sub("", line))
            if had_image and not line.strip():
                continue
        out.append(line)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip() + "\n"


def _parts(text):
    """`text` in pieces of about PART_CHARS. Cuts fall between paragraphs or table rows;
    a table that is cut repeats its two header lines."""
    if len(text) <= PART_CHARS:
        return [text]
    parts, current, size, header, fenced = [], [], 0, [], False
    for line in text.split("\n"):
        row = line.startswith("|") and not fenced
        if _FENCE.match(line):
            fenced = not fenced
        if not row:
            header = []
        boundary = not fenced and (row and len(header) == 2 or not line.strip())
        if boundary and size + len(line) > PART_CHARS:
            parts.append("\n".join(current).strip())
            current = list(header)
            size = sum(len(h) + 1 for h in current)
        if row and len(header) < 2:
            header.append(line)
        current.append(line)
        size += len(line) + 1
    parts.append("\n".join(current).strip())
    return [p for p in parts if p]


def _sections(path, title, content):
    """[{path, title, section, anchor, text}] for one cleaned chapter."""
    blocks, trail, lines, fenced = [], [], [], False

    def flush():
        body = "\n".join(lines).strip()
        if body:
            name = " > ".join(h for _, h in trail)
            blocks.append((name, anchor(trail[-1][1]) if trail else "", body))
        lines.clear()

    for line in content.split("\n"):
        if _FENCE.match(line):
            fenced = not fenced
        match = None if fenced else _HEADING.match(line)
        if not match:
            lines.append(line)
            continue
        flush()
        level, heading = len(match.group(1)), re.sub(r"[*`]", "", plain(match.group(2)))
        trail[:] = [t for t in trail if t[0] < level]
        if level > 1:
            trail.append((level, heading))
    flush()
    return [{"path": path, "title": title, "section": name, "anchor": hash_, "text": part}
            for name, hash_, body in blocks for part in _parts(body)]


class _Manual:
    def __init__(self, files):
        order = []                                  # [(part of the contents, path)]
        part = ""
        for line in files.get(_CONTENTS, "").split("\n"):
            if line.startswith("## "):
                part = line[3:].strip()
            entry = _ENTRY.match(line)
            if entry and entry.group(2) in files:
                order.append((part, entry.group(2)))
        listed = {p for _, p in order}
        order += [("", p) for p in sorted(files) if p not in listed and p != _CONTENTS]

        self.pages, self.sections = {}, []
        for part, path in order:
            content = _clean(files[path], path)
            match = re.search(r"^#\s+(.+)$", content, re.M)
            title = match.group(1).strip() if match else path[:-3]
            self.pages[path] = {"path": path, "title": title, "part": part, "content": content}
            self.sections += _sections(path, title, content)

        self._counts, self._sizes, seen_in = [], [], Counter()
        for s in self.sections:
            count = Counter(words(plain(s["text"])))
            for w in words(s["title"] + " " + s["section"]):
                count[w] += _HEADING_WEIGHT
            self._counts.append(count)
            self._sizes.append(sum(count.values()))
            seen_in.update(count.keys())
        n = len(self.sections)
        self._mean = (sum(self._sizes) / n) if n else 1
        self._idf = {w: math.log(1 + (n - k + 0.5) / (k + 0.5)) for w, k in seen_in.items()}

    def search(self, query, limit):
        wanted = set(words(query))
        scored = []
        for i, count in enumerate(self._counts):
            norm = _K1 * (1 - _B + _B * self._sizes[i] / self._mean)
            score = sum(self._idf[w] * count[w] * (_K1 + 1) / (count[w] + norm)
                        for w in wanted if w in count)
            if score > 0:
                scored.append((score, i))
        scored.sort(key=lambda t: (-t[0], t[1]))
        return [dict(self.sections[i], score=round(score, 2)) for score, i in scored[:limit]]


_lock = threading.Lock()
_loaded = {"signature": None, "manual": _Manual({})}


def _manual():
    """The parsed manual, read again only when a file changed (a deploy)."""
    files = sorted(MANUAL_DIR.rglob("*.md")) if MANUAL_DIR.is_dir() else []
    signature = tuple((p.as_posix(), p.stat().st_mtime_ns) for p in files)
    with _lock:
        if signature != _loaded["signature"]:
            _loaded["manual"] = _Manual({p.relative_to(MANUAL_DIR).as_posix():
                                         p.read_text(encoding="utf-8") for p in files})
            _loaded["signature"] = signature
        return _loaded["manual"]


def pages():
    """Every chapter in the order of the contents: {path, title, part, content}."""
    return list(_manual().pages.values())


def page(path):
    """One chapter or None. Only a name from the list is ever found, so a path cannot
    lead out of the manual."""
    path = (path or "").lstrip("/")
    if path.startswith(REPO_PREFIX):
        path = path[len(REPO_PREFIX):]
    return _manual().pages.get(path)


def search(query, limit=5):
    """The best sections for `query` (English words), best first."""
    return _manual().search(query or "", limit)


def url(path, anchor_=""):
    """The chapter on the documentation website, or "" when this installation names none."""
    base = os.environ.get("EDABLO_DOCS_URL", "").strip().rstrip("/")
    if not base:
        return ""
    return "%s/%s.html%s" % (base, path[:-3], "#" + anchor_ if anchor_ else "")
