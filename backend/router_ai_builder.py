# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_ai_builder.py -- T2072 (AI Builder D): the proposal store's API,
# plus the two READ helpers the customer's own Claude needs before it proposes.
#
#   POST /api/ai-builder/proposals              validate (T2071) + store as `proposed`
#   GET  /api/ai-builder/proposals              list (status=, source=, mine=, limit=)
#   GET  /api/ai-builder/proposals/last-applied the newest `applied` of THIS token
#   GET  /api/ai-builder/proposals/{id}         one row, full
#   GET  /api/ai-builder/proposals/{id}/impact  T2113: what a HIGH-RISK op does (live read)
#   GET  /api/ai-builder/proposals/{id}/backup  T2113: the server-made backup, whole
#   GET  /api/ai-builder/proposals/{id}/undo-plan  T2450: cells an Undo writes back / keeps
#   GET  /api/ai-builder/proposals/{id}/overlaps T2247: later proposals carrying the same changes
#   POST /api/ai-builder/proposals/{id}/status  {to, inverse_ops?, error?, reason?, confirm?,
#                                                confirm_name?, superseded_by?}
#                                                (confirm_name: T2113, high risk; superseded_by: T2247)
#   GET  /api/ai-builder/pages                  draft pages in short form (menu + orphans)
#   GET  /api/ai-builder/config?kind=&id=       one draft config IN THE CONTRACT'S SHAPE (T2093)
#        &section=<id> | &widget=<id>            T2224: only that element (builder_partial)
#   GET  /api/ai-builder/docs                   edablo://docs/* resource list (T2070)
#   GET  /api/ai-builder/docs/resource?uri=&lang=
#
# NOTHING here executes an op. The client that applies (the panel, or the MCP
# connector process holding the user's token) runs the ops over the routes a human
# clicks and reports the result through /status. See ai_proposals.py.
#
# WHO MAY CALL: the schema-edit bar (owner or designer, REAL identity --
# permissions.effective_roles ignores View-As, so an owner previewing "as driver"
# keeps reviewing). Through a PAT only scope `designer` reaches this router at
# all (personal_tokens._ALLOW_DESIGNER).
# THE THREE RULES THAT EXIST ONLY FOR A TOKEN (i.e. for the connector):
#   1. moving to `applying` needs `confirm: true` in the body -- the tool's own
#      description already says "only after the user explicitly says to apply";
#      the server refuses the call that forgot to ask (400), so a model that
#      skips the question gets an error, not a write.
#   2. a proposal with risk `high` is not applied from a token (403): high-risk
#      ops (deletes, when they ship -- DOCS_backend.md "Usuwanie przez AI") are
#      reviewed in the panel, where the reviewer types the object's name.
#      T2227: except an OWNER's connector under `high_risk_ops` + `high_risk_connector`,
#      with confirm_destructive + confirm_name (_token_high_risk_refusal, DOCS_backend).
#   3. a token moves ONLY the proposals it created (T2098, 403 otherwise): any
#      status change, and -- through pat_inverse_guard -- any inverse delete. A
#      human in the panel (cookie) still reviews every proposal of the tenant.
#
# THE RULES FOR A HIGH-RISK PROPOSAL (T2113; proposal.HIGH_RISK_KINDS -- field
# type change, field delete, table delete), checked on the `applying` transition
# so they hold for every client, not just the one that drew the button:
#   a. never from a token (rule 2 above, T2227 exception) -- its UNDO likewise;
#   b. the tenant switch `high_risk_ops` (ai.json) must be on NOW, not merely
#      when the proposal was made (403 otherwise, naming the switch);
#   c. the body carries `confirm_name` equal to the CURRENT name of the field /
#      table (400 otherwise) -- the typed-name confirm of Raw Data, enforced
#      where it cannot be skipped;
#   d. the server makes the backup (ai_backup.make) BEFORE taking the lock; a
#      backup that cannot be made (no snapshot possible) is a 409 and no lock.
#
# USAGE (ticket item 4): every PROPOSE and every APPLY from a token writes one
# panel.ai_usage row, feature `builder_mcp`, model `external`, 0 tokens, 0 USD --
# the model is the customer's, not ours, but the activity is real and Customers
# shows it. The same call runs the ai.json limits first (require_ai), so
# features.builder_mcp.user_daily_calls caps it per user per day (429).

import json
import time

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool

from . import ai_backup, ai_proposals, button_notes, ai_record_ops, ai_refusals, proposal_describe, proposal_finish, proposal_freshness, proposal_supersede, proposal_package, proposal_access, proposal_rest, proposal_run
from . import sse as sse_manager
from .builder_read import READ_KINDS as _READ_KINDS, BadTarget as _BadTarget, served as _served
from .deps import get_current_user
from .person_keys import People   # T2617
from .proposal_expand import expand_partial
from .proposal_row_ops import ASSISTANT_KINDS
from .router_files import capped_body   # T2408
from .proposal import (HIGH_RISK_OFF_MSG, LiveContext, OpError, high_risk_op,
                       validate_proposal_semantic)
from .tenant_settings import can_edit_schema

router = APIRouter(prefix="/api/ai-builder", tags=["ai-builder"])

# The panel route E (T2073) renders a proposal at. The SPA lives under /panel.
PREVIEW_PATH = "/panel/ai-proposals/"
FEATURE = "builder_mcp"
_MAX_BODY_BYTES = 512 * 1024


def _require(current):
    if not can_edit_schema(current):
        raise HTTPException(403, "The AI builder is available to designers and owners.")
    return current


# T2135 (H3): the Ask-mode data assistant proposes RECORD changes for any signed-in
# user. A proposal made of these kinds alone writes nothing the person could not write
# by hand -- the ops run in their browser through the row routes, with their role --
# so it is the one kind a non-designer may create and drive, and only their OWN.
DATA_KINDS = ("row.update", "row.create") + ASSISTANT_KINDS   # T2577: duplicate, delete


def _data_only(proposal):
    ops = (proposal or {}).get("ops") or []
    return bool(ops) and all(isinstance(o, dict) and o.get("kind") in DATA_KINDS for o in ops)


def _require_row(current, pid):
    """The proposal `pid` if this caller may read and move it: a designer/owner any of
    the tenant's (as before T2135); anyone else only a data-only proposal the assistant
    made for THEM in a session (no token). Others get the designer refusal -- the same
    answer as before, so the routes do not tell a stranger which ids exist."""
    if can_edit_schema(current):
        row = ai_proposals.get(_tenant(current), pid)
        if not row:
            raise HTTPException(404, "No such proposal in this workspace")
        return row
    row = None if _token_id(current) else ai_proposals.get(_tenant(current), pid)
    if (row and row.get("source") == "assistant" and _data_only(row.get("proposal"))
            and _login(current) and row.get("created_by") == _login(current)):
        return row
    _require(current)   # raises the designer refusal


def _token_id(current):
    return ((current or {}).get("session") or {}).get("pat")


def _login(current):
    return ((current or {}).get("session") or {}).get("login") or ""


def _tenant(current):
    return (current or {}).get("tenant_id")


def _count_usage(current, what):
    """require_ai + one ai_usage row; tokens only (the panel's own clicks are not
    AI calls -- the model that produced the proposal already ran elsewhere)."""
    if not _token_id(current):
        return
    from . import ai_gate, ai_usage
    ai_gate.require_ai(current, FEATURE, tenant_id=_tenant(current))
    ai_usage.record(current, FEATURE, "external", status="ok",
                    detail="%s token=%s" % (what, _token_id(current)))


def _preview_url(request, pid):
    # T2434: Host (tied to the tenant by host-authority), never X-Forwarded-*.
    host = (request.headers.get("host") or "").strip()
    if not host or any(c in host for c in "/\\@ "):
        return PREVIEW_PATH + pid
    local = host.split(":")[0] in ("localhost", "127.0.0.1")
    return "%s://%s%s%s" % ("http" if local else "https", host, PREVIEW_PATH, pid)


def _current_rev(kind, target, tenant_id):
    """The stored DRAFT revision an op would overwrite, or None (no file / no rev)."""
    import os
    from .atomic_json import read_json_or_empty
    from .tenant_paths import NS_DRAFT, sidebar_config_dir
    if kind == "page.save":
        from .router_pageconfig import _path
        path = _path(str(target.get("pageId") or target.get("page_id") or ""), tenant_id, NS_DRAFT)
    elif kind == "sidebar.save":
        path = os.path.join(sidebar_config_dir(tenant_id, NS_DRAFT), "full_config.json")
    elif kind == "record_layout.save":
        from .router_recordlayout import _path
        path = _path(int(target.get("tableId")), tenant_id, NS_DRAFT)
    elif kind == "record_form.save":
        from .router_recordform import _path
        path = _path(int(target.get("tableId")), tenant_id, NS_DRAFT)
    else:
        return None
    cfg = read_json_or_empty(path) if os.path.exists(path) else {}
    return (cfg or {}).get("_rev") if isinstance(cfg, dict) else None


def _stamp_base_revs(norm, tenant_id):
    """Pin every whole-config write to the revision the human will REVIEW.

    page.save / sidebar.save / record_layout.save / record_form.save carry the
    WHOLE config. Without a pinned base the executor reads the revision current
    at APPLY time, the T1767/T1782 guard sees a matching rev and lets a stale
    copy overwrite whatever was saved in between -- measured by the T2073 review
    on sandbox: the menu went from _rev 30 to 32 between propose and apply. With
    target.baseRev set here, a proposal that has gone stale is refused with 409
    and writes nothing. An issuer's own baseRev wins (it knows better); a config
    with no revision yet stays unpinned, which is the guard's documented
    "cannot prove stale" case."""
    for op in norm.get("ops") or []:
        t = op.get("target")
        if not isinstance(t, dict) or "baseRev" in t:
            continue
        try:
            rev = _current_rev(op.get("kind"), t, tenant_id)
        except (TypeError, ValueError):
            rev = None
        if rev is not None:
            t["baseRev"] = rev


async def _graft_reads(norm, current):
    """Returns {op index: the stored config it replaces} (T2248: the BEFORE of the
    description). Put back, into every whole-config write, the keys the read path cut
    (builder_schema.project) -- so a config read, changed in one place and sent
    back does not delete the settings the contract does not describe. Runs
    AFTER validation: the model's payload was held to the contract as sent; what
    is stored for the executor is that payload plus the user's own stored keys.
    The revision is pinned to the config grafted from, so a save in between
    makes the apply refuse (409) instead of writing a stale graft."""
    from . import builder_partial, builder_schema
    skinds = {v: k for k, v in _READ_KINDS.items()}
    befores = {}
    for i, op in enumerate(norm.get("ops") or []):
        skind = skinds.get(op.get("kind"))
        stored = None
        if skind and isinstance(op.get("payload"), dict) and isinstance(op.get("target"), dict):
            try:
                stored = await _served(op["kind"], op["target"], current)
            except (HTTPException, _BadTarget):
                stored = None
        if not isinstance(stored, dict):
            builder_partial.no_markers(op)
            continue
        befores[i] = stored
        # T2224: a $preserved marker becomes the stored element it names, before the
        # graft pairs nodes -- an element edited since the read is refused, not guessed.
        payload, missing = await run_in_threadpool(builder_partial.restore, op["payload"], stored)
        if missing:
            raise HTTPException(422, {"error": "proposal_rejected", "applied": 0, "reasons": [
                "%s: preserved element(s) %s are no longer in the stored config (changed in the "
                "designer since it was read) -- read the config again" % (op["kind"], ", ".join(missing))]})
        op["payload"] = await run_in_threadpool(builder_schema.graft_internal, skind, payload, stored)
        if "baseRev" not in op["target"] and stored.get("_rev") is not None:
            op["target"]["baseRev"] = stored["_rev"]
    return befores


def _fragment(skind, out, section, widget):
    """T2224: one section / page widget of a projected config, with only ITS markers
    and blocking errors."""
    from . import builder_partial
    try:
        path, el = builder_partial.find(skind, out["config"], section=section, widget=widget)
    except builder_partial.PartialError as e:
        raise HTTPException(404, str(e))
    return {"path": path, "config": el,
            "preserved": [p for p in out["preserved"] if builder_partial.under(p["path"], path)],
            "blocking": [e for e in out["blocking"] if builder_partial.under(e, path)]}


@router.get("/config")
async def read_config(kind: str, id: str = "", section: str = "", widget: str = "",
                      current=Depends(get_current_user)):
    """One DRAFT config in the shape the contract accepts (T2093, the maintainer
    2026-10-30: the contract is not loosened, the READ is shaped to it).

    kind = page (id = pageId) | sidebar_config | record_layout | record_form
    (id = tableId). `config` can be changed and sent back as the op's payload
    unchanged otherwise; `removed` lists the keys EDABLO keeps for itself, which
    it restores when the proposal is stored. T2224: an element the contract
    cannot express (a widget type it does not cover, a stored value outside its
    enum) comes back as a {"$preserved": hash} marker listed in `preserved`; send
    it back unchanged and the stored original is kept. `blocking` is what still
    stops the config from going back whole. section=<id> / widget=<id> (page
    widget) return ONLY that element, plus `path` and `partialOp` -- the op that
    saves it alone."""
    _require(current)
    from . import builder_partial
    op_kind = _READ_KINDS.get(kind)
    if op_kind is None:
        raise HTTPException(400, "kind must be one of: %s" % ", ".join(_READ_KINDS))
    target = {"pageId": id} if kind == "page" else {"tableId": id}
    if kind in ("page", "record_layout", "record_form") and not str(id).strip():
        raise HTTPException(400, "id is required for kind %s" % kind)
    try:
        stored = await _served(op_kind, target, current)
    except _BadTarget:
        raise HTTPException(400, "id must be a table id for kind %s" % kind)
    if stored is None:
        return {"kind": kind, "id": id or None, "missing": True, "rev": None,
                "config": None, "removed": [], "blocking": []}
    out = await run_in_threadpool(builder_partial.project, kind, stored)   # T2434: off the loop
    res = {"kind": kind, "id": id or None, "missing": False, "rev": stored.get("_rev"),
           "op": op_kind, "config": out["config"], "removed": out["removed"],
           "blocking": out["blocking"], "preserved": out["preserved"]}
    if section.strip() or widget.strip():
        if kind not in ("page", "record_layout"):
            raise HTTPException(400, "section= / widget= read a page or a record_layout")
        frag = _fragment(kind, out, section.strip() or None, widget.strip() or None)
        res.update(frag, section=section.strip() or None, widget=widget.strip() or None,
                   removed=[r for r in out["removed"] if builder_partial.under(r, frag["path"])],
                   partialOp=("page.widget.save" if widget.strip() else
                              "page.section.save" if kind == "page" else "record_layout.section.save"))
    return res


@router.post("/proposals")
async def create_proposal(request: Request, current=Depends(get_current_user)):
    """Validate a whole Proposal against THIS tenant and caller (T2071 item 9),
    store it as `proposed`, and say what it would do. Writes nothing else."""
    _require(current)
    raw = await capped_body(request, _MAX_BODY_BYTES)   # T2408: 413 past 512 KB, stream cut there
    try:
        body = json.loads(raw or b"null")
    except ValueError:
        raise HTTPException(400, "Body must be JSON")
    if not isinstance(body, dict):
        raise HTTPException(400, "Body must be a Proposal object")
    return await propose_core(body, current, lambda pid: _preview_url(request, pid))


def _route_type_change(norm, current):
    """T2113: point a field.type_change at the machinery the panel itself would
    use. The issuer sends the PATCH form; when the SOURCE field is relational
    (link_row / lookup) and the target is a select or text, the Baserow
    passthrough would wipe every cell (T89 header), so the op is re-pointed at
    POST .../convert-relational-to-select, whose body is {target_type, ...}.
    Both routes are on the kind's allowlist; the client re-checks either."""
    op = high_risk_op(norm)
    if not op or op["kind"] != "field.type_change":
        return
    t, p = op["target"], op["payload"] or {}
    fdef = LiveContext(current).field_def(int(t.get("tableId", t.get("table_id"))),
                                          str(t.get("fieldId", t.get("field_id"))).replace("field_", ""))
    src = (fdef or {}).get("type")
    new = str(p.get("type") or "")
    if src in ("link_row", "lookup") and new in ("single_select", "multiple_select", "text", "long_text"):
        op["method"] = "POST"
        op["endpoint"] = "/api/raw/tables/{table_id}/fields/{field_id}/convert-relational-to-select"
        body = {k: v for k, v in p.items() if k != "type"}
        body["target_type"] = new
        op["payload"] = body


def _impact_or_none(current, norm):
    try:
        return ai_backup.impact(current, norm)
    except HTTPException:
        raise
    except Exception:
        from .observability.swallow import swallowed
        return swallowed("router_ai_builder.impact", None)


async def propose_core(body, current, preview_url, data_only=False, row_labels=None):
    """_propose, plus one line in the workspace's refusal log when the proposal is
    refused (T2570, ai_refusals: kinds and the reason's template, never its data)."""
    try:
        return await _propose(body, current, preview_url, data_only, row_labels)
    except HTTPException as e:
        if e.status_code == 422 and isinstance(e.detail, dict) and e.detail.get("error") == "proposal_rejected":
            await run_in_threadpool(ai_refusals.note, _tenant(current), body, e.detail.get("reasons"),
                                    "ask" if data_only else _source(body, current))
        raise


def _source(body, current):
    return "mcp" if _token_id(current) else ("assistant" if body.get("source") == "assistant" else "panel")


async def _propose(body, current, preview_url, data_only, row_labels):
    """The one place a proposal is validated, stored and summarised. The HTTP route
    above and the in-panel assistant's executor (ai_tools.py, T2106) both end here,
    so the assistant has no write path of its own (invariant T1754). `preview_url`
    is a callable pid -> link.

    `data_only` (T2135): the Ask-mode executor (ai_data_write) only. The proposal
    must then consist of row ops alone -- refused otherwise -- and the designer gate
    is waived for it; never set by the HTTP route, so no request body can ask for it."""
    if data_only:
        if not _data_only(body):
            raise HTTPException(422, {"error": "proposal_rejected", "applied": 0,
                                      "reasons": ["only record changes (%s) " % ", ".join(DATA_KINDS) +
                                                  "are proposed from the data assistant"]})
    else:
        _require(current)
    src = _source(body, current)
    # T2247: `supersedes` is about OTHER proposals, not part of this one's contract --
    # taken out before validation, checked for shape now, acted on when the row is stored.
    body = dict(body)
    try:
        supersedes = proposal_supersede.validate_ids(body.pop("supersedes", None))
    except ValueError as e:
        raise HTTPException(422, {"error": "proposal_rejected", "reasons": [str(e)], "applied": 0})
    body = await expand_partial(proposal_package.fill_routes(body), current)   # T2224: one section / widget -> whole op
    pkg = proposal_package.is_package(body)   # T2519: steps that name earlier steps, checked whole
    try:
        norm = await run_in_threadpool(lambda: (
            proposal_package.check(body, LiveContext(current), source=src) if pkg
            else validate_proposal_semantic(body, LiveContext(current), source=src)))
    except OpError as e:
        msg = str(e)
        reasons = [r[2:] for r in msg.split("\n") if r.startswith("- ")] or [msg]
        raise HTTPException(422, {"error": "proposal_rejected", "reasons": reasons, "applied": 0})
    if not data_only:   # T2575: file steps somebody wrote by hand; the assistant's own were just built
        norm = await run_in_threadpool(ai_record_ops.checked, current, norm, pkg)
    # T2099: count only a proposal the server ACCEPTED. A rejected one created
    # nothing, so it must not burn the daily builder_mcp quota or leave a usage row
    # (apply already counts after its own confirm/risk checks).
    _count_usage(current, "propose")
    befores = await _graft_reads(norm, current)

    def _store():   # T2434: sync DB/file I/O off the event loop (also the validation above)
        _stamp_base_revs(norm, _tenant(current))
        proposal_access.stamp(norm, current)   # T2562: access read now; opening = high
        _route_type_change(norm, current)
        impact = _impact_or_none(current, norm) if high_risk_op(norm) else None
        # T2248: facts that cannot be read later, stored with the row.
        names = proposal_package.names_for(norm, proposal_describe.LiveNames(current))
        facts = proposal_describe.facts_or_none(norm, names, befores, row_labels)
        return impact, facts, ai_proposals.create(
            tenant_id=_tenant(current), proposal=norm, source=src, description=facts, created_by=_login(current),
            token_id=_token_id(current), instance=(norm.get("origin") or {}).get("instance"), supersedes=supersedes)
    impact, facts, row = await run_in_threadpool(_store)
    gives = await run_in_threadpool(button_notes.of_proposal, norm.get("ops"), befores, _tenant(current))   # T2700
    sse_manager.push_tenant_event(_tenant(current), "proposal")   # T2149: AiProposalNotifier
    out_impact = {"impact": impact} if impact else {}
    described = proposal_describe.described(dict(row, description=facts), current, impact)
    for old in row.get("superseded") or []:   # T2247: one audit line per proposal this one closed
        _audit(current, old, "superseded", dict(row, superseded_by=[row["id"]]))
    return {"id": row["id"], "status": row["status"], "risk": row["risk"],
            # T2248: `description` = one item per op (text + details), `will` = the same
            # as plain lines for a chat. Built from the ops and live names, no AI call.
            "summary": row["summary"], "description": proposal_describe.public(described),
            "will": proposal_describe.lines(described) + gives,   # T2700: who can now change what through a button
            **out_impact,
            # The contract rejects a proposal WHOLE (T2071 item 9) -- nothing is
            # ever silently trimmed, so this list is empty by construction. It is
            # returned so a client never has to guess whether anything was cut.
            "dropped": [],
            # T2247: older proposals this one replaced (closed as `superseded`), and the
            # ids from `supersedes` that were NOT closed, each with its reason.
            "superseded": row.get("superseded") or [],
            "notSuperseded": row.get("notSuperseded") or [],
            "previewUrl": preview_url(row["id"]),
            **({"package": norm["package"]} if pkg else {}),   # T2519: what the whole makes, in numbers
            "proposal": row["proposal"]}


@router.get("/proposals")
def list_proposals(status: str = "", source: str = "", mine: int = 0, limit: int = 50,
                   current=Depends(get_current_user)):
    _require(current)
    # T2146: `attention` = applying + failed, the rows somebody has to look at.
    if status and status not in ai_proposals.STATUSES + (ai_proposals.ATTENTION,):
        raise HTTPException(400, "status must be one of %s"
                            % ", ".join(ai_proposals.STATUSES + (ai_proposals.ATTENTION,)))
    if source and source not in ai_proposals.SOURCES:
        raise HTTPException(400, "source must be one of %s" % ", ".join(ai_proposals.SOURCES))
    tok = _token_id(current) if mine else None
    if status in ("", "applying", ai_proposals.ATTENTION):
        _finish(current)
    # T2259: waiting rows are checked against the structure NOW (proposal_freshness.listing).
    return {"proposals": [*map(People(current).proposal, proposal_freshness.listing(
        _tenant(current), status, source or None, tok, limit, on_closed=lambda ids: _system_closed(current, ids)))]}


def _finish(current, pid=None, idle=True):
    """T2574: finished applies nobody reported, closed as `applied`; T2676: then locks nobody uses (`idle`)."""
    closed = proposal_finish.settle(_tenant(current), pid, current)
    for row in closed:   # the line names the person who applied it, not the one whose request found it
        _audit({"tenant_id": _tenant(current), "session": {"login": row.get("status_by")}}, row["id"], "applied", dict(row, closed_by_server=True))
    ended = proposal_run.close_idle(_tenant(current), pid, lambda i, row: _audit(current, i, "failed", row)) if idle else []
    if closed or ended:
        sse_manager.push_tenant_event(_tenant(current), "proposal")
    return ai_proposals.get(_tenant(current), pid) if pid and ended else closed[0] if pid and closed else None


def _system_closed(current, ids):
    """T2259: proposals the freshness check closed -- audited, open tabs told."""
    for pid in ids:
        _audit(current, pid, "superseded", {"status": "superseded", "status_by": proposal_freshness.SYSTEM})
    if ids:
        sse_manager.push_tenant_event(_tenant(current), "proposal")


@router.get("/proposals/last-applied")
def last_applied(current=Depends(get_current_user)):
    """What edablo_undo takes back: the newest proposal THIS token applied."""
    _require(current)
    tok = _token_id(current)
    if not tok:
        raise HTTPException(400, "Only a connector token has a 'last applied' -- use the list in the panel")
    row = ai_proposals.last_applied(_tenant(current), tok)
    if not row:
        raise HTTPException(404, "This connector has no applied proposal to undo")
    return _with_owner(row, current)


@router.get("/proposals/{pid}")
def get_proposal(pid: str, current=Depends(get_current_user)):
    row = _require_row(current, pid)   # T2135: also the author of a data proposal
    if row.get("status") == "applying":
        row = _finish(current, pid) or row
    if row.get("status") == "proposed":   # T2259: can it still be applied?
        row = proposal_freshness.one(_tenant(current), row, on_closed=lambda ids: _system_closed(current, ids))
    return _with_owner(row, current)


def _with_owner(row, current):
    """T2098: say on the read whether THIS caller may move the proposal, so the
    connector refuses an undo before its first inverse write instead of halfway
    (the status call and the delete guards refuse it anyway)."""
    out = dict(People(current).proposal(row), ownedByCaller=ai_proposals.token_may_drive(row, _token_id(current)))
    # T2248: the stored facts become sentences on the way out; the facts themselves
    # (ids, before/after structure) stay inside.
    out["description"] = proposal_describe.public(proposal_describe.described(row, current))
    out["notes"] = _notes(row, current)
    return proposal_package.with_parts(out, row)   # T2519: which parts can still be taken out


def _notes(row, current):
    """T2248: what a reviewer should know BEFORE pressing Apply and cannot see in the
    sentences: the page / card / menu was saved again since the proposal was made (the
    apply will be refused, T1767). Only while the proposal waits."""
    if row.get("status") != "proposed":
        return []
    out = []
    for op in (row.get("proposal") or {}).get("ops") or []:
        t = op.get("target") if isinstance(op.get("target"), dict) else {}
        if t.get("baseRev") is None:
            continue
        try:
            now = _current_rev(op.get("kind"), t, _tenant(current))
        except (TypeError, ValueError):
            now = None
        if now is not None and now != t["baseRev"]:
            what = {"page.save": "page", "sidebar.save": "menu", "record_layout.save": "record card",
                    "record_form.save": "record form"}.get(op.get("kind"), "config")
            out.append({"kind": "stale", "text": "The %s was changed after this proposal was made (revision %s, "
                        "now %s). Applying will be refused so that nothing is overwritten — close this "
                        "proposal and ask for a new one." % (what, t["baseRev"], now)})
    return out


@router.get("/proposals/{pid}/impact")
def proposal_impact(pid: str, current=Depends(get_current_user)):
    """T2113: what the HIGH-RISK op of `pid` will do, read NOW -- rows holding a
    value, what a type change keeps / drops (with samples), the pages, widgets,
    formulas and automations that use the field or table. The review screen
    shows this above the typed-name confirm. Writes nothing. A proposal with no
    high-risk op answers {impact: null}."""
    _require(current)
    row = ai_proposals.get(_tenant(current), pid)
    if not row:
        raise HTTPException(404, "No such proposal in this workspace")
    return {"proposal_id": pid, "impact": _impact_or_none(current, row.get("proposal") or {}),
            "highRiskEnabled": LiveContext(current).high_risk_enabled(),
            "will": proposal_describe.lines(proposal_describe.described(row, current)),   # T2228: page.delete has no impact, only this
            "objectName": _object_name_or_none(row.get("proposal") or {})}


def _object_name_or_none(proposal):
    try:
        return ai_backup.object_name(proposal)
    except Exception:
        from .observability.swallow import swallowed
        return swallowed("router_ai_builder.object_name", None)


@router.get("/proposals/{pid}/backup")
def proposal_backup(pid: str, current=Depends(get_current_user)):
    """T2113: the backup the server made at the `applying` lock, whole -- the
    field definition and every exported value / row. The undo of a type change
    reads it to write the values back; a person downloads it when the trash
    window has closed. A designer token may read it too.
    T2146 (audit S-14): this is NOT bounded by the caller's row scope. The export
    is made with the admin pager (ai_backup._rows) and holds EVERY row of the
    table, so a designer whose role is row-scoped reads here values the data
    routes would not serve them -- the same footing as Raw Data, which has no
    row scope either, but reachable with a designer PAT that has no Raw Data row
    route. Accepted (designer = full structural trust); written down in
    DOCS_backend.md "AI Builder -- kopie danych", so nobody relies on the
    sentence that used to stand here ("rows the caller's role already sees")."""
    _require(current)
    if not ai_proposals.get(_tenant(current), pid):
        raise HTTPException(404, "No such proposal in this workspace")
    b = ai_proposals.backup_of(_tenant(current), pid)
    if not b:
        raise HTTPException(404, "This proposal has no backup (it was not applied, or carries no high-risk op).")
    return b


@router.get("/proposals/{pid}/undo-plan")
def proposal_undo_plan(pid: str, current=Depends(get_current_user)):
    """T2450: read-only, before an Undo -- cells a type Undo writes back / keeps (ai_undo_cells);
    T2579: the same for the records of a change of many (ai_row_many.plan)."""
    from . import ai_row_many, ai_row_move, ai_undo_cells
    stored = (_require_row(current, pid) or {}).get("proposal")
    many, moved = ai_row_many.step_of(stored), ai_row_move.step_of(stored)   # T2579: its author too
    if many:
        return {"rows": ai_row_many.plan(current, many)}
    if moved:   # T2580
        return {"move": ai_row_move.plan(current, moved)}
    _require(current)
    return ai_undo_cells.plan_for(_tenant(current), pid)


@router.get("/proposals/{pid}/overlaps")
def proposal_overlaps(pid: str, current=Depends(get_current_user)):
    """T2247: later proposals (waiting or applied) that carry a change of `pid`, which may be closed
    as superseded. `covered` = they carry all of them. Empty unless `pid` still waits for review."""
    _require_row(current, pid)
    mine = None if can_edit_schema(current) else lambda who, prop: who == _login(current) and _data_only(prop)
    out = proposal_supersede.overlaps(_tenant(current), pid, mine)
    if out is None:
        raise HTTPException(404, "No such proposal in this workspace")
    return dict(out, proposal_id=pid, overlaps=[*map(People(current).proposal, out.get("overlaps") or [])])


@router.get("/proposals/{pid}/dependents")
def proposal_dependents(pid: str, current=Depends(get_current_user)):
    """Later proposals (applied/applying) that build on what `pid` created --
    the undo of `pid` must refuse while any exists: "undo prp_... first" (T2102).
    Read by both undo mirrors before their first write."""
    _require_row(current, pid)         # T2135: also the author of a data proposal
    tid = _tenant(current)
    return {"proposal_id": pid, "dependents": [*map(People(current).proposal, ai_proposals.dependents(tid, pid))]}


@router.post("/proposals/{pid}/status")
def set_status(pid: str, body: dict, current=Depends(get_current_user)):
    """Move a proposal through the state machine (ai_proposals.TRANSITIONS).
    The client applying it takes `applying` FIRST (the lock), runs the ops, then
    reports `applied` with inverse_ops -- or back to `proposed` when nothing is
    left applied, or `failed` with the inverse_ops of what IS (T2146).
    {to: 'failed', release: true} hands back a lock nobody reported on for
    ai_proposals.APPLYING_STALE_MINUTES (a closed tab); refused while it is fresh. `kept`, `rest`: proposal_rest."""
    _require_row(current, pid)         # T2135: also the author of a data proposal
    to, tid, tok = str((body or {}).get("to") or ""), _tenant(current), _token_id(current)
    rest = proposal_rest.asked(body, to, tok)
    if tok:
        # T2098: every transition from a token -- apply, report, reject, undo --
        # only on a proposal THIS token created. token_id never changes after
        # create, so reading it before the compare-and-set races with nothing.
        row = ai_proposals.get(tid, pid)
        if not row:
            raise HTTPException(404, "No such proposal in this workspace")
        if not ai_proposals.token_may_drive(row, tok):
            raise HTTPException(403, ai_proposals.FOREIGN_TOKEN_MSG + _preview_url_static(pid))
    if to == "applying":
        _finish(current)   # T2574: a finished one must not hold the lock of the workspace
    elif to == "failed" and (body or {}).get("release") is True:
        done = _finish(current, pid, idle=False)
        if done:
            return done    # nothing to release: every step is in the data
    if to == "applying":   # T2562: before an approval is used up
        proposal_access.preflight(current, ai_proposals.get(tid, pid), tok)
    if to == "applying" and tok:
        if body.get("confirm") is not True:
            raise HTTPException(400, "Applying from a connector needs confirm: true -- "
                                     "ask the user first, then call again with confirm=true.")
        if row.get("risk") == "high" or high_risk_op(row.get("proposal") or {}):
            # T2227: owner connector + both switches + a SEPARATE destructive confirm;
            # the typed name and the backup follow in _high_risk_gate as for the panel.
            why = _token_high_risk_refusal(current, pid, row)
            if why:
                raise HTTPException(403, why)
            if body.get("confirm_destructive") is not True:
                raise HTTPException(400, {"code": "confirm_destructive", "message":
                                    "This is a high-risk proposal (data will be lost or rewritten, or somebody will see "
                                    "more). Show the user what it does and the link to its page; a person "
                                    "approves it there. Then call again with confirm=true and "
                                    "confirm_destructive=true."})
            from . import proposal_approval   # T2476 (R2-43): a person approved it in the panel, or 403
            body = dict(body, confirm_name=proposal_approval.take(tid, pid))
        _count_usage(current, "apply")
    if to == "applying":   # T2519: the whole package once more, as the person applying
        from .router_ai_package import preflight
        preflight(current, pid)
    needs_backup = False
    if to in ("applying", "undone"):
        if not tok:
            row = ai_proposals.get(tid, pid)
            if not row:
                raise HTTPException(404, "No such proposal in this workspace")
        if high_risk_op(row.get("proposal") or {}) or row.get("risk") == "high":
            needs_backup = _high_risk_gate(current, row, to, body or {})
    by_ids = None
    if to == "superseded":
        by_ids = proposal_supersede.superseding(tid, pid, (body or {}).get("superseded_by"))
    from .proposal_inverse import BaserowProbe
    probe = BaserowProbe(tid, ai_proposals._conn, current=current)   # T2468: records read as the person applying
    try:
        fresh = proposal_rest.refresh(current, row.get("proposal"), rest) \
            if to == "applying" and row.get("status") in ("proposed", "failed") else None   # T2575
        row = ai_proposals.transition(tid, pid, to, by=_login(current), superseded_by=by_ids, probe=probe, proposal=fresh,
                                      inverse_ops=(body or {}).get("inverse_ops"),
                                      error=(body or {}).get("error"), reason=(body or {}).get("reason"),
                                      release=(body or {}).get("release") is True, kept=(body or {}).get("kept"), rest=rest,
                                      taken_back=not tok and (body or {}).get("taken_back") is True)   # T2576
    except KeyError:
        raise HTTPException(404, "No such proposal in this workspace")
    except ai_proposals.TransitionError as e:
        raise HTTPException(409, People(current).sentence(e))
    except ValueError as e:
        raise HTTPException(400, str(e))
    if needs_backup:
        row = _backup_under_lock(current, row, pid)
    if to in ("applied", "failed") and (body or {}).get("inverse_ops") is not None:
        from . import ai_undo_cells   # T2450: what a type change LEFT, for its Undo
        ai_undo_cells.record_safe(pid, row)
    _audit(current, pid, to, row)
    if to in ("superseded", "rejected"):
        sse_manager.push_tenant_event(tid, "proposal")   # T2247: the pending count drops in open tabs
    elif to in ("applied", "undone"):
        # T2259: an apply / undo changes what the OTHER waiting proposals meet.
        proposal_freshness.safe_sweep(tid, on_closed=lambda ids: _system_closed(current, ids))
        sse_manager.push_tenant_event(tid, "proposal")   # the count changes either way
    return People(current).proposal(row)


@router.post("/proposals/{pid}/approve")
def approve_proposal(pid: str, body: dict, current=Depends(get_current_user)):
    """T2476 (R2-43): a signed-in PERSON approves a high-risk proposal for the connector
    that made it -- never a token. Rules and wording: proposal_approval.py."""
    from . import proposal_approval
    _require(current)
    return People(current).proposal(proposal_approval.approve(pid, body, current))


def _backup_under_lock(current, row, pid):
    """T2146: the export runs AFTER the compare-and-set took `applying`, so a
    second click -- or a client that timed out and retried -- meets its 409 before
    anything is read, instead of each making its own 24 MB export (T2113 made the
    backup first, "so a backup that fails never takes the lock"). The price is
    paid here: a backup that cannot be made hands the lock BACK to `proposed`
    with the reason, and the caller gets the same error it always got."""
    tid = _tenant(current)
    try:
        backup = ai_backup.make(current, row.get("proposal") or {}, pid)
    except Exception as e:
        why = e.detail if isinstance(e, HTTPException) else "the backup could not be made"
        try:
            ai_proposals.transition(tid, pid, "proposed", by=_login(current),
                                    error="Not applied: %s" % (why,))
        except (KeyError, ai_proposals.TransitionError):
            from .observability.swallow import swallow
            swallow("router_ai_builder.backup_unlock", proposal=pid)
        raise
    if backup is None:
        return row
    stored = ai_proposals.store_backup(tid, pid, backup)
    if stored is None:
        raise HTTPException(409, "proposal %s was released while its backup was being made; "
                                 "nothing was applied -- open it again." % pid)
    return stored


def _preview_url_static(pid):
    return PREVIEW_PATH + pid


def _token_high_risk_refusal(current, pid, row=None):
    """T2227: None when THIS token may apply / undo a high-risk proposal, else the 403
    sentence. Read NOW: both tenant switches (ai.json, default OFF) AND the token's user
    is the OWNER on the live role (demote them and the connector loses it)."""
    if proposal_access.governs((row or {}).get("proposal") or {}):   # T2562: its own switch
        return proposal_access.connector_refusal(current, pid)
    if not LiveContext(current).high_risk_connector_enabled():
        return ("High-risk proposals are applied and undone only from the panel: %s "
                "(the owner can allow the designer connector under Workspace > AI)"
                % _preview_url_static(pid))
    from .permissions import effective_role
    if effective_role(current) != "owner":
        return ("High-risk proposals are applied from a connector only by a workspace owner; "
                "a designer applies them in the panel: %s" % _preview_url_static(pid))
    return None


def _high_risk_gate(current, row, to, body):
    """T2113 rules a-d (module header) for `applying` / `undone` of a high-risk
    proposal. Returns True when the lock, once taken, needs a backup under it
    (T2146: the export itself moved behind the lock -- _backup_under_lock)."""
    pid = row["id"]
    if _token_id(current):
        why = _token_high_risk_refusal(current, pid, row)   # T2227: owner connector + both switches
        if why:
            raise HTTPException(403, why)
    # T2146: `failed` may be applied again (when nothing of it is recorded) and undone.
    if row.get("status") not in (("proposed", "failed") if to == "applying" else ("applied", "failed")):
        return False   # the compare-and-set answers 409 with the real state
    if not high_risk_op(row.get("proposal") or {}):
        return False   # risk `high` without a high-risk kind: a loud review, nothing more
    if to != "applying":
        return False
    ctx = LiveContext(current)
    if not ctx.high_risk_enabled():
        raise HTTPException(403, "Not applied: " + HIGH_RISK_OFF_MSG + ".")
    want = ai_backup.object_name(row.get("proposal") or {})
    typed = str(body.get("confirm_name") or "").strip()   # from a token: the name the APPROVER typed (T2476)
    if not want:
        raise HTTPException(409, "The field or table this proposal acts on no longer exists.")
    if typed != str(want).strip() and _token_id(current):
        raise HTTPException(400, {"code": "approval_stale", "message":
                            "Not applied: the field or table was renamed after the approval. "
                            "Ask the user to approve again: %s" % _preview_url_static(pid)})
    if typed != str(want).strip():
        raise HTTPException(400, {"code": "confirm_name", "message":
                            "Type the exact name of the %s to confirm: \"%s\"."
                            % ("table" if high_risk_op(row["proposal"])["kind"] == "table.delete" else "field",
                               want), "expected": want})
    return True


def _audit(current, pid, to, row):
    """One audit_log line per state change: who moved which proposal where.
    The ops themselves are audited by the routes that ran them (with origin).
    T2113: a high-risk `applying` also records WHERE the backup is (the
    snapshot id, how many values were exported) -- "AI at the request of X,
    backup: snapshot 41, 312 values"."""
    from . import audit
    detail = {"proposal": pid, "status": to, "source": row.get("source"),
              "instance": row.get("instance"), "token": _token_id(current)}
    if to == "superseded":
        detail["superseded_by"] = row.get("superseded_by") or []
        if row.get("status_by") == proposal_freshness.SYSTEM:
            detail["by"] = "system: its changes were already in place (T2259)"
    if to == "undone" and row.get("taken_back"):   # T2578: borne out by the row (ai_proposals)
        detail["by"] = "the tab that applied it took the steps back (T2576)"
    if row.get("closed_by_server"):
        detail["by"] = "system: every step was in the data, the end of the apply was never reported (T2574)"
    if row.get("risk") == "high":
        detail["risk"] = "high"
        if _token_id(current):
            detail["via"] = "connector"   # T2227: confirmed in the chat, not on the review page
        b = row.get("backup") or {}
        if b and to == "applying":
            detail["backup"] = {"kind": b.get("kind"), "exported": b.get("exported"),
                                "rowCount": b.get("rowCount"), "truncated": b.get("truncated"),
                                "snapshot": (b.get("snapshot") or {}).get("id"),
                                "link": _preview_url_static(pid) + "/backup"}
    audit.log_change("ai_proposal.status", None, None, detail,
                     current=current, source="ai" if _token_id(current) else "panel")


# ── read helpers for the model ────────────────────────────────────────────────

def _widget_short(w):
    cfg = w.get("config") if isinstance(w.get("config"), dict) else {}
    out = {"id": w.get("id") or w.get("i"), "type": w.get("type")}
    title = w.get("title") or cfg.get("title")
    table = w.get("tableId") or cfg.get("tableId")
    if title:
        out["title"] = title
    if table not in (None, ""):
        out["tableId"] = table
    return out


@router.get("/pages")
def pages(current=Depends(get_current_user)):
    """The DRAFT interface in short form: menu sections -> pages -> widgets
    (type, table, title), plus pages no menu entry reaches. Full config of one
    page, in the shape a proposal may send back: GET /api/ai-builder/config
    ?kind=page&id=<pageId> (T2093)."""
    _require(current)
    from .atomic_json import read_json_or_empty
    from .pageconfig_schema import iter_widgets
    from .router_pageconfig import _path
    from .tenant_paths import NS_DRAFT, sidebar_config_dir
    from .unlinked_pages import unlinked_pages
    import os
    tid = _tenant(current)

    def page(pid):
        cfg = read_json_or_empty(_path(pid, tid, NS_DRAFT)) or {}
        if not cfg:
            return {"pageId": pid, "missing": True}
        return {"pageId": pid, "rev": cfg.get("_rev"),
                "widgets": [_widget_short(w) for w in iter_widgets(cfg) if isinstance(w, dict)]}

    full = read_json_or_empty(os.path.join(sidebar_config_dir(tid, NS_DRAFT), "full_config.json")) or {}
    sections = []
    for sec in full.get("sections") or []:
        subs = []
        for sub in sec.get("subs") or []:
            if sub.get("id"):
                subs.append(dict(page(sub["id"]), label=sub.get("label")))
        sections.append({"id": sec.get("id"), "label": sec.get("label"), "pages": subs})
    orphans = [page(r["page_id"]) for r in unlinked_pages(tid) if "draft" in (r.get("namespaces") or [])]
    return {"menuRev": full.get("_rev"), "sections": sections, "unlinkedPages": orphans,
            "at": int(time.time())}


@router.get("/docs")
def docs_list(current=Depends(get_current_user)):
    _require(current)
    from . import ai_docs
    return {"resources": ai_docs.list_resources()}


@router.get("/docs/resource")
def docs_resource(uri: str, lang: str = "", current=Depends(get_current_user)):
    _require(current)
    from . import ai_docs
    try:
        return {"uri": uri, "text": ai_docs.read_resource(uri, lang or None)}
    except KeyError:
        raise HTTPException(404, "No such resource: %s" % uri)
