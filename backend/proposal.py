# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/proposal.py -- T1754 S1: the Proposal contract.
#
# THE INVARIANT THIS FILE EXISTS TO ENFORCE (audit 2026-09-19, sec. 7.3):
# AI has no write path of its own. Every change an AI feature proposes travels
# through an endpoint that ALREADY exists, that a human already reaches by
# clicking, and that already checks that human's permissions. A proposal is a
# LIST OF INTENDED CALLS, not a privileged channel -- so an AI feature can never
# write something the user could not have written themselves, and the day
# somebody adds a gate to a route, every AI feature gets it for free.
#
# Today four AI features each invented their own "suggest -> approve -> apply"
# shape (AiExtractModal, RichTextAiAssist, automations/GenerateDialog,
# fieldEditor/FormulaPanel). Four shapes means four places to get undo wrong and
# four places for the next feature to copy from. One shape:
#
#   Proposal {id, source, summary, risk, ops[]}
#   op       {kind, target, payload, endpoint, method, undoHint}
#
# `endpoint` is the load-bearing field and it is checked TWICE, by two checks
# that fail for different reasons:
#
#   1. against ALLOWED_OPS below -- an op naming a route nobody put on the list
#      is refused. This is the allowlist proper.
#   2. against the app's OWN ROUTING TABLE (see scripts/test_proposal_contract.py)
#      -- an allowlist entry naming a route that does not exist is refused too.
#      Without the second check the list rots the moment a route is renamed, and
#      a rotted allowlist reads exactly like a working one: full of plausible
#      paths, matching nothing, refusing everything. An allowlist that is not
#      checked against reality is a comment.
#
# WHO EXECUTES the ops: the CLIENT, through the same API calls it already makes
# (the maintainer's split, via the coordinator, 2026-09-19). A server-side executor would
# mean the server calling its own routes on the user's behalf -- which is
# precisely the private write path the invariant forbids, rebuilt inside the
# thing meant to prevent it, and it would have to reimplement undo server-side
# as well. So:
#
#   SERVER  generates and VALIDATES the proposal -- structured output under a
#           schema, this allowlist, and semantic checks on the payload (does
#           this tableId, this field, belong to the caller's tenant) -- then
#           hands it over.
#   CLIENT  executes the ops in order, over the same routes a human clicks,
#           with the same cookie and the same gates, and registers the undo
#           steps in the same stores (undoStore / usePageHistory / schemaUndo
#           with X-Edablo-Session).
#
# Three consequences that shape the type below:
#
# 1. THE ALLOWLIST IS CHECKED TWICE OVER THE WIRE, not once. Here, when the
#    server issues the proposal, and again in the client immediately before it
#    executes each op. The client does not trust a proposal arriving over the
#    network even though it is one the server just made: between issue and
#    apply sits a user, a browser, and anything either of them ran.
# 2. APPLY IS SEQUENTIAL AND ROLLS BACK. If op N fails, ops 1..N-1 are undone
#    through the undo steps they already registered, and the review tells the
#    user what applied, what was rolled back, and why. A half-applied proposal
#    that says nothing is the one outcome this contract exists to prevent.
# 3. ONE PROPOSAL IS ONE UNDO STEP. Every store groups by `proposalId`
#    (undoStore via meta.ctx, usePageHistory via its 'discrete' label), so
#    Ctrl+Z takes the whole thing back in one press rather than peeling it off
#    one op at a time.

#
# T2071 (AI Builder C) added the BUILD ops -- table, field, page, menu, record
# card and form -- under the same invariant: every one of them names a route the
# designer already clicks, and every one has an INVERSE the client can run.
# What stays OFF the list, and why, is below in NEVER_ALLOWED.
#
# T2113 (AI Builder C2) added the HIGH-RISK ops -- field.type_change, field.delete,
# table.delete -- under the SAME invariant (every one names a route the designer
# already clicks in Raw Data) plus four rules of their own, enforced here and in
# router_ai_builder, never by the model's good manners:
#   1. a high-risk op TRAVELS ALONE: one op per proposal, risk forced to `high`
#      (validate_proposal) -- a deletion is never bundled with anything that would
#      make the review read as "add a page";
#   2. it is applied ONLY in the panel (a token gets 403), ONLY by owner/designer,
#      and ONLY after the reviewer types the object's name (the server checks the
#      name on the `applying` transition, not just the button);
#   3. the server makes a BACKUP at the `applying` lock (ai_backup.py: the field's
#      values / the table's rows exported into the proposal row, plus a tenant
#      snapshot for a table delete) BEFORE the client runs the op;
#   4. the tenant switch `high_risk_ops` (ai.json, default OFF) gates propose AND
#      apply -- a customer workspace refuses them until the owner turns it on.
# Decision: the maintainer 2026-10-30 -- the assistant and the connector may do everything
# a person does with the structure, "safety through a risk level, not a ban".

import re
from types import SimpleNamespace

from .observability.swallow import swallowed
from . import select_options_plan as _so   # T2302
from .proposal_checks_flow import _automation_reasons, _template_reasons   # T2407
from . import proposal_row_ops as _rows   # T2577

__all__ = ["ALLOWED_OPS", "OpError", "validate_op", "validate_proposal",
           "endpoint_allowed", "KINDS", "RISKS", "NEVER_ALLOWED", "BUILD_KINDS",
           "HIGH_RISK_KINDS", "HIGH_RISK_OFF_MSG", "high_risk_op", "SOLO_KINDS",
           "FIELD_UPDATE_FORBIDDEN_KEYS", "ORIGIN_FORBIDDEN_KEYS", "normalise_origin",
           "validate_proposal_semantic", "LiveContext"]


class OpError(ValueError):
    """One op is not something an AI feature may ask for."""


# Risk is for the REVIEW UI, not for permission: it decides how loud the review
# is, never whether the call is allowed. Permission is the endpoint's own.
RISKS = ("low", "medium", "high")

# Every op kind, with the routes it may name. Method + path template, matched
# against the FastAPI path (so "{table_id}" stays a placeholder, never a value).
#
# Adding a kind is a deliberate act: it widens what any AI feature in the
# product can ask a user to approve. The test asserts each path below is a real
# registered route, so a typo here fails the build rather than the feature.
ALLOWED_OPS = {
    # -- data: the row writes a user already makes by editing a cell ----------
    "row.update": [
        ("PATCH", "/api/baserow/tables/{table_id}/data/{row_id}"),
        ("POST", "/api/baserow/tables/{table_id}/rows/bulk-patch"),
    ],
    "row.create": [
        ("POST", "/api/baserow/tables/{table_id}/rows"),
        ("POST", "/api/baserow/tables/{table_id}/rows/bulk-create"),
    ],
    # T2577: made by the data assistant only (proposal_row_ops.ASSISTANT_KINDS).
    "row.duplicate": [
        ("POST", "/api/baserow/tables/{table_id}/rows/{row_id}/duplicate"),
    ],
    "row.trash": [
        ("DELETE", "/api/baserow/tables/{table_id}/rows/{row_id}"),
    ],
    "row.update_many": [("POST", "/api/baserow/tables/{table_id}/rows/bulk-patch")],   # T2579, the assistant only
    "row.shift": [("POST", "/api/baserow/tables/{table_id}/rows/bulk-patch")],   # T2580, the assistant only
    "row.move": [("PATCH", "/api/baserow/tables/{table_id}/rows/{row_id}/move")],   # T2580, the assistant only
    "comment.create": [("POST", "/api/comments")],   # T2578, the assistant only
    "comment.resolve": [("POST", "/api/comments/{comment_id}/resolve")],
    # -- page: the designer's own draft save ---------------------------------
    "page.save": [
        ("POST", "/api/page-config/{page_id}"),
    ],
    # -- templates: the same apply the template picker calls -----------------
    "template.apply": [
        ("POST", "/api/templates/{template_id}/apply"),
    ],
    # -- automations: draft nodes only. Publishing is NOT here, deliberately --
    # ("never auto-publish" is the existing rule in GenerateDialog and it
    # survives by the route simply not being on the list.)
    "automation.node": [
        ("POST", "/api/automations/{wf_id}/nodes"),
        ("PATCH", "/api/automations/{wf_id}/nodes/{node_id}"),
    ],
    "automation.create": [
        ("POST", "/api/automations"),
        ("PATCH", "/api/automations/{wf_id}"),
    ],
    # -- T2071: BUILD ops. Additive only (epic T2068, invariant 3): a table, a
    #    field, a page, a menu, a record card or form -- each the route Raw
    #    Data / the designer already calls, each with an inverse the client's
    #    executor produces at execution time (state/proposalApply.js). ---------
    "table.create": [
        ("POST", "/api/raw/tables"),
    ],
    "field.create": [
        ("POST", "/api/raw/tables/{table_id}/fields"),
    ],
    # name / description / select options -- NEVER the type. A type change
    # rewrites every cell (Baserow maps values by exact string on a select
    # conversion; no match == NULL), so it destroys data under a kind whose
    # name says "update". It is refused at validate_op, not merely absent.
    "field.update": [
        ("PATCH", "/api/raw/tables/{table_id}/fields/{field_id}"),
    ],
    # The same route as page.save -- what differs is the CONTRACT: page.create
    # must find no draft (validate_proposal_semantic refuses otherwise) and its
    # inverse is "delete the draft", while page.save's is "write back what was
    # there". Two kinds, because two different undos.
    "page.create": [
        ("POST", "/api/page-config/{page_id}"),
        ("POST", "/api/page-config/{page_id}/duplicate"),
    ],
    "sidebar.save": [
        ("POST", "/api/sidebar/config/full"),
    ],
    "record_layout.save": [
        ("PUT", "/api/record-layouts/{table_id}"),
    ],
    "record_form.save": [
        ("PUT", "/api/record-forms/{table_id}"),
    ],
    # -- T2113: HIGH-RISK ops. Each destroys or rewrites data a person typed;
    #    each travels alone in a proposal of risk `high`, is applied in the
    #    panel only after the reviewer types the object's name, and gets a
    #    server-made backup first (module header, rules 1-4). ----------------
    # The type change names TWO routes because the panel itself uses two: the
    # Baserow passthrough PATCH for ordinary pairs, and the server-authoritative
    # relational conversion (T89) for link_row/lookup -> select, where the
    # passthrough would wipe every cell. The issuer sends the PATCH form; the
    # server re-points the op at the converter when the source field is
    # relational (router_ai_builder._route_type_change), so the model never
    # has to know which machinery runs.
    "field.type_change": [
        ("PATCH", "/api/raw/tables/{table_id}/fields/{field_id}"),
        ("POST", "/api/raw/tables/{table_id}/fields/{field_id}/convert-relational-to-select"),
    ],
    "field.delete": [
        ("DELETE", "/api/raw/tables/{table_id}/fields/{field_id}"),
    ],
    "table.delete": [
        ("DELETE", "/api/raw/tables/{table_id}"),
    ],
    # -- T2116: EDABLO's own per-field settings (field_meta: Location, unique,
    #    display label, ...). Its own kind, not a field.update key, because the
    #    meta lives in EDABLO and not in Baserow (the maintainer 2026-10-30): one source
    #    per op, one clean undo. The route is the one the field editor saves
    #    through; the payload is a PATCH of ONE field's entry (None removes a
    #    key), the executor merges it over the envelope it reads. --------------
    "field_meta.save": [
        ("PUT", "/api/field-meta/{table_id}"),
    ],
    # -- T2562: who sees a table (roles; [] = everyone). The route of the owner's own
    #    dialog; opening makes the proposal `high` (proposal_access.py). ---------
    "table_access.save": [
        ("PUT", "/api/table-access/{table_id}"),
    ],
    # -- T2228: a WHOLE page. Not a file delete: the executor takes the page's
    #    entry out of the DRAFT menu and queues the page for the next Publish
    #    (deletePagesOnPublish, T1859 S2) -- the same two steps the nav editor
    #    takes, through the same route; Publish (a human) deletes the files and
    #    copies them into page_configs/.history first. Travels alone, risk high
    #    (SOLO_KINDS); inverse page.restore_menu puts the entry back. ----------
    "page.delete": [
        ("POST", "/api/sidebar/config/full"),
    ],
}

KINDS = tuple(ALLOWED_OPS)
# T2113: the kinds that make a proposal high-risk. NOT part of BUILD_KINDS on
# purpose: BUILD_KINDS is what a designer TOKEN may run (personal_tokens.
# _ALLOW_DESIGNER, test_pat_scope_matrix), and these are panel-only.
HIGH_RISK_KINDS = ("field.type_change", "field.delete", "table.delete")
HIGH_RISK_OFF_MSG = ("high-risk structure operations (field type change, field or table "
                     "delete) are switched off for this workspace -- the owner enables "
                     "them under Workspace > AI")


# T2228: the kinds that travel ALONE in a proposal of risk `high` (rule 1 above).
# page.delete is one, but not HIGH_RISK_KINDS: it destroys no data a person typed
# and its effect waits for Publish, so no typed name and no ai_backup -- a token
# still applies it only under the T2227 conditions (router_ai_builder).
SOLO_KINDS = HIGH_RISK_KINDS + ("page.delete",)


def high_risk_op(prop):
    """The single high-risk op of a (normalised or raw) proposal, or None."""
    for op in (prop or {}).get("ops") or []:
        if isinstance(op, dict) and op.get("kind") in HIGH_RISK_KINDS:
            return op
    return None

BUILD_KINDS = ("table.create", "field.create", "field.update", "page.create",
               "sidebar.save", "record_layout.save", "record_form.save",
               "field_meta.save", "table_access.save")

# Routes that are on NO list, asserted as absences by the tests on BOTH sides
# of the mirror (test_proposal_mirror.py, test_proposal_build_ops.py). Each is
# a product rule, not an oversight -- the day one of these is wanted it arrives
# as its OWN kind, risk `high`, with the review shape DOCS_backend.md
# "Usuwanie przez AI" describes, never by someone adding a route here.
# T2113 moved field.delete and table.delete OFF this list and onto ALLOWED_OPS
# exactly that way (own kind, risk high, typed name, backup). Rows stay here.
NEVER_ALLOWED = (
    ("POST",   "/api/automations/{wf_id}/publish",                 "never auto-publish"),
    ("POST",   "/api/interface/publish",                           "publish DEV->LIVE is the owner's click, never an op"),
    ("POST",   "/api/baserow/tables/{table_id}/rows/bulk-delete",  "AI never bulk-deletes"),
    ("DELETE", "/api/sidebar/unlinked-pages/{page_id}",            "only ever the INVERSE of page.create, run by the executor"),
)

# field.update may not carry these. `type` destroys data (above);
# `primary` re-points the table's identity field, which is not an "update".
FIELD_UPDATE_FORBIDDEN_KEYS = ("type", "primary")

# A proposal's `origin` says who generated it. It may carry a HASH of the
# prompt, never the prompt: the audit log keeps rows for twelve months and a
# prompt can carry a customer's name or phone. Refused, not stripped -- an
# issuer that sends the text has misread the contract and should hear it.
ORIGIN_FORBIDDEN_KEYS = ("prompt", "promptText", "prompt_text", "text", "messages")
_ORIGIN_KEYS = ("feature", "instance", "promptHash", "requestedBy")
_HASH_RE = re.compile(r"^[0-9a-fA-F]{8,64}$")

# A path may carry {placeholders} and nothing more exotic -- no query string, no
# scheme, no host. An op that could name "https://..." would be an SSRF wearing
# an allowlist.
_PATH_RE = re.compile(r"^/api/[A-Za-z0-9_\-/{}.]*$")
_METHODS = ("GET", "POST", "PATCH", "PUT", "DELETE")


def endpoint_allowed(kind, method, path):
    """Is (method, path) on the allowlist for this op kind? No normalisation, no
    prefix matching, no trailing-slash tolerance: the comparison is exact.

    Tolerance is how an allowlist leaks. A prefix match on
    "/api/baserow/tables/{table_id}/rows" would also accept
    ".../rows/bulk-delete", which is on no list here and destroys data."""
    entries = ALLOWED_OPS.get(kind)
    if not entries:
        return False
    return (str(method or "").upper(), str(path or "")) in entries


def validate_op(op, index=0):
    """Check one op; raise OpError naming the index, or return it normalised."""
    where = "ops[%d]" % index
    if not isinstance(op, dict):
        raise OpError("%s: not an object" % where)
    kind = str(op.get("kind") or "")
    if kind not in ALLOWED_OPS:
        raise OpError("%s: unknown kind %r (known: %s)"
                      % (where, kind, ", ".join(sorted(ALLOWED_OPS))))
    method = str(op.get("method") or "").upper()
    if method not in _METHODS:
        raise OpError("%s: method %r is not one of %s" % (where, method, ", ".join(_METHODS)))
    if not _PATH_RE.match(path := str(op.get("endpoint") or "")):
        raise OpError("%s: endpoint %r is not a local /api path" % (where, path))
    if not endpoint_allowed(kind, method, path):
        raise OpError("%s: %s %s is not on the allowlist for %s (allowed: %s)" % (where, method, path, kind,
                      " | ".join("%s %s" % e for e in ALLOWED_OPS[kind])))
    target = op.get("target")
    if not isinstance(target, dict) or not target:
        raise OpError("%s: target must say WHAT the call acts on" % where)
    payload = op.get("payload")
    if payload is not None and not isinstance(payload, (dict, list)):
        raise OpError("%s: payload must be an object, a list, or absent" % where)
    _rows.check_ids(kind, target, where)   # T2693: ids of a request path
    if "files" in target:   # T2575
        from .proposal_files import check
        check(kind, target, payload, where)
    if kind in _rows.ASSISTANT_KINDS or kind == "row.create" or _rows.PLACE_KEYS & set(target):   # T2577, T2580
        _rows.check(kind, target, payload, where)
    # T2071: the build ops carry an OBJECT payload -- no route on their list takes a list.
    if kind in BUILD_KINDS and not isinstance(payload, dict):
        raise OpError("%s: %s needs an object payload" % (where, kind))
    if kind == "field.update":
        bad = [k for k in FIELD_UPDATE_FORBIDDEN_KEYS if k in payload]
        if bad:
            raise OpError("%s: field.update may not change %s -- a type change rewrites every cell and "
                          "is not an update (use field.type_change, risk high)" % (where, ", ".join(bad)))
        if not payload:
            raise OpError("%s: field.update with an empty payload changes nothing" % where)
    # T2113: type_change CARRIES the type (that is the op); `primary` stays forbidden
    # everywhere. The two deletes carry no payload: the target says it all.
    if kind == "field.type_change":
        if not isinstance(payload, dict) or not str(payload.get("type") or "").strip():
            raise OpError("%s: field.type_change needs payload.type (the new field type)" % where)
        if "primary" in payload:
            raise OpError("%s: field.type_change may not change primary" % where)
    if kind in ("field.delete", "table.delete", "page.delete") and payload:   # T2228: page.delete too
        raise OpError("%s: %s takes no payload -- the target names what is deleted" % (where, kind))
    # T2116: a patch of ONE field's settings -- keys from the meta vocabulary,
    # never the whole envelope (that would rewrite every other field's meta).
    if kind == "field_meta.save":
        from .field_meta_schema import HUMAN_ONLY_KEYS, KNOWN_ENTRY_KEYS
        if not payload:
            raise OpError("%s: field_meta.save with an empty payload changes nothing" % where)
        if "fields" in payload or "_v" in payload:
            raise OpError("%s: field_meta.save carries ONE field's settings ({\"location\": true}), "
                          "not the table's envelope" % where)
        from .proposal_field_access import KEYS, shape as field_access_shape
        field_access_shape(payload, where)   # T2562: the role lists, under their own rules
        human = sorted(k for k in payload if k in HUMAN_ONLY_KEYS and k not in KEYS)   # T2473 (R2-41)
        if human:
            raise OpError("%s: field_meta.save may not change %s -- a person sets this in the "
                          "field's settings in the panel" % (where, ", ".join(human)))
        unknown = sorted(k for k in payload if k not in KNOWN_ENTRY_KEYS)
        if unknown:
            raise OpError("%s: field_meta.save: unknown setting(s) %s (known: %s)"
                          % (where, ", ".join(unknown), ", ".join(sorted(KNOWN_ENTRY_KEYS - HUMAN_ONLY_KEYS))))
    if kind == "table_access.save":   # T2562
        from .proposal_access import shape
        shape(payload, where)
    return {"kind": kind, "method": method, "endpoint": path, "target": target,
            "payload": payload, "undoHint": str(op.get("undoHint") or "") or None}


def normalise_origin(origin):
    """`origin` of a proposal -> {kind:'ai', feature?, instance?, promptHash?,
    requestedBy?} or None. Refuses prompt TEXT under any of its usual names
    (ORIGIN_FORBIDDEN_KEYS) and a promptHash that is not a hex digest."""
    if origin is None:
        return None
    if not isinstance(origin, dict):
        raise OpError("proposal: origin must be an object")
    leaked = [k for k in ORIGIN_FORBIDDEN_KEYS if k in origin]
    if leaked:
        raise OpError("proposal: origin carries prompt text (%s) -- send promptHash, never "
                      "the prompt; the audit log keeps it for a year" % ", ".join(leaked))
    kind = str(origin.get("kind") or "ai")
    if kind != "ai":
        raise OpError("proposal: origin.kind %r is not 'ai'" % kind)
    out = {"kind": "ai"}
    for k in _ORIGIN_KEYS:
        v = origin.get(k)
        if v is None or v == "":
            continue
        v = str(v).strip()
        if k == "promptHash" and not _HASH_RE.match(v):
            raise OpError("proposal: origin.promptHash must be a hex digest, got %r" % v[:40])
        out[k] = v[:120]
    return out


def validate_proposal(prop, source=None, max_ops=50):
    """Check a whole proposal and hand back the normalised form.

    `max_ops` is a ceiling, not a preference: a review the user cannot actually
    read is a rubber stamp, and an unbounded ops list is how one bad generation
    turns into fifty writes nobody checked."""
    if not isinstance(prop, dict):
        raise OpError("proposal: not an object")
    ops = prop.get("ops")
    if not isinstance(ops, list) or not ops:
        raise OpError("proposal: ops must be a non-empty list")
    if len(ops) > max_ops:
        raise OpError("proposal: %d ops exceeds the %d-op ceiling" % (len(ops), max_ops))
    risk = str(prop.get("risk") or "low")
    if risk not in RISKS:
        raise OpError("proposal: risk %r is not one of %s" % (risk, ", ".join(RISKS)))
    norm_ops = [validate_op(op, i) for i, op in enumerate(ops)]
    # T2113 rule 1: a high-risk op travels ALONE and the proposal IS high-risk,
    # whatever the issuer wrote. Bundled with a page or a menu it would be
    # reviewed as "add a page" and the delete would ride along; and a risk the
    # issuer may lower is not a risk level, it is a suggestion.
    high = [op["kind"] for op in norm_ops if op["kind"] in SOLO_KINDS]   # T2228: + page.delete
    if high:
        if len(norm_ops) > 1:
            raise OpError("proposal: %s is a high-risk operation and must be the ONLY op of its "
                          "proposal (got %d ops) -- propose it alone, the rest separately"
                          % (high[0], len(norm_ops)))
        risk = "high"
    if _rows.deletes(norm_ops):   # T2577: alone, at most 20, each record once
        risk = "high"
    return {
        "id": str(prop.get("id") or "") or None,
        "source": str(prop.get("source") or source or "") or None,
        "summary": str(prop.get("summary") or ""),
        "risk": risk,
        "origin": normalise_origin(prop.get("origin")),
        "ops": norm_ops,
    }


# ════════════════════════════════════════════════════════════════════════════
# T2071 item 9: SEMANTIC validation -- the whole proposal, against THIS tenant
# and THIS caller, BEFORE the server hands it over. One bad op rejects the lot
# with every reason listed; "apply what you can" is not an outcome here.
#
# The checks need the tenant (does table 938 belong to it), the role (may this
# caller see field 7012), the files (does page x exist in draft) and the
# structure contract from T2069 (builder_schema.validate_strict). All of that
# is behind a small CONTEXT object so the rules themselves stay testable with
# no database: tests pass a fake, the route passes LiveContext(current).
# ════════════════════════════════════════════════════════════════════════════

# op kind -> builder_schema structure kind for its payload (None = no schema).
_STRUCTURE_OF = {
    "page.save": "page", "page.create": "page",
    "sidebar.save": "sidebar_config",
    "record_layout.save": "record_layout", "record_form.save": "record_form",
}


def _tid(target):
    v = target.get("tableId", target.get("table_id"))
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _fid(v):
    """7012 / '7012' / 'field_7012' -> 7012; anything else None."""
    s = str(v if v is not None else "").strip()
    if s.startswith("field_"):
        s = s[6:]
    return int(s) if s.isdecimal() else None


_TABLE_KINDS = ("row.update", "row.update_many", "row.shift", "row.move", "row.create", "row.duplicate", "row.trash", "comment.create", "comment.resolve",
                "field.create", "field.update",
                "record_layout.save", "record_form.save",
                "field.type_change", "field.delete", "table.delete",
                "field_meta.save", "table_access.save")


def _field_target_reasons(o):
    """The field an op names must be given and visible; [] plus o's fid when it is."""
    fid = _fid(o.target.get("fieldId", o.target.get("field_id")))
    if fid is None:
        return None, ["%s: target.fieldId is missing" % o.where]
    if fid not in o.fields:
        return None, ["%s: field %d is not visible to this user in table %d" % (o.where, fid, o.tid)]
    return fid, []


def _field_update_reasons(ctx, o):
    fid, out = _field_target_reasons(o)
    return out if fid is None else _so.update_reasons(ctx, fid, o)   # T2302: no emptied cells


def _field_type_reasons(o):
    """T2570: what Baserow refuses only at apply time -- a type it does not have, and a
    default option given by name (a new field's options have no ids to name yet)."""
    from .proposal_package import FIELD_TYPES
    ftype = str(o.payload["type"]).strip()
    if ftype not in FIELD_TYPES:
        return ["%s: %r is not a field type (known: %s). An address field is type `text` plus "
                "field_meta.save {\"location\": true}" % (o.where, ftype, ", ".join(FIELD_TYPES))]
    default = o.payload.get("single_select_default")
    if default is not None and (isinstance(default, bool) or not isinstance(default, int)):
        return ["%s: single_select_default is the numeric id of an option, never its name -- leave it out "
                "and set the default with field.update once the field exists" % o.where]
    return []


def _field_create_reasons(ctx, o):
    out = []
    if not str(o.payload.get("name") or "").strip():
        out.append("%s: payload.name is required" % o.where)
    if not str(o.payload.get("type") or "").strip():
        out.append("%s: payload.type is required" % o.where)
    else:
        out += _field_type_reasons(o)
    link = o.payload.get("link_row_table_id")
    if link is not None and ctx.visible_fields(_fid(link) or -1) is None:
        out.append("%s: link_row_table_id %r does not exist in this tenant" % (o.where, link))
    return out


def _table_create_reasons(ctx, o):
    out = [] if str(o.payload.get("name") or "").strip() else ["%s: payload.name is required" % o.where]
    if "fields" in o.payload:   # T2517: judged by the route's own rule, so an approval never ends in a 422
        from fastapi import HTTPException
        from .router_rawdata import _initial_field_names
        try:
            _initial_field_names(o.payload["fields"])
        except HTTPException as e:
            out.append("%s: payload.fields: %s" % (o.where, e.detail["params"]["message"]))
    return out


def _field_destructive_reasons(ctx, o):
    """T2113: field.type_change / field.delete -- the object itself."""
    fid, out = _field_target_reasons(o)
    if fid is None:
        return out
    fdef = ctx.field_def(o.tid, fid) or {}
    if fdef.get("primary"):
        out.append("%s: field %d is the table's primary field -- it cannot be "
                   "%s (set another primary field first, in Raw Data)"
                   % (o.where, fid, "deleted" if o.kind == "field.delete" else "converted here"))
    if o.kind == "field.type_change":
        new_t = str(o.payload.get("type") or "").strip()
        if fdef.get("type") and fdef.get("type") == new_t:
            out.append("%s: field %d already has type %r -- nothing to change" % (o.where, fid, new_t))
    return out


def _field_meta_op_reasons(ctx, o):
    """T2116: field settings -- the field, its type, and the values."""
    from . import proposal_field_access
    return ["%s: %s" % (o.where, r) for r in _field_meta_reasons(ctx, o.tid, o.fields, o.target, o.payload)] \
        or proposal_field_access.reasons(ctx, o)


def _page_reasons(ctx, o):
    """Page existence: create needs none, save needs one."""
    out, op, kind, payload = [], o.op, o.kind, o.payload
    pid = str(o.target.get("pageId") or o.target.get("page_id") or "").strip()
    if not pid:
        out.append("%s: target.pageId is missing" % o.where)
    elif kind == "page.create" and op["endpoint"].endswith("/duplicate"):
        src = str(payload.get("from") or "").strip()
        if not src or not ctx.page_exists(src):
            out.append("%s: payload.from must name an existing page" % o.where)
        if ctx.page_exists(pid):
            out.append("%s: page %r already exists -- use page.save" % (o.where, pid))
    elif kind == "page.create" and ctx.page_exists(pid):
        out.append("%s: page %r already exists -- use page.save" % (o.where, pid))
    elif kind == "page.save" and not ctx.page_exists(pid):
        out.append("%s: page %r does not exist -- use page.create" % (o.where, pid))
    # T2115: the executor's POST refuses a duplicated widget id with a 422 -- say it
    # here, in the executor's own words, so the human never approves a dead proposal.
    if isinstance(payload, dict) and not op["endpoint"].endswith("/duplicate"):
        from .pageconfig_schema import _validate_unique_widget_ids
        dup_errs = []
        _validate_unique_widget_ids(payload, dup_errs)
        out.extend("%s: %s" % (o.where, e) for e in dup_errs)
    return out


def _record_collection_reasons(ctx, o):
    """T2263: the executor's PUT refuses a section id / widget key this write would
    share between two places -- say it at preview, in the PUT's own words. Judged
    on the payload layered onto the stored collection (the PUT merges by item id),
    and only twins the stored one does not already have count."""
    if not isinstance(o.payload, dict) or not hasattr(ctx, "stored_table_config"):
        return []
    from . import recordlayout_schema as R
    from .recordlayout_ids import new_duplicate_inner_id_errors
    if o.kind == "record_layout.save":
        coll, idk, merge, skind = "layouts", "layoutId", R.merge_record_layouts, "record_layout"
    else:
        coll, idk, merge, skind = "forms", "formId", R.merge_record_forms, "record_form"
    stored = ctx.stored_table_config(skind, o.tid) or {}
    import copy
    merged = merge(copy.deepcopy(o.payload), copy.deepcopy(stored))
    return ["%s: %s" % (o.where, e)
            for e in new_duplicate_inner_id_errors(merged, coll, idk, stored)]


def _page_delete_reasons(ctx, o):
    """T2228: a page.delete names a real, non-built-in page the DRAFT menu lists. An
    orphan (no entry) is not this op's: its undo is "put the entry back", and an
    orphan has none -- Health > unlinked pages deletes those in the panel."""
    from .tenant_paths import BUILTIN_PAGE_LABELS
    pid = str(o.target.get("pageId") or o.target.get("page_id") or "").strip()
    if not pid:
        return ["%s: target.pageId is missing" % o.where]
    if pid in BUILTIN_PAGE_LABELS:
        return ["%s: page %r is built in and cannot be deleted" % (o.where, pid)]
    if not ctx.page_in_draft_menu(pid):
        return ["%s: page %r is not in the draft menu -- an unlinked page is deleted under "
                "Health > Unlinked pages in the panel" % (o.where, pid)]
    return []


def _table_access_reasons(ctx, o):   # T2562
    from .proposal_access import reasons
    return reasons(ctx, o)


# kind -> the check that answers for it (T2153: was a chain of `if kind == ...`; the kinds
# are exclusive, so order between entries never mattered, only against the high-risk gate).
_KIND_CHECKS = {
    "row.update": _rows.field_reasons,
    "row.create": _rows.field_reasons, "row.update_many": _rows.field_reasons,
    "field.update": _field_update_reasons,
    "field.create": _field_create_reasons,
    "table.create": _table_create_reasons,
    "field.type_change": _field_destructive_reasons,
    "field.delete": _field_destructive_reasons,
    "field_meta.save": _field_meta_op_reasons,
    "table_access.save": _table_access_reasons,
    "page.create": _page_reasons,
    "page.save": _page_reasons,
    "page.delete": _page_delete_reasons,   # T2228
    "record_layout.save": _record_collection_reasons,   # T2263
    "record_form.save": _record_collection_reasons,     # T2263
    "automation.node": _automation_reasons,             # T2407
    "automation.create": _automation_reasons,           # T2407
    "template.apply": _template_reasons,                # T2407
}


def _semantic_reasons(prop, ctx):
    """Every reason this normalised proposal must be refused, in op order."""
    from .proposal_access import twice
    reasons = twice(prop["ops"])
    tables = {}   # tid -> {fid: field} | None (not in tenant) -- memoised per proposal

    def fields_of(tid):
        if tid not in tables:
            tables[tid] = ctx.visible_fields(tid)
        return tables[tid]

    for i, op in enumerate(prop["ops"]):
        where = "ops[%d] %s" % (i, op["kind"])
        kind, target, payload = op["kind"], op["target"], op["payload"]
        tid, fields = None, None

        # -- table boundary: every kind that names a table ----------------------
        if kind in _TABLE_KINDS:
            tid = _tid(target)
            if tid is None:
                reasons.append("%s: target.tableId is missing" % where)
                continue
            fields = fields_of(tid)
            if fields is None:
                reasons.append("%s: table %d does not exist in this tenant" % (where, tid))
                continue

        o = SimpleNamespace(where=where, kind=kind, target=target, payload=payload,
                            tid=tid, fields=fields, op=op)
        # -- T2113: the high-risk switch comes before the object's own checks ---
        if kind in HIGH_RISK_KINDS and not ctx.high_risk_enabled():
            reasons.append("%s: %s" % (where, HIGH_RISK_OFF_MSG))
        check = _KIND_CHECKS.get(kind)
        if check:
            reasons.extend(check(ctx, o))

        # -- the T2069 structure contract on what gets stored -------------------
        skind = _STRUCTURE_OF.get(kind)
        if skind and isinstance(payload, dict) and not op["endpoint"].endswith("/duplicate"):
            # T2164: page.save is judged against the page it overwrites -- a dead
            # field id already stored there is not this proposal's doing.
            stored = None
            if kind == "page.save" and hasattr(ctx, "stored_page"):
                stored = ctx.stored_page(str(target.get("pageId") or target.get("page_id") or "").strip())
            elif kind in ("record_layout.save", "record_form.save") and hasattr(ctx, "stored_table_config"):
                # T2225: a record card / form is judged against the one it overwrites
                # too -- a chart the designer saved on a text axis is not this proposal's.
                stored = ctx.stored_table_config(skind, _tid(target))
            errs = (ctx.structure_errors(skind, payload, stored) if stored is not None
                    else ctx.structure_errors(skind, payload))
            errs = _partial_errors(target, errs)
            for err in errs:
                reasons.append("%s: %s" % (where, err))
    return reasons


def _partial_errors(target, errs):
    """T2224: an op the server expanded from a partial one (target.partial, set by
    proposal_expand.expand_partial) is judged on the element it changes only --
    the rest of the config is the stored one, not this proposal's doing. A removal
    has nothing left to judge."""
    from .builder_partial import parts_of, under
    parts = parts_of(target)   # T2570: several elements of one page / card in one write
    if not parts:
        return errs
    return [e for e in errs if any(p.get("path") and under(e, p["path"]) for p in parts)]


def _field_meta_reasons(ctx, tid, fields, target, payload):
    """Why a field_meta.save op must be refused (T2116), as sentences.

    Three questions, each answered by an existing source rather than a rule
    invented here: is the field there and visible to this caller (the same
    visible_fields every other op uses); does each key APPLY to the field's
    type (field_meta_schema.KEY_FIELD_TYPES -- what the field editor enforces);
    and does each value SURVIVE the normaliser the route runs (a value it drops
    would be a proposal that reports success and changes nothing)."""
    from .field_meta_schema import (KEY_FIELD_TYPES, merge_entry_patch,
                                    _norm_field_meta_entry, validate_field_meta)
    fid = _fid(target.get("fieldId", target.get("field_id")))
    if fid is None:
        return ["target.fieldId is missing"]
    if fid not in fields:
        return ["field %d is not visible to this user in table %d" % (fid, tid)]
    out = []
    ftype = str((ctx.field_def(tid, fid) or {}).get("type") or "")
    for key, val in payload.items():
        allowed = KEY_FIELD_TYPES.get(key)
        if allowed and val not in (None, False) and ftype and ftype not in allowed:
            out.append("%s does not apply to a %s field (only %s)"
                       % (key, ftype, ", ".join(allowed)))
    merged = merge_entry_patch(ctx.field_meta_entry(tid, fid), payload)
    norm = _norm_field_meta_entry(merged) or {}
    for key, val in payload.items():
        if val is None or val is False or val == "" or val == [] or val == {}:
            continue   # an explicit "off": the normaliser dropping it is the point
        if key not in norm:
            out.append("%s=%r is not a valid value -- the panel would drop it" % (key, val))
    key = "field_%d" % fid
    out.extend(validate_field_meta({"fields": {key: norm}}) if norm else [])
    return out


def validate_proposal_semantic(prop, ctx, source=None, max_ops=50):
    """validate_proposal + the tenant/role/file/structure checks above.
    Returns the normalised proposal or raises ONE OpError listing every reason."""
    norm = validate_proposal(prop, source=source, max_ops=max_ops)
    reasons = _semantic_reasons(norm, ctx)
    if reasons:
        raise OpError("proposal rejected (%d reason%s):\n- %s"
                      % (len(reasons), "" if len(reasons) == 1 else "s", "\n- ".join(reasons)))
    return norm


class LiveContext:
    """The real answers, for a request: tenant boundary via
    require_table_in_tenant (NOT the batched filter -- it admits the identity
    table, T723 S0), role via ai_common.visible_fields, files via the page
    routers' own path helpers, structure via builder_schema. Imports are local
    so proposal.py itself stays importable without FastAPI."""

    def __init__(self, current):
        self.current = current
        self._catalog = {}

    def visible_fields(self, tid):
        """{fid(int): field} for the caller, or None when the table is not theirs."""
        if tid in self._catalog:
            return self._catalog[tid]
        from fastapi import HTTPException
        from .tenant_context import require_table_in_tenant
        from .ai_common import _fetch_schema, visible_fields
        try:
            require_table_in_tenant(int(tid), self.current["tenant_id"])
        except HTTPException:
            self._catalog[tid] = None
            return None
        _name, fields = _fetch_schema(int(tid))
        out = {}
        for f in visible_fields(fields, self.current, int(tid)):
            fid = _fid(f.get("id"))
            if fid is not None:
                out[fid] = f
        self._catalog[tid] = out
        return out

    def page_exists(self, page_id):
        from .router_pageconfig import page_missing
        return not page_missing(page_id, self.current.get("tenant_id"))

    def page_in_draft_menu(self, page_id):
        """T2228: does the DRAFT menu list this page (unlinked_pages._draft_menu_ids)?"""
        from .unlinked_pages import _draft_menu_ids
        return str(page_id) in _draft_menu_ids(self.current.get("tenant_id"))

    def high_risk_enabled(self):
        """T2113: the tenant switch `high_risk_ops` (ai.json, default OFF)."""
        from . import ai_settings
        return bool(ai_settings.load(self.current.get("tenant_id")).get("high_risk_ops"))

    def high_risk_connector_enabled(self):
        """T2227: may an OWNER's designer connector apply those ops itself? Both
        switches (`high_risk_ops` AND `high_risk_connector`, ai.json, default OFF)."""
        from . import ai_settings
        cfg = ai_settings.load(self.current.get("tenant_id"))
        return cfg.get("high_risk_ops") is True and cfg.get("high_risk_connector") is True

    def field_def(self, tid, fid):
        """The Baserow field definition (type, primary, options...) of a field
        already known to be in the tenant and visible, or None."""
        from .baserow_admin import _br_j
        try:
            d = _br_j("/api/database/fields/%d/" % int(fid))
        except Exception:
            return swallowed("proposal.field_def", None, field=fid)
        return d if isinstance(d, dict) and int(d.get("table_id") or 0) == int(tid) else None

    def field_meta_entry(self, tid, fid):
        """T2116: the field's CURRENT settings entry, as the panel reads it
        (normalised), or {} when there is none."""
        from .router_recordform import _fm_path
        from .atomic_json import read_json_or_empty
        from .field_meta_schema import normalize_field_meta
        cfg = normalize_field_meta(read_json_or_empty(_fm_path(int(tid), self.current.get("tenant_id"))), tid)
        return (cfg.get("fields") or {}).get("field_%d" % int(fid)) or {}

    def stored_page(self, page_id):
        """T2164: the DRAFT config page.save writes over (what the designer
        edits), or None. Read the way the save route reads it."""
        from .router_pageconfig import _path
        from .atomic_json import read_json_or_empty
        from .tenant_paths import NS_DRAFT, NS_LIVE
        if not page_id:
            return None
        tenant = self.current.get("tenant_id")
        for ns in (NS_DRAFT, NS_LIVE):   # no draft yet -> the designer starts from live
            try:
                cfg = read_json_or_empty(_path(page_id, tenant, ns))
            except Exception:
                return swallowed("proposal.stored_page", None, page=page_id)
            if isinstance(cfg, dict) and cfg:
                return cfg
        return None

    def stored_table_config(self, skind, table_id):
        """T2225: the DRAFT record layouts / forms record_layout.save /
        record_form.save writes over (live when there is no draft yet), or None."""
        from .atomic_json import read_json_or_empty
        from .tenant_paths import NS_DRAFT, NS_LIVE
        if table_id is None:
            return None
        if skind == "record_layout":
            from .router_recordlayout import _path
        elif skind == "record_form":
            from .router_recordform import _path
        else:
            return None
        tenant = self.current.get("tenant_id")
        for ns in (NS_DRAFT, NS_LIVE):
            try:
                cfg = read_json_or_empty(_path(int(table_id), tenant, ns))
            except Exception:
                return swallowed("proposal.stored_table_config", None, table=table_id)
            if isinstance(cfg, dict) and cfg:
                return cfg
        return None

    def structure_errors(self, skind, payload, stored=None):
        from . import builder_schema
        from .builder_stored_errors import drop_preexisting_kind_errors
        catalog = builder_schema.build_catalog(
            self.current, builder_schema.table_ids_in(skind, payload))
        builder_schema.tolerate_stale_fields(skind, catalog, stored)   # T2164
        from . import builder_partial   # T2224: what a $preserved marker stands for is not judged
        errs = builder_partial.validate_strict(skind, payload, catalog).get("errors") or []
        return drop_preexisting_kind_errors(skind, errs, catalog, stored)   # T2225
