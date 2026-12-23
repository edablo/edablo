# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/proposal_checks_flow.py -- the semantic checks of the automation and template ops
# (T2407), moved out of proposal.py (T2562: it sat at its size cap). proposal._KIND_CHECKS
# calls them; the contract is that of every check there: (ctx, o) -> [reasons].


def _automation_reasons(ctx, o):
    """T2407: automation.node / automation.create carried any payload with risk
    `low`. The routes they call re-check at apply time (table in tenant, step
    address); asking the same here refuses the proposal before a person is shown
    it as harmless."""
    from .proposal import _tid
    payload = o.payload if isinstance(o.payload, dict) else {}
    service = payload.get("service")
    if not isinstance(service, dict):
        return []
    out = []
    if service.get("table_id") is not None:
        tid = _tid({"tableId": service.get("table_id")})
        if tid is None or ctx.visible_fields(tid) is None:
            out.append("%s: service.table_id is not a table of this tenant" % o.where)
    if "url" in service:
        from .automation_url_guard import StepUrlRefused, check_step_url, own_base_of
        try:
            check_step_url(service.get("url"), own_base=own_base_of(
                (getattr(ctx, "current", None) or {}).get("tenant_id")))
        except StepUrlRefused as exc:
            out.append("%s: %s" % (o.where, exc))
    return out


def _template_reasons(ctx, o):
    """T2407: every table a template mapping names must be the tenant's."""
    from .proposal import _tid
    payload = o.payload if isinstance(o.payload, dict) else {}
    tables = (payload.get("mapping") or {}).get("tables") if isinstance(payload.get("mapping"), dict) else None
    out = []
    for key, raw in (tables.items() if isinstance(tables, dict) else []):
        tid = _tid({"tableId": raw})
        if tid is None or ctx.visible_fields(tid) is None:
            out.append("%s: mapping table %r is not a table of this tenant" % (o.where, key))
    return out
