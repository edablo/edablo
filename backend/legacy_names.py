# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2568: the program is edablo; requests made under its earlier header names still work.

Browser tabs opened before an update, an MCP server of an earlier version and our own
connectors send the old names. They are renamed here, once, before anything reads a header,
so the rest of the code knows one name only.
"""
OLD, NEW = b"x-edablo-", b"x-edablo-"


class OldHeaderNames:
    """ASGI middleware; add it LAST, so that it runs first. A new name that is present wins."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        headers = scope.get("headers") or []
        if scope.get("type") in ("http", "websocket") and any(k.startswith(OLD) for k, _ in headers):
            have = {k for k, _ in headers}
            kept = []
            for k, v in headers:
                new = NEW + k[len(OLD):] if k.startswith(OLD) else k
                # Never drop a header that keeps its name: the published copy of this
                # file may have the same word twice (T2568).
                if new != k and new in have:
                    continue
                kept.append((new, v))
            scope = dict(scope, headers=kept)
        await self.app(scope, receive, send)
