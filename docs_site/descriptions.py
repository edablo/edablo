# SPDX-License-Identifier: AGPL-3.0-or-later
"""One description for every page of the documentation site (T2529), for search engines and link
previews. They are all in descriptions.json: {page of the site: text}; the README of the manual is
"index.md", its other pages keep their path inside docs/manual/en. Say what a page is about, not
details that change. Only the standard library: the test runs without the build's packages.
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
LIMIT = 155   # about what a search result shows


def load(path=os.path.join(HERE, "descriptions.json")):
    def once(pairs):
        names = [name for name, _ in pairs]
        twice = sorted({name for name in names if names.count(name) > 1})
        if twice:
            raise ValueError(f"descriptions.json: written twice: {', '.join(twice)}")
        return dict(pairs)

    with open(path, encoding="utf-8") as handle:
        return json.load(handle, object_pairs_hook=once)


def problems(texts, pages, optional=()):
    """What is wrong between the descriptions and the pages of a build. A page in "optional" is
    not in every build: its description may stand without it."""
    found = [f"descriptions.json: no description for the page {page}" for page in sorted(set(pages) - set(texts))]
    found += [f"descriptions.json: a description without a page: {page}"
              for page in sorted(set(texts) - set(pages) - set(optional))]
    seen = {}
    for page, text in texts.items():
        if not text.strip():
            found.append(f"descriptions.json: {page}: empty")
        elif len(text) > LIMIT:
            found.append(f"descriptions.json: {page}: {len(text)} characters, at most {LIMIT}")
        if text in seen:
            found.append(f"descriptions.json: {page}: the same text as {seen[text]}")
        seen.setdefault(text, page)
    return found
