# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/provenance.py -- T2071 (AI Builder C): WHO ASKED FOR THIS WRITE.
#
# The Proposal contract (proposal.py) makes the CLIENT execute an AI feature's
# approved ops over the same routes a human clicks. That is the invariant -- AI
# has no write path of its own -- and it has one cost: by the time a route runs,
# the request looks exactly like a human click. The audit row says "actor X
# changed field Y", which is true, and leaves out the half an owner asks about
# a week later: was that X, or X approving what a model proposed, and which
# model integration, on which prompt?
#
# So the client sends the provenance as HEADERS on every op call it makes for a
# proposal, this module parses them ONCE (an ASGI middleware in main.py) into a
# request-scoped contextvar, and the two audit writers (audit.log_change /
# log_changes_bulk, rawdata_common._schema_audit) stamp it into the row they were
# going to write anyway. Nothing else changes: no new column, no new table, no
# route that only AI calls. A row written with no provenance header is a human
# click, as before.
#
# WHAT TRAVELS, AND WHAT DOES NOT. `promptHash`, never the prompt: a prompt can
# carry a customer's name, an address, a phone number, and the audit log is
# append-only for twelve months (audit.PURGE_AFTER_MONTHS). A hash is enough to
# say "the same instruction" and to join against a log the integration keeps on
# its own side; the text itself is refused at the contract (proposal.py refuses
# an `origin.prompt` key) and has no header to arrive by.
#
# Pure contextvar, like channel_ctx and snapshot_ctx: endpoints run in the sync
# threadpool and a contextvar set by pure-ASGI middleware is what reaches them.

import contextvars
import re
import time

from .atomic_json import write_json_atomic   # T2443

__all__ = ["PROVENANCE_KEY", "ORIGINS", "HEADER_PREFIX", "from_headers",
           "set_provenance", "reset_provenance", "get_provenance", "stamp",
           "history_sidecar", "headers_for"]

# Key under which the provenance lands inside an audit row's `changes` (or a
# schema_audit row's `detail`). Dunder-shaped for the same reason as
# audit.PRUNED_KEY: top-level keys of an UPDATE payload are field keys, and
# router_audit._redact_changes / HistoryWidget match them against field titles,
# so a plain name could collide with a real field called "origin".
PROVENANCE_KEY = "__origin__"

# The only origin the contract knows today. A value outside this tuple is
# dropped, not stored: an unknown origin would be a string somebody typed into a
# header, and the audit log must not become a free-text channel.
ORIGINS = ("ai",)

HEADER_PREFIX = "x-edablo-origin"

# header name -> key in the stored object. Lower-case, because ASGI hands
# headers over lower-cased bytes.
_HEADERS = {
    "x-edablo-origin":             "origin",      # 'ai'
    "x-edablo-origin-feature":     "feature",     # 'fill-fields', 'operator', 'builder'...
    "x-edablo-origin-instance":    "instance",    # MCP connector instance ('connector piotr') or 'assistant' (G)
    "x-edablo-origin-prompt-hash": "promptHash",  # hex digest, NEVER the prompt
    "x-edablo-origin-proposal":    "proposalId",  # the proposal the op belongs to
}
_MAX_LEN = 120
_HASH_RE = re.compile(r"^[0-9a-f]{8,64}$")
_SAFE_RE = re.compile(r"^[A-Za-z0-9 _\-.:@/]{1,%d}$" % _MAX_LEN)

_ctx = contextvars.ContextVar("edablo_provenance", default=None)


def from_headers(raw_headers):
    """Parse an ASGI `scope["headers"]` (list of (bytes, bytes)) or a dict of
    str->str into the stored provenance object, or None when no origin header
    is present. Lenient on absence, strict on content: a value that does not
    fit its shape is dropped silently rather than stored verbatim."""
    seen = {}
    try:
        items = raw_headers.items() if isinstance(raw_headers, dict) else raw_headers
        for k, v in items or ():
            if isinstance(k, bytes):
                k = k.decode("latin-1")
            if isinstance(v, bytes):
                v = v.decode("latin-1")
            k = str(k).lower()
            if k in _HEADERS:
                seen[_HEADERS[k]] = str(v).strip()
    except Exception:   # silent-ok: unparseable headers mean "no provenance", the row is written as a human click
        return None
    origin = seen.get("origin")
    if origin not in ORIGINS:
        return None
    out = {"origin": origin}
    for key in ("feature", "instance", "proposalId"):
        v = seen.get(key)
        if v and _SAFE_RE.match(v):
            out[key] = v
    h = seen.get("promptHash")
    if h and _HASH_RE.match(h.lower()):
        out["promptHash"] = h.lower()
    return out


def set_provenance(prov):
    return _ctx.set(prov)


def reset_provenance(token):
    try:
        _ctx.reset(token)
    except Exception:
        _ctx.set(None)


def get_provenance():
    """The provenance of the request being served, or None (a human click)."""
    return _ctx.get()


def stamp(payload):
    """Return `payload` with the active provenance folded in under
    PROVENANCE_KEY, or `payload` untouched when the request carries none.
    Never raises -- it sits inside fail-open audit writers."""
    try:
        prov = get_provenance()
        if not prov:
            return payload
        if isinstance(payload, dict):
            out = dict(payload)
            out[PROVENANCE_KEY] = prov
            return out
        return {"value": payload, PROVENANCE_KEY: prov}
    except Exception:   # silent-ok: sits inside fail-open audit writers; the row must still be written
        return payload


def history_sidecar(snapshot_path, actor=None):
    """Next to a rotational `.history` snapshot (`<epoch>.json`), write
    `<epoch>.meta.json` saying WHO replaced the state it holds -- only when the
    replacing write carries provenance. The snapshot is the state BEFORE the
    write, so the sidecar describes what came after it: that is what a version
    list wants to label ("AI (connector X) at the request of Y"). Best-effort,
    like the snapshot itself: never raises, never blocks the save."""
    try:
        prov = get_provenance()
        if not prov or not snapshot_path or not snapshot_path.endswith(".json"):
            return None
        meta_path = snapshot_path[:-5] + ".meta.json"
        body = {"replacedBy": dict(prov, actor=actor or None, ts=int(time.time()))}
        write_json_atomic(meta_path, body, ensure_ascii=False)
        return meta_path
    except Exception:   # silent-ok: the sidecar is a label on a safety-net snapshot, never a gate on the save
        return None


def headers_for(origin):
    """The inverse of from_headers, for a server-side caller that forwards a
    proposal's origin to the panel's own routes (the MCP connector, D). Takes
    the normalised `origin` of a validated proposal; returns {header: value}."""
    if not isinstance(origin, dict) or origin.get("kind", "ai") not in ORIGINS:
        return {}
    out = {"X-Edablo-Origin": origin.get("kind", "ai")}
    if origin.get("feature"):
        out["X-Edablo-Origin-Feature"] = str(origin["feature"])
    if origin.get("instance"):
        out["X-Edablo-Origin-Instance"] = str(origin["instance"])
    if origin.get("promptHash"):
        out["X-Edablo-Origin-Prompt-Hash"] = str(origin["promptHash"])
    if origin.get("proposalId"):
        out["X-Edablo-Origin-Proposal"] = str(origin["proposalId"])
    return out
