# SPDX-License-Identifier: AGPL-3.0-or-later
"""MkDocs hooks and helpers for docs_site/build.py."""
import hashlib
import os
import re

import films as _films

_INLINE_SCRIPT = re.compile(r"<script([^>]*)>(.*?)</script>", re.S)


def slugify(value, separator='-'):
    """GitHub's heading anchors, so that the links written for GitHub keep working."""
    value = re.sub(r"[^\w\s-]", "", value.strip().lower())
    return value.replace(" ", separator)


def _externalize(output, url, config):
    """Move inline scripts into files. The site then works under a Content-Security-Policy
    that allows only `script-src 'self'`, as the panel's own preview does."""
    base = "../" * url.count("/")
    folder = os.path.join(config["site_dir"], "assets", "inline")

    def replace(match):
        attrs, body = match.group(1), match.group(2)
        if "src=" in attrs or "json" in attrs or not body.strip():
            return match.group(0)
        name = hashlib.sha256(body.encode()).hexdigest()[:16] + ".js"
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, name), "w", encoding="utf-8") as handle:
            handle.write(body)
        return f'<script{attrs} src="{base}assets/inline/{name}"></script>'

    return _INLINE_SCRIPT.sub(replace, output)


def on_page_content(html, page, config, files):
    """The films of this chapter (films.json), at its top or under their heading."""
    preview = os.environ.get(_films.PREVIEW) == "1"
    shown = _films.shown(_films.load(), preview)
    base = "../" * page.file.src_uri.count("/")
    for section, names in _films.of_chapter(shown, page.file.src_uri).items():
        html = _films.insert(html, [_films.film_html(shown[name], f"{base}films/{name}.webp", preview)
                                    for name in names], section)
    return html


def on_post_page(output, page, config):
    return _externalize(output, page.url, config)


def on_post_template(output_content, template_name, config):
    if template_name.endswith(".html"):
        return _externalize(output_content, "", config)
    return output_content
