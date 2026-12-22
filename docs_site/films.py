# SPDX-License-Identifier: AGPL-3.0-or-later
"""The films in the documentation (T2494): one mapping, films.json, says which film stands in which chapter.

    "kanban": {"title": ..., "chapter": "views/kanban.md", "length": "1:43", "youtube": ""}

- "youtube" empty: the published site shows nothing. A preview build (DOCS_FILMS_PREVIEW=1) shows
  the picture with the title, the length and "coming soon".
- "youtube" set: the picture is a link to the film. films.js plays it in the page, from
  youtube-nocookie.com, and only after a click: before that nothing is asked from Google.
- "length" empty: the film is not recorded yet and is shown nowhere.
Only the standard library: site/build.py uses the same markup for the landing page.
"""
import html
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
PICTURES = os.path.join(HERE, "films")
YOUTUBE_ID = re.compile(r"[A-Za-z0-9_-]{11}")
PREVIEW = "DOCS_FILMS_PREVIEW"


def load(path=os.path.join(HERE, "films.json")):
    with open(path, encoding="utf-8") as handle:
        films = json.load(handle)
    for name, film in films.items():
        if film["youtube"] and not YOUTUBE_ID.fullmatch(film["youtube"]):
            raise ValueError(f"films.json: {name}: {film['youtube']!r} is not a YouTube id (11 characters)")
    return films


def shown(films, preview):
    """The films this build shows, in the order of the file."""
    return {name: film for name, film in films.items() if film["length"] and (film["youtube"] or preview)}


def film_html(film, picture):
    """One film: a link that films.js turns into the player, or a picture that says "coming soon"."""
    title, length = html.escape(film["title"]), html.escape(film["length"])
    image = f'<img src="{html.escape(picture)}" alt="" width="640" height="360" loading="lazy">'
    if not film["youtube"]:
        return (f'<div class="film film-soon">{image}<span class="film-text"><b>{title}</b>'
                f'<small>{length} &middot; coming soon</small></span></div>')
    return (f'<div class="film"><a href="https://www.youtube.com/watch?v={film["youtube"]}" data-film="{film["youtube"]}" '
            f'title="{title}">{image}<span class="film-play" aria-hidden="true"></span>'
            f'<span class="film-text"><b>{title}</b><small>{length} &middot; plays from YouTube</small></span></a></div>')


def insert(page_html, blocks):
    """The films of a chapter stand after its first paragraph, before anything else."""
    if not blocks:
        return page_html
    films = f'<div class="films">{"".join(blocks)}</div>'
    start = page_html.find("</h1>")
    end = page_html.find("</p>", start)
    heading = page_html.find("<h2", start)
    if start < 0:
        return films + page_html
    if end < 0 or -1 < heading < end:
        cut = start + len("</h1>")
    else:
        cut = end + len("</p>")
    return page_html[:cut] + films + page_html[cut:]
