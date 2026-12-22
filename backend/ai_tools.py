# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/ai_tools.py -- T2106 (AI Builder G1): the AI Builder tool set, defined ONCE.
#
# Two doors lead to the same tools: the MCP connector (the connector repository, its copy of
# ai_tools.json) and the in-panel assistant (this module -> anthropic_client.call_tools).
# The definitions -- name, description PL/EN, JSON Schema of the input -- live in
# ai_tools.json. This module is the PANEL's half: it turns them into the Anthropic
# `tools` list and supplies the server-side executor.
#
# THE INVARIANT (T1754): the assistant has no write path of its own.
#   * read tools call the same functions the /api/ai-builder routes call;
#   * edablo_location (T2124, assistant only) calls router_geo.geo_search/geo_reverse --
#     the geocoder the Location field uses -- as the logged-in user; it stores nothing;
#   * edablo_tables / edablo_search / edablo_record (T2133, "Ask" mode) are the
#     connector's DATA READ tools, executed by ai_data_tools.py through the panel's own
#     row routes (list_tables/list_fields/get_table_data/get_table_record) with the
#     logged-in user's `current` -- reach (T1953), roleAccess (T1100) and the row
#     boundary (T1744) are those routes', not a copy;
#   * edablo_propose ends in router_ai_builder.propose_core -- the very function the
#     POST /proposals route runs -- so validation, the contract, the revision pins and
#     the `proposed` row are identical, with source="assistant";
#   * edablo_apply / edablo_undo are NOT offered to the model (audience: connector
#     only). A human applies from the review screen (T2073). `handlers()` refuses them
#     by name as well, so a tool list that someday drifts cannot open the door alone.
#
# Mirror tests: backend/scripts/test_ai_tools_mirror.py (this file == the connector's
# copy == the tools the connector registers).

import asyncio
import json
import os
import re
import threading

_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ai_tools.json")
AUDIENCES = ("connector", "assistant")
KINDS = ("read", "propose", "apply", "undo")


def load(path=None):
    """The validated definition file. Raises ValueError with the reason, so a bad
    edit fails loudly at import/test time and not in a user's conversation."""
    with open(path or _PATH, encoding="utf-8") as fh:
        data = json.load(fh)
    seen = set()
    for t in data.get("tools") or []:
        n = t.get("name")
        if not n or n in seen:
            raise ValueError("tool name missing or duplicated: %r" % n)
        seen.add(n)
        if t.get("kind") not in KINDS:
            raise ValueError("%s: kind must be one of %s" % (n, ", ".join(KINDS)))
        aud = t.get("audience") or []
        if not aud or any(a not in AUDIENCES for a in aud):
            raise ValueError("%s: audience must be a non-empty subset of %s" % (n, AUDIENCES))
        if t["kind"] in ("apply", "undo") and "assistant" in aud:
            raise ValueError("%s: the model must not apply or undo in the panel (T1754)" % n)
        d = t.get("description") or {}
        if not d.get("pl") or not d.get("en"):
            raise ValueError("%s: description needs both pl and en" % n)
        sch = t.get("input_schema")
        if not isinstance(sch, dict) or sch.get("type") != "object":
            raise ValueError("%s: input_schema must be an object schema" % n)
    return data


def names(audience):
    return [t["name"] for t in load()["tools"] if audience in t["audience"]]


def assistant_tools(lang="en"):
    """Anthropic `tools` list for call_tools: only what the assistant's model may call."""
    out = []
    for t in load()["tools"]:
        if "assistant" in t["audience"]:
            out.append({"name": t["name"], "description": t["description"][lang],
                        "input_schema": t["input_schema"]})
    return out


def _run(coro):
    """Run a coroutine from a sync handler, whether or not a loop is running here."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    box = {}

    def go():
        try:
            box["v"] = asyncio.run(coro)
        except BaseException as e:  # noqa: BLE001 -- re-raised below, in the caller
            box["e"] = e
    th = threading.Thread(target=go)
    th.start()
    th.join()
    if "e" in box:
        raise box["e"]
    return box["v"]


def _schema(current, table=""):
    from .ai_common import _fetch_schema, visible_fields
    from .dependencies import tenant_table_names
    from .builder_schema import _with_location
    from .table_reach import reachable_tables
    names_ = {int(k): v for k, v in tenant_table_names(current["tenant_id"]).items()}
    # T2133: the same reachable set the row routes enforce (T1953) -- a table no
    # visible page or card leads to has no name here either (T2060 reading).
    reach = reachable_tables(current)
    if reach is not None:
        names_ = {i: n for i, n in names_.items() if i in reach}
    want = str(table or "").strip()
    if want:
        hit = [i for i, n in names_.items() if str(i) == want or n.lower() == want.lower()]
        if not hit:
            raise ValueError("No such table: %s" % want)
        picked = hit
    else:
        picked = sorted(names_)
    out = []
    for tid in picked:
        _n, fields = _fetch_schema(tid)
        extras = _field_extras(tid)   # T2133: primary + description (T2137 writes them for the model)
        fs = []
        # T2124: the Location setting (field meta, not a Baserow type) -- the map
        # widget's contract demands it, and without it the model cannot tell the
        # location field from any other text column. The same reader the builder
        # validator uses (builder_schema._with_location), so both agree.
        for f in _with_location(visible_fields(fields, current, tid), tid, current["tenant_id"]):
            d = {"id": f.get("fid"), "name": f.get("title"), "type": f.get("uidt")}
            prim, desc = extras.get(f.get("fid"), (False, None))
            if prim:
                d["primary"] = True
            if desc:
                d["description"] = desc
            if f.get("location") is True:
                d["location"] = True
            if f.get("link_table_id"):
                lt = int(f["link_table_id"])
                d["links_to"] = {"tableId": lt, "name": names_.get(lt)}
            if f.get("options"):
                d["choices"] = list(f["options"])[:50]
            fs.append(d)
        out.append({"tableId": tid, "name": names_[tid], "fields": fs})
    return {"scope": "assistant", "tables": out}


def _field_extras(tid):
    """{field id -> (is_primary, description)} -- the catalogue's per-field extras the
    shared schema cache (_fetch_schema) does not carry. Same reader as list_fields
    (schema_lookup.field_catalog_with_description, T1486)."""
    from .pg import pg_connect
    from .schema_lookup import field_catalog_with_description
    conn = pg_connect(connect_timeout=6)
    try:
        return {fid: (bool(prim), (desc or None))
                for fid, _name, _model, prim, desc in field_catalog_with_description(conn.cursor(), tid)}
    finally:
        conn.close()


_COORDS = re.compile(r"^\s*(?:geo:)?\s*(-?\d{1,3}(?:\.\d+)?)\s*[,;]\s*(-?\d{1,3}(?:\.\d+)?)\s*$")


def _location_text(address, lat, lng):
    """The serialized location a map's start/end stores (utils/locationValue.js
    serializeLocation): address, lat, lng -- `src` left out, the map does not read it."""
    out = {"address": address} if address else {}
    out.update(lat=lat, lng=lng)
    return json.dumps(out, ensure_ascii=False)


def _location(current, query):
    """T2124: the geocoder the Location field uses (router_geo: the tenant's
    provider, its cache and its pacing) -- called in-process, as the logged-in
    user, so the assistant gets no geocoder of its own. Read-only: nothing is
    stored, the coordinates travel only inside a proposal the human reviews."""
    from fastapi import HTTPException
    from . import router_geo
    q = str(query or "").strip()
    if len(q) < 2:
        raise ValueError("query: give an address, 'lat, lng' or 'geo:lat,lng'")
    if q.lower().startswith(("http://", "https://")):
        raise ValueError("links are not read here -- ask the user for the address or the coordinates")
    m = _COORDS.match(q)
    try:
        if m:
            lat, lng = float(m.group(1)), float(m.group(2))
            if abs(lat) > 90 or abs(lng) > 180:
                raise ValueError("coordinates out of range: %s" % q)
            label = (router_geo.geo_reverse(lat=lat, lng=lng, current=current) or {}).get("label") or ""
            return {"query": q, "exact": {"address": label, "lat": lat, "lng": lng,
                                          "location": _location_text(label, lat, lng)}}
        r = router_geo.geo_search(q=q[:200], limit=5, current=current)
    except HTTPException as e:
        raise ValueError("geocoder unavailable (%s) -- ask the user for the coordinates" % e.status_code)
    cands = []
    for row in r.get("results") or []:
        lat, lng = row.get("lat"), row.get("lng")
        if not isinstance(lat, (int, float)) or not isinstance(lng, (int, float)):
            continue
        c = {"address": row.get("label") or "", "lat": lat, "lng": lng,
             "location": _location_text(row.get("label") or "", lat, lng)}
        if row.get("approx"):
            c["approx"] = True   # the building was not found, this is the street
        cands.append(c)
    out = {"query": q, "candidates": cands}
    if r.get("normalized"):
        out["asked"] = r.get("query")
    if not cands:
        out["next"] = "Nothing found. Ask the user for a more precise address or the coordinates; never guess them."
    elif len(cands) > 1:
        out["next"] = "Show the candidates and ask which one is meant before you use its `location`."
    return out


def handlers(current):
    """name -> callable(input) for call_tools, bound to the LOGGED-IN user. Nothing
    here takes a token or a tenant from the model's input."""
    from . import router_ai_builder as rb

    def pages(a):
        k = str(a.get("kind") or "").strip()
        p = str(a.get("page") or "").strip()
        if k or p:   # T2224: section= / widget= read one element
            return _run(rb.read_config(k or "page", p, str(a.get("section") or "").strip(),
                                       str(a.get("widget") or "").strip(), current))
        return rb.pages(current)

    def docs(a):
        if not str(a.get("uri") or "").strip():
            return rb.docs_list(current)
        return rb.docs_resource(a["uri"].strip(), a.get("lang") or "", current)

    def propose(a):
        prop = a.get("proposal")
        if not isinstance(prop, dict):
            raise ValueError("proposal must be an object {summary, risk, ops[]}")
        import hashlib
        origin = {"kind": "ai", "feature": "builder", "instance": "panel-assistant"}
        ur = str(a.get("user_request") or "").strip()
        if ur:
            origin["promptHash"] = hashlib.sha256(ur.encode("utf-8")).hexdigest()
        body = dict(prop, origin=origin, source="assistant")
        r = _run(rb.propose_core(body, current, lambda pid: rb.PREVIEW_PATH + pid))
        return {"proposal_id": r["id"], "status": r["status"], "risk": r.get("risk"),
                "summary": r.get("summary"), "will": r.get("will"), "preview": r.get("previewUrl"),
                "next": "Nothing was changed. Show the user 'will' and the preview link; "
                        "they apply it themselves on the review screen."}

    from . import ai_data_tools
    h = {"edablo_schema": lambda a: _schema(current, a.get("table", "")),
         "edablo_pages": pages, "edablo_docs": docs, "edablo_propose": propose,
         "edablo_location": lambda a: _location(current, a.get("query"))}
    h.update(ai_data_tools.handlers(current))   # T2133: tables / search / record
    offered = set(names("assistant"))
    if set(h) != offered:
        raise RuntimeError("ai_tools.json and the executor disagree: %s" % sorted(set(h) ^ offered))
    return h
