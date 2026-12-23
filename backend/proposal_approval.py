# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/proposal_approval.py -- T2476 (R2-43, second Gemini audit 2026-12-18): a
# HIGH-RISK proposal is applied by a connector only after a PERSON approved it in the panel.
#
# Until T2476 the connector's edablo_apply read the object's name from GET .../impact and
# sent it back as confirm_name, with confirm and confirm_destructive it set itself. All
# three travel through the model, so an assistant steered by text in a record or an
# attachment (indirect prompt injection) could confirm its own table.delete. The flags
# still guard against a slip; they prove nothing about a person.
#
#   approve()  POST /api/ai-builder/proposals/{pid}/approve -- session only (a token is
#              refused: this is the step outside the assistant's channel). A workspace
#              owner, or the person the connector acts for. Both tenant switches on. A
#              proposal with a destructive op needs the object's name typed (rule c of
#              T2113). Stored on the row for ai_proposals.APPROVAL_MINUTES.
#   take()     called by set_status for `applying` from a token: one compare-and-set
#              (unused, not expired -> used). Returns the name the APPROVER typed, which
#              the route then checks against the object's current name INSTEAD of whatever
#              the token sent. No approval -> 403 `approval_required` with the page link.
#
# Applying on the proposal's page (a person's session) and the connector's undo are as
# before. The route functions live in router_ai_builder; its helpers are read through the
# module at call time (no import cycle, and the tests fake them there).
from fastapi import HTTPException

from . import ai_backup, ai_proposals
from .proposal import high_risk_op


def take(tid, pid):
    from . import router_ai_builder as rb
    appr = ai_proposals.consume_approval(tid, pid)
    if not appr:
        url = rb._preview_url_static(pid)
        raise HTTPException(403, {"code": "approval_required", "preview": url,
                            "message": "Not applied: a high-risk proposal is applied by a connector "
                            "only after a person approved it in the panel. Ask the user to open %s, "
                            "check what it does and click \"Approve for the assistant\" "
                            "(good for %d minutes, one apply); then call again."
                            % (url, ai_proposals.APPROVAL_MINUTES)})
    return appr.get("name") or ""


def approve(pid, body, current):
    from . import router_ai_builder as rb
    if rb._token_id(current):
        raise HTTPException(403, "A proposal is approved by a person signed in to the panel, never "
                                 "with a token: " + rb._preview_url_static(pid))
    rb._require(current)
    tid = rb._tenant(current)
    row = ai_proposals.get(tid, pid)
    if not row:
        raise HTTPException(404, "No such proposal in this workspace")
    prop = row.get("proposal") or {}
    if not (high_risk_op(prop) or row.get("risk") == "high"):
        raise HTTPException(400, "Only a high-risk proposal needs an approval.")
    if not row.get("token_id"):
        raise HTTPException(400, "No connector waits for this proposal -- apply it on this page.")
    from .permissions import effective_role
    if effective_role(current) != "owner" and (row.get("created_by") or "") != rb._login(current):
        raise HTTPException(403, "A high-risk proposal is approved by a workspace owner or by the "
                                 "person whose assistant proposed it.")
    from . import proposal_access   # T2562: who sees a table has its own switch, and the owner alone decides
    if proposal_access.governs(prop):
        why = proposal_access.connector_refusal(current, pid)
        if why:
            raise HTTPException(403, why)
    elif not rb.LiveContext(current).high_risk_connector_enabled():
        raise HTTPException(403, "Not approved: the connector may apply high-risk changes only when "
                                 "the owner allows it under Workspace > AI. Apply it on this page instead.")
    if row.get("status") not in ("proposed", "failed"):
        raise HTTPException(409, "This proposal no longer waits (it is %s)." % row.get("status"))
    name = None
    if high_risk_op(prop):
        want = ai_backup.object_name(prop)
        if not want:
            raise HTTPException(409, "The field or table this proposal acts on no longer exists.")
        name = str((body or {}).get("confirm_name") or "").strip()
        if name != str(want).strip():
            raise HTTPException(400, {"code": "confirm_name", "expected": want, "message":
                                "Type the exact name of the %s to confirm: \"%s\"."
                                % ("table" if high_risk_op(prop)["kind"] == "table.delete" else "field", want)})
    try:
        out = ai_proposals.approve(tid, pid, by=rb._login(current), name=name,
                                   minutes=ai_proposals.APPROVAL_MINUTES)
    except KeyError:
        raise HTTPException(404, "No such proposal in this workspace")
    if not out:
        raise HTTPException(409, "This proposal no longer waits.")
    rb._audit(current, pid, "approved", out)
    rb.sse_manager.push_tenant_event(tid, "proposal")
    return out
