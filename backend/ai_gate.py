# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/ai_gate.py -- T1753 S4: ONE permission gate for every AI feature.
#
# Before this module the nine AI endpoints carried six different gates, written
# at six different times, and the differences were not decisions -- they were
# the state of the codebase on the day each endpoint was added. The audit of
# 2026-09-19 found two of them wrong in the same way: a button rendered for the
# `designer` capability calling a backend that demanded `owner`, so the feature
# looked available and answered 403 (T1746 pt. 2 for the automation formula
# assist, T1747 pt. 1 for Help). A matrix in one file is how that stops being a
# thing you can get wrong one endpoint at a time.
#
# The matrix (the maintainer's decisions of 2026-09-19, recorded in T1750/T1753):
#
#   feature                     may call it              why
#   --------------------------- ------------------------ ----------------------
#   nl-filter                   any signed-in user       reads what the user can already see
#   operator                    any signed-in user       T1755: the first AI aimed at END USERS.
#                                                        Proposes a VIEW of rows they can already
#                                                        see; writes nothing by itself.
#   text-assist                 any signed-in user       rewrites text the user typed
#   fill-fields                 any signed-in user *     * plus the per-field opt-in, fail-closed
#   article-suggest             any signed-in user *     * plus the per-widget opt-in, fail-closed
#   formula-assist              owner or designer        it is part of the field editor
#   formula-explain             owner or designer        same surface
#   record-text-assist          owner or designer        T2651: writes the Text of a record card; part of
#   record-text-explain         owner or designer        the layout designer, same bar as formula-assist
#   automation-formula-assist   owner or designer        parity with editing the automation (T1746)
#   automations-generate        owner or designer        already what router_automations enforced
#   help-ask                    owner or designer        + a per-user daily limit (T1747)
#   builder_mcp                 owner or designer        T2072: the customer's own Claude proposing
#                                                        STRUCTURE through the connector (token scope
#                                                        designer). Costs us nothing (the model is
#                                                        theirs) -- counted for activity and capped by
#                                                        features.builder_mcp.user_daily_calls.
#   builder_chat                owner or designer        T2107: the in-panel assistant -- the SAME tools
#                                                        and the same proposal store as builder_mcp, but
#                                                        the model is OURS (server API key), so it costs
#                                                        money; one ai_usage row per message.
#   data_chat                   any signed-in user *     T2134 (H2): the same assistant in "Ask" mode --
#                                                        it READS data the user can already open, with
#                                                        read tools bound to them (T2133). * plus the
#                                                        tenant switch ai.json `data_chat` (default OFF),
#                                                        checked by router_ai_chat; budget = the tenant's
#                                                        one AI budget, no separate limit unless ai.json
#                                                        sets features.data_chat.
#
# The two starred rows are the ones to read carefully. `ai_allowed` returning
# True for them does NOT mean the call is allowed: both features are OFF by
# default and their real gate is a per-field / per-widget opt-in that the
# ENDPOINT still checks (permissions_aisuggest, the ai_fill overlay). This
# module answers "does this ROLE get to use this feature at all"; it is not a
# second place to express the opt-in, and moving the opt-in here would turn a
# fail-closed switch into a role test. Hence: any gate here is necessary,
# never sufficient.
#
# Real identity throughout: every predicate below routes to permissions.py,
# where effective_role ignores View-As. Previewing a role never grants AI.

from fastapi import HTTPException

from . import ai_usage, edablo_mode
from .permissions import can_admin_workspace
from .tenant_settings import can_edit_schema


def _any_signed_in(_current):
    """The Depends(get_current_user) that every endpoint already carries IS the
    check -- there is no anonymous caller to refuse here. Spelled out as a
    named predicate so the matrix has no blank cells: an empty cell reads as
    "nobody got round to it", and this one is a decision."""
    return True


# owner-or-designer, reused rather than re-derived. permissions.can_admin_workspace
# is exactly `owner or designer` and its docstring lists what it must NOT be
# stretched to cover: Users, Roles, API access, Recovery -- the surfaces that
# GRANT capability or write production rows. Everything in this matrix is a
# window: it reads the tenant's schema or the product's own documentation and
# writes nothing. If a future AI feature does write, it does not join this row.
_owner_or_designer = can_admin_workspace

FEATURES = {
    "nl-filter":                 _any_signed_in,
    "operator":                  _any_signed_in,
    "text-assist":               _any_signed_in,
    "fill-fields":               _any_signed_in,
    "article-suggest":           _any_signed_in,
    "formula-assist":            can_edit_schema,
    "formula-explain":           can_edit_schema,
    "record-text-assist":        can_edit_schema,
    "record-text-explain":       can_edit_schema,
    "automation-formula-assist": _owner_or_designer,
    "automations-generate":      _owner_or_designer,
    "help-ask":                  _owner_or_designer,
    "builder_mcp":               can_edit_schema,
    "builder_chat":              can_edit_schema,
    "data_chat":                 _any_signed_in,
}

# What a refused caller is told. Deliberately about the FEATURE, never about
# ownership: "Owner only" was the audit's example of a message that answers a
# question the user did not ask.
_DENIED = {
    "formula-assist":            "Formula help is available to designers and owners.",
    "formula-explain":           "Formula help is available to designers and owners.",
    "record-text-assist":        "Help with the text of a record card is available to designers and owners.",
    "record-text-explain":       "Help with the text of a record card is available to designers and owners.",
    "automation-formula-assist": "Automation formula help is available to designers and owners.",
    "automations-generate":      "Generating automations is available to designers and owners.",
    "help-ask":                  "The help assistant is available to designers and owners.",
    "builder_mcp":               "The AI builder is available to designers and owners.",
    "builder_chat":              "The AI assistant is available to designers and owners.",
}


_NO_KEY_EXEMPT = ("builder_mcp",)     # the connector: the customer's model, not our key


def ai_allowed(current, feature):
    """May this user use this AI feature at all? ROLE only -- no budget, no
    kill-switch, no per-widget opt-in (see the module header).

    An UNKNOWN feature is False, not True: a typo in a feature name must fail
    closed, and the matrix above is the list of features that exist."""
    check = FEATURES.get(str(feature))
    if check is None:
        return False
    return bool(check(current))


def require_ai(current, feature, tenant_id=None):
    """The single line an AI endpoint runs before it spends money.

    Order matters and is not arbitrary: ROLE first (403 -- you may not use this
    at all), then the workspace kill-switch (403 -- it is off for everyone; T1889),
    then the budget (429 -- it is on, you may, but it is spent for today).
    Checking the budget first would tell a user who is not allowed to use the
    feature how much of it their colleagues used."""
    if not ai_allowed(current, feature):
        raise HTTPException(
            status_code=403,
            detail=_DENIED.get(str(feature), "This AI feature is not available for your role."))
    from . import public_demo   # T2386: no AI spend on anonymous demo traffic
    if public_demo.is_public(tenant_id or (current or {}).get("tenant_id")):
        raise HTTPException(status_code=403, detail="AI features are switched off in the public demo.")
    # T2339 self-hosted: no key in the installation's .env -> one readable 409
    # naming the fix, BEFORE the kill-switch (turning AI on in Workspace > AI would
    # not help). builder_mcp is exempt: its model is the customer's own Claude, it
    # never needs our key. Multi keeps its order and its 501 untouched.
    if edablo_mode.is_self_hosted() and str(feature) not in _NO_KEY_EXEMPT:
        from .anthropic_client import is_configured, no_key_error
        if not is_configured():
            raise no_key_error()
    ai_usage.check_limits(current, str(feature), tenant_id=tenant_id)
