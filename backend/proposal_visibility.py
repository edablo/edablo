# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/proposal_visibility.py -- T2562: a proposal SAYS when it changes which roles see a
# page, a tab, a section or a widget. Until now such a menu change read "no changes".
#
# Words only, no gate, and that is a decision: these settings live in the DRAFT, and what a
# role sees changes when a person publishes -- an assistant's connection cannot publish.
# Access to tables and fields has no draft, so it waits for a click of its own
# (proposal_access.py, proposal_field_access.py).
#
# A node is any object with an id. What it lets in = its own list and those of everything
# around it, so a widget moved out of a limited section is noticed too.
from .roles_pool import ROLE_POOL

_ALL = frozenset(ROLE_POOL)


def _dict(x):
    return x if isinstance(x, dict) else {}


def _own(node):
    """The roles the node's own setting lets in (every place such a setting is kept in)."""
    out = _ALL
    for g in (node, node.get("permissions"), node.get("header"), node.get("config"),
              _dict(node.get("shared")).get("permissions")):
        g = _dict(g)
        if g.get("ownerOnly"):
            out &= {"owner"}
        who = g.get("visibleTo") if isinstance(g.get("visibleTo"), list) else (g.get("roles") if g is node else None)
        if isinstance(who, list) and who:
            out &= {r for r in who if isinstance(r, str)} | {"owner"}
    return out


def _word(node, menu):
    if menu:
        return "Menu section" if isinstance(node.get("subs"), list) else "Page"
    if isinstance(node.get("sections"), list):
        return "Tab"
    if "header" in node or "body" in node:
        return "Section"
    return "Widget" if node.get("type") else "Part"


def _name(node):
    for g in (node, node.get("header"), node.get("shared"), node.get("config")):
        for k in ("label", "name", "title"):
            v = _dict(g).get(k)
            if isinstance(v, str) and v.strip():
                return '"%s"' % v.strip()[:60]
    return "without a title"


def _nodes(cfg, menu):
    """{id: (words, own, effective, parent id)}, outermost first."""
    out = {}

    def walk(x, around, parent, depth):
        if depth > 60:
            return
        if isinstance(x, list):
            for v in x:
                walk(v, around, parent, depth + 1)
        elif isinstance(x, dict):
            nid = x.get("id") or x.get("i")
            if isinstance(nid, (str, int)) and not isinstance(nid, bool):
                key, k = str(nid), 2
                while key in out:
                    key, k = "%s#%d" % (nid, k), k + 1
                own = _own(x)
                around = around & own
                out[key] = ("%s %s" % (_word(x, menu), _name(x)), own, around, parent)
                parent = key
            for v in x.values():
                if isinstance(v, (dict, list)):
                    walk(v, around, parent, depth + 1)

    walk(cfg, _ALL, None, 0)
    return out


def changes(kind, before, after, labels):
    """Sentences. `labels` = {role id: name} of the roles in use, in their order."""
    menu = kind == "sidebar.save"
    old, new = _nodes(before or {}, menu), _nodes(after or {}, menu)

    def who(roles):
        if all(r in roles for r in labels):
            return "every role"
        return ", ".join(n for r, n in labels.items() if r in roles and r != "owner") or "only the owner"

    out = []
    for key, (words, own, eff, parent) in new.items():
        if key not in old:
            if own != _ALL:
                out.append("%s is only for: %s" % (words, who(eff)))
            continue
        _w, own0, eff0, parent0 = old[key]
        if eff == eff0 or (own == own0 and parent == parent0):
            continue
        line = "%s: who sees it: %s (before: %s)" % (words, who(eff), who(eff0))
        come = [n for r, n in labels.items() if r in eff - eff0]
        if come:
            line += ". NEW after Publish: " + ", ".join(come)
        out.append(line)
    return out[:40]


def add(item, lines):
    """Put the sentences into a described op; "no changes" is not true any more."""
    if not lines:
        return item
    out = dict(item, details=lines + list(item.get("details") or []))   # first: a long list is cut at its end
    for empty in ("no changes", "is saved again with no visible change"):
        if out["text"].endswith(empty):
            out["text"] = out["text"][:-len(empty)] + "who sees it changes"
    return out
