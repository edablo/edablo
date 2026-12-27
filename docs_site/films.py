# SPDX-License-Identifier: AGPL-3.0-or-later
"""The films in the documentation (T2494): one mapping, films.json, says which film stands in which chapter.

    "kanban": {"title": ..., "chapter": "views/kanban.md", "length": "1:43", "youtube": "", "playlist": "Widgets"}

- "section" (optional): the film stands under this heading of a long chapter, not at its top.
- "also" (optional): more chapters the film really shows; it stands at the top of each.
- "first" (optional): 1 to 5, the films for a newcomer, on top of the page "Films" (films_page).
- "youtube" empty: the published site shows nothing. A preview build (DOCS_FILMS_PREVIEW=1) shows
  the picture with the title, the length and "coming soon".
- "youtube" set: the picture is a link to the film. films.js plays it in a large window over the
  page, from youtube-nocookie.com, and only after a click: before that nothing is asked from Google.
  In a preview build a click opens the film on YouTube in a new tab: a player inside a page
  refuses a film that is still private.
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


def film_html(film, picture, preview=False, chapter=""):
    """One film: a link that films.js turns into the player, or a picture that says "coming soon"."""
    title, length = html.escape(film["title"]), html.escape(film["length"])
    image = f'<img src="{html.escape(picture)}" alt="" width="640" height="360" loading="lazy">'
    more = f'<a class="film-chapter" href="{html.escape(chapter)}">Read the chapter</a>' if chapter else ""
    if film["youtube"] and not preview:
        more += (f'<a class="film-chapter" href="https://www.youtube.com/watch?v={film["youtube"]}" target="_blank" '
                 'rel="noopener">Watch on YouTube</a>')
    more = f'<div class="film-links">{more}</div>' if more else ""
    if not film["youtube"]:
        return (f'<div class="film film-soon">{image}<span class="film-text"><b>{title}</b>'
                f'<small>{length} &middot; coming soon</small></span>{more}</div>')
    how, note = ((' target="_blank" rel="noopener"', "opens on YouTube") if preview
                 else (f' data-film="{film["youtube"]}"', "plays from YouTube"))
    return (f'<div class="film"><a href="https://www.youtube.com/watch?v={film["youtube"]}"{how} '
            f'title="{title}">{image}<span class="film-play" aria-hidden="true"></span>'
            f'<span class="film-text"><b>{title}</b><small>{length} &middot; {note}</small></span></a>{more}</div>')


def of_chapter(films, chapter):
    """{heading id, or "" for the top: [names]} of the films that stand in this chapter."""
    places = {}
    for name, film in films.items():
        if film["chapter"] == chapter:
            places.setdefault(film.get("section", ""), []).append(name)
        elif chapter in film.get("also", []):
            places.setdefault("", []).append(name)
    return places


def insert(page_html, blocks, section=""):
    """The films of a chapter stand after its first paragraph, before anything else; the films of
    a section after the first paragraph of that section."""
    if not blocks:
        return page_html
    films = f'<div class="films">{"".join(blocks)}</div>'
    if section:
        heading = re.search(rf'<(h[2-4])\b[^>]*\bid="{re.escape(section)}"', page_html)
        if not heading:
            raise ValueError(f"films.json: no heading #{section}")
        start, close = page_html.find(f"</{heading[1]}>", heading.start()), f"</{heading[1]}>"
    else:
        start, close = page_html.find("</h1>"), "</h1>"
        if start < 0:
            return films + page_html
    end = page_html.find("</p>", start)
    following = re.compile(r"<h[2-4]\b").search(page_html, start)
    if end < 0 or (following and following.start() < end):
        cut = start + len(close)
    else:
        cut = end + len("</p>")
    return page_html[:cut] + films + page_html[cut:]


def place_marked(page_html, films, preview=False, base=""):
    """A paragraph "[film:name]" stands for that film, where the page wants it (What's new).
    A build that does not show the film drops the paragraph; an unknown name stops the build."""
    everything, visible = load(), shown(films, preview)

    def one(match):
        name = match.group(1)
        if name not in everything and name not in films:
            raise ValueError(f"films.json: no film {name}")
        if name not in visible:
            return ""
        return f'<div class="films">{film_html(visible[name], f"{base}films/{name}.webp", preview)}</div>'

    return re.sub(r"<p>\[film:([a-z0-9-]+)\]</p>", one, page_html)


def films_page(films, preview=False):
    """The page "Films": the ones for a newcomer first, then every film by playlist. "" without films."""
    if not films:
        return ""

    def grid(names):
        cards = (film_html(films[name], f"films/{name}.webp", preview, films[name]["chapter"][:-3] + ".html")
                 for name in names)
        return f'<div class="films films-all">{"".join(cards)}</div>\n'

    text = ["# Films\n", "Short films, one to three minutes each. Every film shows one thing on the pages of "
            "Northfield Rentals, a rental company we made up.\n"]
    first = sorted((name for name in films if films[name].get("first")), key=lambda name: films[name]["first"])
    if first:
        text += ["## New here? Start with these\n", grid(first)]
    playlists = {}
    for name, film in films.items():
        playlists.setdefault(film["playlist"], []).append(name)
    for playlist, names in playlists.items():
        text += [f"## {playlist}\n", grid(names)]
    return "\n".join(text)
