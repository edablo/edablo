# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2632 -- the automations of a company, for a snapshot and for "My copy".

    automations/index.json          the list: id, name, on/off state as information, file
    automations/<id>-<name>.json    one automation: the draft, the published version where
                                    Baserow lets us read it, and what was left out

READ the way the editor reads them (the same API answers), from the company's OWN automation
application and no other. The steps are numbered in the order they hang on each other; the
upload (copy_automations_import) walks the same order, so "step 6" means the same in the
package, in the manifest and in the report.

WHAT CAN BE RECOGNISED AS SECRET IS NOT STORED, not in the snapshot either. clean_service()
runs before a step is written anywhere (copy_secrets.py knows the shapes, and its limits):
  * the address of an HTTP trigger (it works like a password)                    always out
  * a header of an HTTP request: its value stays only for the few names in KEEP_HEADERS;
    an allowlist, because a header named X-Whatever can carry a token
  * query and form fields: the value goes when the name says key / token / password ...
    or when a fixed value looks like a key
  * an address with user:password@ or a webhook address (T2436: it works like a password)
    is emptied; an address with a key in its path or query loses that part (T2636)
  * the body and every other text, the label too: values under such names, "Bearer ...",
    known kinds of keys, long random text, addresses as above
  * integration_id, service ids, schema and sample data: never copied. The mail account
    of an SMTP step and the provider key of an AI step live in Baserow's integration,
    which is not read at all.
Each thing left out is LISTED (automation, step, setting), never with its value.
again() cleans a file a second time when the package is written.
"""
from __future__ import annotations

import json
import re

from .automation_retry import shown
from .copy_secrets import SECRET_NAME, clean_address, clean_formula, clean_text, fixed_texts, looks_like_key

FORMAT = 1
MAX_STEPS = 200
KEEP_HEADERS = frozenset(("content-type", "accept", "accept-language", "user-agent", "cache-control"))
EMAIL_PATH = "/api/automations/email"
MAIL_KEY = "key of the mail step"
_DERIVED = ("id", "integration_id", "schema", "context_data", "context_data_schema", "sample_data")
_FILE = re.compile(r"automations/(\d{1,12})-[a-z0-9-]{0,60}\.json")


def _text(v):
    return str((v.get("formula") if isinstance(v, dict) else v) or "")


def _with(v, text):
    return {**v, "formula": text} if isinstance(v, dict) else text


def _pairs(items, what, left):
    """Query and form fields: [{key, value}]."""
    out = []
    for it in items if isinstance(items, list) else []:
        if not isinstance(it, dict):
            continue
        name, value = str(it.get("key") or ""), it.get("value")
        texts = fixed_texts(value)
        if _text(value).strip() and (SECRET_NAME.search(name) or (len(texts) == 1 and looks_like_key(texts[0]))
                                     or clean_formula(value)[1]):
            left.append("%s %s" % (what, name[:60]))
            value = _with(value, "")
        out.append({**it, "value": value})
    return out


def _address(value, left):
    value, dirty = clean_address(value)
    if dirty:
        left.append("address")
    return value


def is_mail_step(service):
    """The "Send email (edablo)" step: an HTTP request to the panel's own mail route."""
    from .automation_url_guard import url_prefix
    start, whole = url_prefix((service or {}).get("url"))
    return whole and start.split("?")[0].rstrip("/").endswith(EMAIL_PATH) and any(
        isinstance(h, dict) and str(h.get("key") or "").lower() == "x-automation-key" for h in service.get("headers") or [])


def _deep(o, name, left):
    """Any other text of a step: only what looks like a credential goes."""
    if isinstance(o, dict) and isinstance(o.get("formula"), str):
        out, dirty = clean_formula(o)
        if dirty:
            left.append(name)
        return out
    if isinstance(o, dict):
        return {k: _deep(v, name, left) for k, v in o.items()}
    if isinstance(o, list):
        return [_deep(v, name, left) for v in o]
    if isinstance(o, str):
        out = clean_text(o)
        if out != o:
            left.append(name)
        return out
    return o


def clean_service(service):
    """(the settings of a step without anything secret or derived, [settings left out])."""
    left, out = [], {}
    if not isinstance(service, dict):
        return {}, left
    for k, v in service.items():
        if k in _DERIVED:
            continue
        if k == "uid":
            left.append("trigger address")
        elif k == "headers":
            out[k] = []
            for h in v if isinstance(v, list) else []:
                if not isinstance(h, dict):
                    continue
                name = str(h.get("key") or "")
                if name.lower() not in KEEP_HEADERS and _text(h.get("value")).strip():
                    left.append("header %s" % name[:60])
                    h = {**h, "value": _with(h.get("value"), "")}
                elif name.lower() in KEEP_HEADERS:
                    h = {**h, "value": _deep(h.get("value"), "header %s" % name[:60], left)}
                out[k].append({x: y for x, y in h.items() if x != "id"})
        elif k == "query_params":
            out[k] = _pairs(v, "query", left)
        elif k == "form_data":
            out[k] = _pairs(v, "form field", left)
        elif k == "url":
            out[k] = _address(v, left)
        else:
            out[k] = _deep(v, "body" if k == "body_content" else k, left)
    return out, sorted(set(left), key=left.index)


def order(graph, known):
    """Step ids in the order they hang on each other: a step, what is inside it, what
    comes after it. Each id once; ids the graph does not hang anywhere are left out."""
    out, seen = [], set()
    if not isinstance(graph, dict):
        return out
    todo = [graph.get("0")]
    while todo and len(out) < MAX_STEPS * 4:
        i = todo.pop()
        if isinstance(i, bool) or not isinstance(i, int) or i in seen or i not in known:
            continue
        seen.add(i)
        out.append(i)
        info = graph.get(str(i))
        info = info if isinstance(info, dict) else {}
        later = []
        for part in ("children", "next"):
            for ids in (info.get(part) or {}).values() if isinstance(info.get(part), dict) else []:
                later += [x for x in ids] if isinstance(ids, list) else []
        todo += reversed(later)
    return out


def clean_version(nodes, graph):
    """One version of an automation -> ({"graph", "steps"}, [{"step", "kind", "setting"}])."""
    by_id = {n["id"]: n for n in nodes if isinstance(n, dict) and isinstance(n.get("id"), int)}
    steps, left = [], []
    for n, i in enumerate(order(graph, by_id), 1):
        node = by_id[i]
        service, gone = clean_service(node.get("service"))
        label = _deep(str(node.get("label") or ""), "label", gone)
        step = {"n": n, "id": i, "type": node.get("type"), "label": label, "service": service}
        if node.get("type") == "http_request" and (node.get("edablo") == "email" or is_mail_step(node.get("service"))):
            step["edablo"] = "email"            # its address and key belong to the old installation
            service.pop("url", None)
            service.pop("headers", None)
            gone = [MAIL_KEY] + [g for g in gone if not g.startswith(("header", "address"))]
        retry = shown(node)
        if retry and retry["times"]:   # T2733
            if retry["answers"] == "custom":
                gone = gone + ["retry"]
            step["retry"] = {"times": retry["times"], "answers": "none" if retry["answers"] == "custom" else retry["answers"]}
        steps.append(step)
        left += [{"step": n, "kind": str(node.get("type"))[:60], "setting": g} for g in gone]
    return {"graph": graph if isinstance(graph, dict) else {}, "steps": steps}, left


def _shape(version):
    """A version without its numbers of steps, to tell whether two are the same."""
    text = json.dumps([[s["type"], s["label"], s["service"], s.get("retry")] for s in version["steps"]], sort_keys=True)
    for n, s in enumerate(version["steps"], 1):
        text = re.sub(r"(previous_node|current_iteration)\.%d\b" % s["id"], r"\1.#%d" % n, text)
    return re.sub(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", "#", text)


class Unreadable(RuntimeError):
    """One automation could not be read; the text names it, for the owner."""


def _slug(name):
    from .copy_package import _slug as slug
    return slug(name).lower()[:40]


def one(br, wf_id, published_id=None):
    """(the document of one automation, its entry in the index)."""
    wf = br("/api/automation/workflows/%d/" % wf_id)
    draft, left = clean_version(br("/api/automation/workflow/%d/nodes/" % wf_id), wf.get("graph"))
    name = clean_text(str(wf.get("name") or ""))
    doc = {"format": FORMAT, "id": wf_id, "name": name, "state": wf.get("state") or "draft",
           "published_on": wf.get("published_on"), "draft": draft, "published": None, "published_note": "never published"}
    if wf.get("published_on"):
        doc["published_note"] = "not read"
        if published_id:
            try:
                copy = br("/api/automation/workflows/%d/" % published_id)
                doc["published"], more = clean_version(br("/api/automation/workflow/%d/nodes/" % published_id), copy.get("graph"))
                same = _shape(doc["published"]) == _shape(draft)
                doc["published_note"] = "same as the draft" if same else "differs from the draft"
                left += [x for x in more if x not in left]
            except Exception as e:  # noqa: BLE001 -- said in the file; the draft is still a whole automation
                from .observability.swallow import swallow
                swallow("copy_automations.published", exc=e, wf_id=wf_id)
                doc["published"] = None
    doc["left_out"] = left
    path = "automations/%d-%s.json" % (wf_id, _slug(doc["name"]))
    return path, doc, {"id": wf_id, "name": doc["name"], "state": doc["state"], "file": path, "steps": len(draft["steps"]),
                       "published": doc["published_note"], "left_out": left}


def collect(br, app, published=None):
    """Yield (path, bytes) for the automations of ONE application (None: the company has
    none). Anything that cannot be read raises: a list that is short without saying so
    would be worse than no list."""
    flows = [w for w in (app or {}).get("workflows") or [] if isinstance(w, dict) and isinstance(w.get("id"), int)]
    copies = published([w["id"] for w in flows]) if flows and published else {}
    index = []
    for w in sorted(flows, key=lambda w: w["id"]):
        try:
            path, doc, entry = one(br, w["id"], copies.get(w["id"]))
        except Exception as e:  # noqa: BLE001 -- raised again, with the name the owner needs
            raise Unreadable("“%s” (number %d)" % (clean_text(str(w.get("name") or ""))[:80] or "Automation", w["id"])) from e
        index.append(entry)
        yield path, _dump(doc)
    yield "automations/index.json", _dump({"format": FORMAT, "included": True, "automations": index})


def of_company(tenant_id):
    """collect() for a company, found the read-only way (the application is never created).

    The version Baserow RUNS is not read: it is a copy in an application outside every
    workspace, and Baserow's API answers 401 PERMISSION_DENIED for it (measured 2026-12-26
    on beta, with the admin login). So the copy holds what the editor shows, and says
    "not read" for an automation that was published. one() still reads it when a caller
    can name a readable copy."""
    from .automation_deps import _find_automation_app
    from .baserow_admin import _br_j
    return collect(_br_j, _find_automation_app(tenant_id))


def _dump(doc):
    return json.dumps(doc, ensure_ascii=False, indent=1).encode("utf-8")


def again(path, content):
    """The bytes that go into the package: an automation file is cleaned once more, so a
    file written by an older build cannot carry a secret out."""
    if not _FILE.fullmatch(path):
        return content
    try:
        doc = json.loads(content)
        left = []
        for v in ("draft", "published"):
            if isinstance(doc.get(v), dict):
                nodes = [{**s, "service": s.get("service")} for s in doc[v].get("steps") or [] if isinstance(s, dict)]
                doc[v], more = clean_version(nodes, doc[v].get("graph"))
                left += [x for x in more if x not in left]
        known = [x for x in doc.get("left_out") or [] if isinstance(x, dict)]
        doc["left_out"] = known + [x for x in left if x not in known and x["setting"] != MAIL_KEY]
        return _dump(doc)
    except (ValueError, TypeError, KeyError, AttributeError):
        return b"{}"


def manifest_part(index, files=None):
    """What manifest.json says. `index` None: the snapshot was made before automations were
    saved with it. `files` {path: bytes as written}: what was left out is read from them."""
    if not isinstance(index, dict) or not index.get("included"):
        return {"included": False, "count": 0, "left_out": [], "list": []}
    items = [a for a in index.get("automations") or [] if isinstance(a, dict)]
    left = []
    for a in items:
        mine = a.get("left_out") or []
        if files and a.get("file") in files:
            mine = json.loads(files[a["file"]]).get("left_out") or []
        left += [{"automation": a.get("name"), **x} for x in mine]
    return {"included": True, "count": len(items), "left_out": left,
            "list": [{k: a.get(k) for k in ("id", "name", "state", "file", "steps", "published")} for a in items]}


__all__ = ["FORMAT", "MAX_STEPS", "Unreadable", "clean_service", "clean_version", "collect", "of_company", "again", "manifest_part", "order"]
