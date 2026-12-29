# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/permissions.py -- E4 server-side permission enforcement (foundation).

Pure, dependency-light helpers for deciding whether a role may access a widget,
based on the page-config envelope's ``shared.permissions`` (enveloped data
widgets) or the flat ``config`` (stat / text / section_header). These MIRROR the
client-side gate in InterfaceCanvas.jsx exactly, so server enforcement never
diverges from what the UI already hides. Defense-in-depth: the UI gate stays;
the server adds teeth.

Slice 0 (E4): foundation only -- nothing here is wired into request handlers.
"""
from .roles_pool import pool_index, is_pool_role  # T65 opaque slots

# Re-exported, not used here: test_link_filter_namespace and callers reach these
# as `permissions.NS_LIVE` / `permissions.page_configs_dir` (T1179 S3 kept the
# namespace stable rather than making every caller learn the new module).
from .tenant_paths import page_configs_dir, NS_DRAFT, NS_LIVE   # noqa: F401
from .pageconfig_schema import (iter_widgets as _iter_widgets_any,
                               iter_section_bodies, is_v3)   # T1141: the v3 section cascade

# T1179 S3: permissions.py was 1908 lines. It is now the CORE -- row/field/widget
# gates and the capability model -- over three modules holding the halves it used
# to inline. These are RE-EXPORTS, not decoration: twenty routers, pdf_render and
# a dozen regression tests reach these names through `permissions`, so a split
# that moved them out of this namespace would break callers that never asked for
# it. permissions_common comes first because the other two stand on it.
from .permissions_common import (                                # noqa: F401
    _field_meta_fields, _find_section_by_id, _find_widget, _iter_page_widgets,
    _load_page_config, _page_path, _widget_column_maps, _widget_perms,
    can_access_widget, can_design, capabilities, coerce_roles,
    effective_roles, gate_roles, interface_namespace, _FM_CACHE,
    gate_namespace, refuse_unreadable,                           # T2232 / T1422
    can_build, view_as_preview,                                  # T2416
)
from .table_access import hidden_tables   # T2517
from .widget_tables import all_closed   # T2561
from .recordlayout_perms import (                                # noqa: F401
    _layouts_in_scope, _forms_in_scope, _record_layout_widget, record_layout_widgets,
    _record_layout_section_perms, is_record_widget_accessible,
    _strip_widget_zone, strip_record_layouts_for_role,
)
# T1266: the fail-CLOSED AI-suggest gate moved out (opposite polarity to this
# file, see permissions_aisuggest). Re-exported so callers keep their import.
from .permissions_aisuggest import ai_suggest_enabled_for_request   # noqa: F401
from .permissions_linkfilter import (                                # noqa: F401
    _link_filter_has_conditions, _field_link_filter, _link_filter_local,
    _widget_drop_entry, _link_filter_drop, _and_link_filters,
    _resolve_dynamic_filter_values, _collect_dynamic_filter_refs,
    _source_row_values, link_filter_for_request, _NEGATIVE_OPS,
)




def validate_role_list(value):
    """Strict WRITE-side validation (T56). ``value`` is a list of role strings.
    Returns a deduped, canonically-ordered list, or None when empty or when any
    entry is not a valid role -- reject unknown roles from clients rather than
    silently dropping them (the lenient drop is coerce_roles, for reads)."""
    if not isinstance(value, list):
        return None
    cleaned = []
    seen = set()
    for r in value:
        rr = r.strip().lower() if isinstance(r, str) else None
        if not is_pool_role(rr):
            return None
        if rr not in seen:
            seen.add(rr)
            cleaned.append(rr)
    if not cleaned:
        return None
    cleaned.sort(key=pool_index)
    return cleaned




def preview_roles(current):
    """The role SET the UI is currently SHOWING (T889): effective_roles, except
    that an owner with an active View-As preview gets the previewed slot set
    (``session['view_as']``, written by router_system.set_view_as) instead --
    the same ``ui_roles`` derivation /me hands the frontend. Only ever NARROWS:
    view_as is honored solely for a real owner and set_view_as never stores
    'owner' in it, so no gate can widen through this path. Use for PRESENTATION
    (what a rendered document shows -- e.g. pdf_render._pdf_roles). Since T1857
    the data/interface gates judge by the same set (gate_roles); admin gates
    stay on effective_roles."""
    return gate_roles(current)   # T1857: one derivation, shared with the data gates


def effective_role(current):
    """Backward-compat SINGLE-role view for the many owner-gates that test
    ``effective_role(current) != 'owner'``. Returns 'owner' when the user holds
    the owner tag, else a representative non-owner slot (stable via pool order;
    cosmetic, NOT privilege — opaque slots have no rank). New membership
    gates must use effective_roles() (the set) -- a single representative role
    cannot answer "is role X among the user's roles" for a multi-role user."""
    roles = effective_roles(current)
    if not roles:
        # truly empty/garbage -> preserve the legacy raw scalar (gates do != 'owner')
        if isinstance(current, dict):
            user = current.get('user')
            if isinstance(user, dict) and user.get('role'):
                return user.get('role')
            return current.get('role')
        return None
    if 'owner' in roles:
        return 'owner'
    return sorted(roles, key=pool_index)[-1]




def can_develop(current):
    """T63 -- may this request drive DEVELOPER tools (live server
    telemetry)? TRUE iff the user has the developer capability AND the active
    tenant is the dev / sandbox tenant. The dev-tenant gate keeps the developer
    capability inert outside the dev/sandbox tenant (a client tenant never stores
    developer=true anyway). View-As is irrelevant (capabilities ignores it)."""
    import os
    from .tenant_manager import is_dev_tenant      # local import: tenant_manager is heavier
    if not isinstance(current, dict):
        return False
    if not capabilities(current).get("developer"):
        return False
    if is_dev_tenant(current.get("tenant_id")):
        return True
    # T84 (beta dev-tools): the developer capability ALSO unlocks on the BETA build —
    # the DEV serving tree (PANEL_ENV=dev, :8083) reached via the edablo_channel cookie
    # while serving a REAL tenant on its own host (e.g. northwind.example.com). This lets the
    # platform developer read the server telemetry from a
    # client tenant's beta session without switching to dev.example.com. Still gated on
    # the `developer` capability, which a client owner never carries, so merely entering
    # beta cannot unlock platform code. The LIVE build (PANEL_ENV=live, :8082) never
    # matches, so nothing changes off-beta.
    return os.environ.get("PANEL_ENV") == "dev"






def can_admin_workspace(current):
    """T1151 (the maintainer, 2026-08-26) -- may this request reach the Workspace surfaces
    that answer "what is happening in this tenant and where does it come from"?
    TRUE for the owner or for the `designer` capability (developer implies
    designer via capabilities()).

    Covers: Databases (Raw Data), Snapshots, Automations, Webhooks.

    Does NOT cover, and must not be reused for: Users and Roles (they GRANT
    capabilities, so a designer gated on this would be one click from granting
    themselves anything), API access (mints a native Baserow token that is
    owner-equivalent in the workspace and bypasses this module entirely -- no
    field gate, no validate.py, no audit), and Recovery (writes rows back into
    live data). Those four stay on the owner gate. The split is the maintainer's, and the
    reason is escalation, not seniority: everything above is a WINDOW onto the
    tenant, everything excluded CHANGES WHO MAY SEE IT or writes production rows.

    Real identity, like every gate here: effective_role ignores View-As and
    capabilities() never consulted it in the first place."""
    return can_build(current)   # T2416: the one builder gate
















def _v3_section_perms(cfg, widget_id):
    """T1141: perms of the v3 SECTION holding widget_id, or None when the page
    has no such section (legacy shape, or an id that is not in any of them).

    The allowlist is read straight off `sec.header`, the very keys the section's
    Access tab writes (VisibilityTab -> patchSectionHeader), which is also how
    strip_record_layouts_for_role reads a record section -- one vocabulary for
    both surfaces rather than a page dialect and a record dialect.

    Returns a dict even when the section carries no restriction: "resolved, no
    allowlist" and "could not resolve" are different answers, and can_access_widget
    already treats an empty perms dict as "everyone". First match wins, mirroring
    _governing_view_perms -- a widget id is unique within a page config.
    """
    if not is_v3(cfg):
        return None
    wid = str(widget_id)
    for sec, body in iter_section_bodies(cfg):
        if body.get('kind') == 'full_bleed':
            w = body.get('widget')
            found = isinstance(w, dict) and _wid_of(w) == wid
        else:
            found = any(isinstance(w, dict) and _wid_of(w) == wid
                        for w in (body.get('layout') or []))
        if not found:
            continue
        hdr = sec.get('header') if isinstance(sec.get('header'), dict) else {}
        return {k: hdr[k] for k in ('ownerOnly', 'visibleTo') if k in hdr}
    return None


def _wid_of(w):
    """The id a widget answers to, across the three keys the shapes use."""
    return str(w.get('id') or w.get('widgetId') or w.get('i') or '')


def _governing_section_perms(cfg, widget_id):
    # F8: perms of the section_header governing widget_id (nearest preceding
    # section_header by (y, x) within the SAME view layout), or None. Lets a
    # section-level visibleTo/ownerOnly cascade to every widget under it.
    #
    # T1141 (verification, 2026-08-24): the paragraph above describes the shape
    # this resolver was written for, and that shape no longer exists. A v3 page
    # holds sections as CONTAINERS (views[].sections[].header) and carries no
    # `section_header` WIDGET at all -- zero across every tenant's page_configs
    # -- so the scan below matched nothing and this function answered None for
    # every widget on every page. Nothing failed: the section Access tab kept
    # saving header.visibleTo, the help text kept promising the gates multiply,
    # and the data endpoint kept answering 200 to a role the section shut out.
    # A cascade that resolves nothing is indistinguishable from one that allows
    # everything, which is why it went unnoticed through F8, T861 and T1141 S1.
    # The v3 branch therefore comes FIRST and the legacy scan stays underneath
    # it for configs that really are flat (nothing migrates; iter_widgets keeps
    # both shapes alive for the same reason).
    if not isinstance(cfg, dict):
        return None
    v3 = _v3_section_perms(cfg, widget_id)
    if v3 is not None:
        return v3
    wid = str(widget_id)
    layouts = []
    pviews = cfg.get('views')
    if isinstance(pviews, list):
        for pv in pviews:
            if isinstance(pv, dict) and isinstance(pv.get('layout'), list):
                layouts.append(pv['layout'])
    for key in ('widgets', 'items'):
        arr = cfg.get(key)
        if isinstance(arr, list):
            layouts.append(arr)
    for layout in layouts:
        ws = [w for w in layout if isinstance(w, dict)]
        if not any(str(w.get('id') or w.get('widgetId') or '') == wid for w in ws):
            continue
        active = None
        for w in sorted(ws, key=lambda x: (x.get('y', 0) or 0, x.get('x', 0) or 0)):
            if w.get('type') == 'section_header':
                active = w
            elif str(w.get('id') or w.get('widgetId') or '') == wid:
                return _widget_perms(active) if active is not None else None
    return None


def _governing_view_perms(cfg, widget_id):
    """T861: perms of the page VIEW that holds widget_id, or None if unresolvable.

    A page view (the tab strip above the canvas) carries the same
    {visibleTo, ownerOnly} allowlist a section header does, so a widget sitting
    inside a view no role may open must be no more reachable than one inside a
    restricted section. Without this the view gate is screen-deep: every data
    endpoint still answers, and build_documents happily exports the view to PDF
    for a role that cannot open it on screen.

    Pre-T861 configs spell the allowlist `roles` -- the panel wrote that key and
    NOTHING on either side ever read it. Accept it as visibleTo (mirroring
    utils/roles.viewPerms) so an old restriction starts biting rather than
    reading as "no restriction at all".
    """
    if not isinstance(cfg, dict):
        return None
    wid = str(widget_id)
    for view in (cfg.get('views') or []):
        if not isinstance(view, dict):
            continue
        # Descend ONE view through the same single source of truth the rest of
        # this module uses (_iter_widgets_any -> pageconfig_schema.iter_widgets),
        # so v3 sections and legacy flat layouts are both covered here for free.
        probe = {'_v': cfg.get('_v'), 'views': [view]}
        if not any(str(w.get('id') or w.get('widgetId') or w.get('i') or '') == wid
                   for w in _iter_widgets_any(probe)):
            continue
        vt = view.get('visibleTo')
        if not isinstance(vt, list):
            vt = view.get('roles')
        return {'visibleTo': vt if isinstance(vt, list) else None,
                'ownerOnly': bool(view.get('ownerOnly'))}
    return None


def _view_perms(view):
    """{visibleTo, ownerOnly} of a page VIEW; pre-T861 configs spell the list
    `roles` (same reading as _governing_view_perms)."""
    vt = view.get('visibleTo') if isinstance(view, dict) else None
    if not isinstance(vt, list):
        vt = view.get('roles') if isinstance(view, dict) else None
    return {'visibleTo': vt if isinstance(vt, list) else None,
            'ownerOnly': bool(view.get('ownerOnly')) if isinstance(view, dict) else False}


def _section_and_view(cfg, section_id):
    """(section, view) for a v3 SECTION id, or None. _find_section_by_id returns
    the section alone; the gates need the view that holds it as well."""
    if not isinstance(cfg, dict) or section_id is None:
        return None
    sid = str(section_id)
    for view in (cfg.get('views') or []):
        if not isinstance(view, dict):
            continue
        for sec in (view.get('sections') or []):
            if isinstance(sec, dict) and str(sec.get('id')) == sid:
                return sec, view
    return None


def is_widget_accessible(current, page_id, widget_id):
    """Server-side read/write gate for a widget-scoped request.

    Allow (True) when:
      * no widget context is supplied (page_id/widget_id absent, or one of the
        panel's placeholders) -> the table reach, the field strip and the row
        boundary judge the read;
      * the user REAL role passes can_access_widget for the resolved perms.
    Deny (False) when the perms exclude the role, or (T2444) when the id names
    nothing this role can open; 503 when the page config will not read. A real owner in View-As is judged as the previewed role set (gate_roles, T1857).

    Three allowlists compose here, each able to deny on its own: the widget's
    own perms, its section header's (F8) and, since T861, its page VIEW's.
    """
    if not page_id or not widget_id:
        return True
    from .widget_context import names_no_widget
    # T1953: the sidebar gates (section/entry visibleTo + ownerOnly) count too --
    # an owner-only page id (northwind Prv, Offers) used to unlock a data read for any
    # role, while the page config itself already answered 403.
    from .table_reach import nav_page_blocked
    if nav_page_blocked(current, page_id):
        return False
    if names_no_widget(page_id, widget_id):
        return True          # a placeholder (the table id, __linked__): no widget is claimed
    # T2232: the page as the viewer has it -- the draft in a designer's View-As
    # (gate_namespace), live for everybody else (None = the historic live path).
    ns = gate_namespace(current)
    tid = (current or {}).get('tenant_id')
    cfg = _load_page_config(page_id, tid) if ns == NS_LIVE else _load_page_config(page_id, tid, ns)
    from . import widget_context as _wc
    from .table_reach import unrestricted
    if cfg is None:
        _wc.refuse_if_unreadable(page_id, tid, ns)   # T2444: there, but will not read -> 503
    verdict = _page_widget_verdict(gate_roles(current), cfg, widget_id)   # T1857: View-As narrows
    if verdict is not None:
        return verdict
    if unrestricted(current):
        return True          # an owner, or a designer looking at something unpublished
    # T2444: an id the named page does not hold used to answer "allow". Nearly all
    # of them are real (a record card's widget); one that is found nowhere, or only
    # where this role may not go, is refused.
    return bool(_wc.locate(current, page_id, widget_id))


def _page_widget_verdict(roles, cfg, widget_id):
    """True / False for a widget or section of THIS page config, None when the
    page holds no such id."""
    if cfg is None:
        return None
    w = _find_widget(cfg, widget_id)
    if w is None:
        # T2147 (S-15): a SECTION id is a widget id too -- a header button and a
        # header filter both send it (T1144, T1960). Judge it by its own header
        # allowlist and its page view's.
        hit = _section_and_view(cfg, widget_id)
        if hit is None:
            return None
        sec_d, view_d = hit
        hdr = sec_d.get('header')
        return (can_access_widget(roles, hdr if isinstance(hdr, dict) else {})
                and can_access_widget(roles, _view_perms(view_d)))
    if not can_access_widget(roles, _widget_perms(w)):
        return False
    sec = _governing_section_perms(cfg, widget_id)  # F8: inherit section header perms
    if sec is not None and not can_access_widget(roles, sec):
        return False
    view = _governing_view_perms(cfg, widget_id)    # T861: inherit page-view perms
    return view is None or can_access_widget(roles, view)


# ── T838: the OPERATION gate, and the context it needs to mean anything ──────
#
# is_widget_accessible answers "may this role see this widget". It does NOT answer
# "may this role run THIS operation on it", and -- more importantly -- it opens
# with `if not page_id or not widget_id: return True`, which is right for a read
# that legitimately has no page (Raw Data) and wrong for anything that treats the
# result as a permission. Both values come FROM THE CLIENT, so a caller that omits
# them skips the gate; a per-operation check stacked on top would inherit exactly
# that bypass and be the server-side twin of a UI chip that secures nothing.
#
# So the operation gate comes in two halves, and both must hold:
#   1. resolve_op_context -- does the request actually IDENTIFY something? An
#      export whose context resolves to no widget is not "unknown, allow", it is
#      one of three known shapes, and anything else is refused.
#   2. widget_op_allowed -- given a resolved widget, the same predicate the client
#      uses (ViewRouter.applyOpRoleGates -> canSeeByPerms), so the server denies
#      exactly what the UI hides.

# A widget id the page config will never contain. TableGrid falls back to
# String(tableId) when it has no widget, and ListPanel passes the literal
# '__linked__' -- neither resolves, which is why "did not resolve" must be a
# CLASSIFICATION and not a free pass.
RAW_PAGE_ID = '__raw'


def resolve_op_context(current, page_id, widget_id, scoped=False, draft=False,
                      record_table_id=None):
    """Which of the three legitimate shapes is this widget-scoped request?

    -> ('widget', w)   the pair names a real widget in the page config; the
                       operation gate below can run against it.
    -> ('record', [w]) the widget lives in a RECORD LAYOUT (T1243). A LIST: every
                       layout carrying that id answers and ANY denial denies (the
                       client may not name one -- see record_layout_widgets).
    -> ('scoped', None) no widget resolved, but the request is restricted to an
                       explicit row set (an embedded linked-records grid prints /
                       exports only the host record's links). Not a table dump,
                       and the link itself is already gated.
    -> ('raw', None)   the Raw Data page (pageId '__raw'), reached only by an
                       owner -- /rawdata is an owner-only route (App.jsx
                       SystemProtected). Verified against the REAL role here, so
                       sending the sentinel by hand buys a non-owner nothing.
    -> (None, None)    nothing identifies this request. Callers REFUSE.

    The last line is the whole point: it is the same rule the PDF renderer
    already lives by -- a data widget with no print state is refused, never
    rendered unfiltered -- applied to the export path, where "no context" used to
    mean "the whole table" (the maintainer, 2026-08-04).

    T882: the resolution reads the caller's OWN namespace. Interface writes always
    land in draft, so a widget the designer just added exists on screen (the client
    reads ?draft=1) and NOT in live -- resolving live-only turned "unpublished" into
    "no context" and refused the export until Publish. Same fix and same gate as
    T873: interface_namespace grants draft only to a designer, so a non-designer
    sending draft:true still resolves against live and the gate does not weaken.
    """
    from .table_reach import nav_page_blocked
    # T2455 (R2-09): a page this caller is shut out of (owner-only in the menu, or
    # linked from no menu entry) holds no widget for them -- its switches used to
    # answer for anybody who knew the page id.
    if page_id and widget_id and not nav_page_blocked(current, page_id):
        ns = interface_namespace(current, draft) if draft else None
        cfg = _load_page_config(page_id, (current or {}).get('tenant_id'), ns)
        w = _find_widget(cfg, widget_id) if cfg is not None else None
        # T1289: a widget a DESIGNER is looking at may exist only in draft -- an
        # unpublished page, or a widget added since the last Publish. Resolving
        # live-only answered "nothing identifies this request" for a widget that
        # is plainly on their screen, which T1269 turned from a free pass into a
        # 403: fill-drag, paste, add/duplicate/delete row and link/unlink all
        # stopped working on every unpublished page (the maintainer, 2026-08-31 -- the BOM
        # page has no live config at all). Same fix and same gate as T882 on the
        # export path: the resolution reads the caller's OWN namespace.
        # LIVE STILL WINS -- this runs only when live resolved NOTHING, so a
        # widget present in both is judged by its published config exactly as
        # before. interface_namespace grants draft only to a designer, so for
        # everyone else this re-read returns live and the gate cannot weaken.
        if w is None and not draft and can_design(current):
            cfg = _load_page_config(page_id, (current or {}).get('tenant_id'),
                                    interface_namespace(current, True))
            w = _find_widget(cfg, widget_id) if cfg is not None else None
        if w is not None:
            return 'widget', w
    # T1243: the record-layout surface -- the widget id belongs to a record layout,
    # not to the host page, so the branch above can never find it. Its own table
    # parameter because the route's table id is the LINKED one. Before `scoped`:
    # a widget we can read gates better than "restricted to some rows".
    if widget_id and record_table_id is not None:
        ws = record_layout_widgets((current or {}).get('tenant_id'), record_table_id, widget_id,
                                   interface_namespace(current, draft) if draft else None,
                                   section_headers=True)   # T1958: a section-header button writes with the section id
        # T1289: record layouts are draft/live-namespaced too, so an unpublished
        # layout hits the identical wall as the page branch above -- same reason,
        # same live-wins ordering, same designer-only gate.
        if not ws and not draft and can_design(current):
            ws = record_layout_widgets((current or {}).get('tenant_id'), record_table_id, widget_id,
                                       interface_namespace(current, True), section_headers=True)
        if ws:
            return 'record', ws
    if scoped:
        return 'scoped', None
    if str(page_id or '') == RAW_PAGE_ID and can_build(current):   # T2416: Raw Data is a builder surface
        return 'raw', None
    return None, None


def page_section_header(current, page_id, section_id, draft=False):
    """T1960: a SECTION HEADER of a page, by the section's own id, as a widget
    the per-operation WRITE gate can judge -- or None.

    A button on a v3 section header writes with the SECTION id as its widget id
    (the same channel a section-header filter uses, T1144). resolve_op_context
    walks section BODIES and can never match it, so every write such a button
    made was refused as anonymous: "Dodaj fakturę" on pg_102545 -> POST
    /api/record-forms/861/submit?widgetId=sec_msr8qhu88kt -> 403 on beta
    (2026-10-21). The record-layout side got the same fallback in T1958.

    ⚠ Deliberately NOT a branch of resolve_op_context: that one also answers
    the export and pivot routes, where 'widget' means "scope the read to this
    widget's table and filters" -- a header has neither, so resolving it there
    would turn a section id into a whole-table export. Only the op gate
    (_require_widget_op) asks this.

    Returned as {'config': header, '_section_header': True}. A header carries
    no `<op>Perms`; until T2147 that made it "a widget whose designer never
    narrowed the operation" and every op passed. The caller now asks
    header_op_granted instead -- see there. Same namespace rule as the widget
    branch: live first, draft only for a designer (T1289)."""
    if not page_id or not section_id:
        return None
    # T2147 (audit 2026-11-04, S-15): the three visibility gates a body widget
    # passes through before its op gate is even asked -- the sidebar (T1953),
    # the page VIEW (T861) and the section header's own allowlist (F8). Without
    # them a section id on a page the role cannot open resolved here and, a
    # header having no `<op>Perms`, answered "allowed". A refusal is None: the
    # same answer as an id that names nothing, so the gate is not a probe for
    # which sections exist.
    from .table_reach import nav_page_blocked
    if nav_page_blocked(current, page_id):
        return None
    tenant_id = (current or {}).get('tenant_id')
    # `draft=True` is the designer's second look (see _require_widget_op): a
    # button added to a PUBLISHED section exists only in draft until Publish, and
    # live-first would judge the header by a button list that lacks it. Only a
    # designer gets the draft, exactly as in resolve_op_context (T1289).
    hit = None
    if not draft:
        hit = _section_and_view(_load_page_config(page_id, tenant_id, None), section_id)
    if hit is None and can_design(current):
        hit = _section_and_view(_load_page_config(page_id, tenant_id,
                                                  interface_namespace(current, True)),
                                section_id)
    if hit is None:
        return None
    sec, view = hit
    hdr = sec.get('header')
    hdr = hdr if isinstance(hdr, dict) else {}
    roles = gate_roles(current)
    if not can_access_widget(roles, _view_perms(view)) or not can_access_widget(roles, hdr):
        return None
    return {'config': hdr, '_section_header': True}


def button_role_allowed(button, current):
    """T917: a button's role gate is the SAME predicate as every widget/section
    gate -- can_access_widget over {visibleTo, ownerOnly}, where a button's
    `roles` list IS its visibleTo. No roles / no ownerOnly => open to every
    authenticated caller; owner always allowed; otherwise the caller's role SET
    must overlap the list. (Moved here from router_actions in T2147 so the
    action route and the op gate ask one function.)"""
    roles = button.get('roles')
    perms = {'visibleTo': roles if isinstance(roles, list) else [],
             'ownerOnly': bool(button.get('ownerOnly'))}
    return can_access_widget(gate_roles(current), perms)   # T1857


def button_pressable(button, current):
    """May this caller press this button? Not hidden, and the role gate -- the
    two checks /api/actions/run makes before it resolves an action."""
    if not isinstance(button, dict):
        return False
    if button.get('visibility') == 'hidden' or button.get('hidden') is True:
        return False
    return button_role_allowed(button, current)


# What a section-header BUTTON does, in the vocabulary of the op gate. `url` and
# `n8n` write nothing through the row routes; `setValues` goes through PATCH,
# which has no per-operation gate.
_HEADER_BUTTON_OPS = {
    'form': frozenset(('allowAddRow', 'allowCreateRecord', 'allowAdd')),
    'delete': frozenset(('allowDelete',)),
}


def header_op_granted(current, header, ops, table_id=None, record_table_id=None):
    """T2147 (S-15): what a SECTION HEADER may do is what its own buttons do.

    A header carries no `<op>Perms`, and widget_op_allowed reads an absent key
    as "the designer never narrowed this" -- right for a widget, whose
    operations exist by default, and wrong for a header, which has NO operation
    of its own. Judged that way a section id bought every per-widget op: a role
    with Add taken away in every widget of a page sent the section id instead.

    So the header grants an operation only when it carries a button
      * the caller may press (button_pressable: its `roles`, not hidden),
      * whose kind performs one of `ops` (_HEADER_BUTTON_OPS),
      * AND that is bound to the table the request writes:
          form   -- the button's own action.tableId == table_id
          delete -- the record the button sits in: table_id == record_table_id
    A caller that does not say which table it writes (table_id None) is not
    granted anything: an unbound grant is the hole this closes.
    """
    if not isinstance(header, dict) or table_id is None:
        return False
    wanted = {o for pair in (ops or []) for o in (pair if isinstance(pair, (list, tuple)) else (pair,)) if o}
    for b in (header.get('buttons') or []):
        if not button_pressable(b, current):
            continue
        action = b.get('action') if isinstance(b.get('action'), dict) else {}
        kind = action.get('kind')
        grants = _HEADER_BUTTON_OPS.get(kind)
        if not grants or not (grants & wanted):
            continue
        if kind == 'form' and str(action.get('tableId')) == str(table_id):
            return True
        if kind == 'delete' and record_table_id is not None and str(record_table_id) == str(table_id):
            return True
    return False


def _widget_op_perms(w, op_key, fallback_op_key=None, view_id=None):
    """The `<op>Perms` object for one operation, wherever the widget keeps it.

    Mirrors viewToFlat: an enveloped data widget carries the key in the ACTIVE
    view's typeConfig, a flat widget in config. `view_id` picks the view the
    caller was looking at; without one the widget's default view is used, then
    the first -- the same precedence _active_view uses in pdf_render, so the
    server resolves the view the same way every other server-side reader does.
    """
    perm_key = str(op_key) + 'Perms'
    fb_key = (str(fallback_op_key) + 'Perms') if fallback_op_key else None

    def pick(src):
        if not isinstance(src, dict):
            return None
        p = src.get(perm_key)
        if not isinstance(p, dict) and fb_key:
            p = src.get(fb_key)
        return p if isinstance(p, dict) else None

    # T1267: a RECORD-layout linked widget keeps its envelope one level down, in
    # config.envelope, and its panel writes every op key into the ACTIVE VIEW's
    # typeConfig there (LinkedWidgetConfig's `ch` -> applyEnvelopePatch). Reading
    # only the page shape found nothing and answered "no restriction" -- the
    # designer's role list would have been authored, saved, echoed back in the
    # panel and gating nothing, which is the exact failure T861 records.
    cfg = (w or {}).get('config') or {}
    env = cfg.get('envelope') if isinstance(cfg.get('envelope'), dict) else None
    src = w if ((w or {}).get('views')) else (env or w or {})
    views = [v for v in ((src or {}).get('views') or []) if isinstance(v, dict)]
    view = None
    if views:
        if view_id:
            view = next((v for v in views if str(v.get('viewId')) == str(view_id)), None)
        if view is None:
            default_id = (((src or {}).get('viewAccess')) or {}).get('defaultViewId')
            if default_id:
                view = next((v for v in views if str(v.get('viewId')) == str(default_id)), None)
        view = view or views[0]

    return pick((view or {}).get('typeConfig')) or pick(cfg)


def widget_op_allowed(current, w, op_key, fallback_op_key=None, view_id=None):
    """Server-side mirror of ViewRouter.applyOpRoleGates, for ONE operation.

    Same predicate as every other role gate (can_access_widget / canSeeByPerms):
    owner always passes, absent or empty visibleTo means everyone, otherwise any
    overlap with the caller's REAL roles. An absent `<op>Perms` key is NOT a
    restriction -- a widget whose designer never narrowed the operation keeps
    behaving exactly as it does today.
    """
    perms = _widget_op_perms(w, op_key, fallback_op_key, view_id)
    if perms is None:
        return True
    return can_access_widget(gate_roles(current), perms)   # T1857


def record_op_allowed(current, widgets, op_key):
    """T2455 (R2-03, R2-11): Import / Export on the RECORD-CARD answer of
    resolve_op_context -- a list, and ANY denial denies (T1243).

    The list may hold a section header (`_section_header`), which is there for the
    button it carries (T1958). A header has no `<op>Perms`, so widget_op_allowed
    reads it as "never narrowed" and a role with Import or Export switched off in
    every widget sent the section id instead. A header has no import and no export
    of its own: it never grants one. An owner, or a designer as themselves, is not
    bound by a widget switch at all (table_reach.unrestricted)."""
    from .table_reach import unrestricted
    if unrestricted(current):
        return True
    ws = [x for x in (widgets or []) if isinstance(x, dict)]
    return bool(ws) and all(not x.get('_section_header') and widget_op_allowed(current, x, op_key)
                            for x in ws)




def hidden_fields_for_role(roles, column_maps):
    """Set of field cols (e.g. 'field_8302') a user may NOT see across the given
    per-column maps (T56: ``roles`` is a SET). 'owner' in roles -> nothing
    hidden; visibleTo empty/absent -> visible to all; visibleTo non-empty ->
    hidden unless at least one of the user's roles is listed. Most-restrictive
    across views: hidden if ANY map excludes the user (security favours
    over-hiding sensitive columns). Accepts a scalar role too (coerced)."""
    roleset = roles if isinstance(roles, set) else coerce_roles(roles)
    hidden = set()
    if 'owner' in roleset:
        return hidden
    for cmap in (column_maps or []):
        if not isinstance(cmap, dict):
            continue
        for col, entry in cmap.items():
            if not isinstance(entry, dict):
                continue
            vt = entry.get('visibleTo')
            if vt and isinstance(vt, list) and roleset.isdisjoint(vt):
                hidden.add(col)
    return hidden


def hidden_cols_for_request(current, page_id, widget_id):
    """Field-cols (field_XXXX) to strip from a widget-scoped data response for
    the caller's gate role set. Empty set when no widget is named, the caller is
    owner, or nothing is restricted. T2444: a page that will not read is a 503 and
    an id this role can open nowhere is a 403 -- both used to mean "hide nothing".
    """
    from . import widget_context as _wc
    if _wc.names_no_widget(page_id, widget_id):
        return set()
    roles = gate_roles(current)   # T1857: View-As narrows
    if 'owner' in roles:
        return set()
    tid, ns = (current or {}).get('tenant_id'), gate_namespace(current)
    from .table_reach import nav_page_blocked
    shut = nav_page_blocked(current, page_id)   # T2455 (R2-09): a page shut to this caller hides nothing FOR them -- it is not theirs to name
    cfg = None if shut else _load_page_config(page_id, tid) if ns == NS_LIVE else _load_page_config(page_id, tid, ns)
    if cfg is None and not shut:
        _wc.refuse_if_unreadable(page_id, tid, ns)
    w = _find_widget(cfg, widget_id) if cfg is not None else None
    if w is not None:
        return hidden_fields_for_role(roles, _widget_column_maps(w))
    if cfg is not None and _section_and_view(cfg, widget_id) is not None:
        return set()             # a section header carries no columns
    from .table_reach import unrestricted
    if unrestricted(current):
        return set()             # a designer's unpublished widget
    return _wc.hidden_elsewhere(current, page_id, widget_id, roles)


# T1482: the E18-S3 field-level layer (roleAccess / editRoles / addRoles over
# field_meta) moved to permissions_fields, which put this file back under its
# 900-line cap. RE-EXPORTS, exactly like the T1179 S3 split above: callers say
# `permissions.field_role_blocked_cols` and none of them had to learn a new
# module. _pg_reachable and _dependency_graph come along because the
# transitive closure is what makes the gate correct, and the regression guards
# reach both by name.
from .permissions_fields import (                                # noqa: F401
    field_role_blocked_cols, masked_link_cols, _pg_reachable, _dependency_graph,
    blocked_cols_for_request, field_edit_blocked_cols,
    edit_blocked_cols_for_request, field_add_roles, can_add_on_field,
)




def _strip_cols_from_widget(w, hidden):
    """Remove the given field cols from a widget's flat config + every view's
    typeConfig (columns dict keys and colOrder list entries), incl. the
    master_detail config.envelope views (E18-S3). Mutates in place.
    """
    if not isinstance(w, dict) or not hidden:
        return

    def _strip(cont):
        if not isinstance(cont, dict):
            return
        cols = cont.get('columns')
        if isinstance(cols, dict):
            for fid in hidden:
                cols.pop(fid, None)
        order = cont.get('colOrder')
        if isinstance(order, list):
            cont['colOrder'] = [c for c in order if c not in hidden]

    _forget_titles(w, hidden)
    _strip(w.get('config'))
    view_lists = []
    views = w.get('views')
    if isinstance(views, list):
        view_lists.append(views)
    cfg = w.get('config')
    if isinstance(cfg, dict):
        env = cfg.get('envelope')
        if isinstance(env, dict) and isinstance(env.get('views'), list):
            view_lists.append(env['views'])
    for vl in view_lists:
        for v in vl:
            if isinstance(v, dict):
                _strip(v.get('typeConfig'))


def _forget_titles(node, hidden):
    """T2717: a filter or sort on a hidden field keeps its id (the screen still applies it),
    not the field title the editor cached beside it."""
    if isinstance(node, dict):
        if '_fieldLabel' in node and any(str(node.get(k)) in hidden for k in ('field', 'fieldId')):
            node.pop('_fieldLabel')
        node = list(node.values())
    if isinstance(node, list):
        for child in node:
            _forget_titles(child, hidden)


def _mark_no_access(w):
    """T2517: `noTableAccess` on every container a table widget reads its config
    from, so it can say why it is empty. Only on the copy sent to that role.
    T2561: on the widget itself too -- the page draws one sentence for every kind."""
    w['noTableAccess'] = True
    cfg = w.get('config')
    env = cfg.get('envelope') if isinstance(cfg, dict) else None
    lists = [w.get('views'), env.get('views') if isinstance(env, dict) else None]
    for cont in [cfg] + [v.get('typeConfig') for vl in lists if isinstance(vl, list)
                         for v in vl if isinstance(v, dict)]:
        if isinstance(cont, dict):
            cont['noTableAccess'] = True


def _widget_table_id(w):
    """The Baserow table a widget reads from, for the field-level role gate:
    envelope shared.tableId (data widgets), master_detail config.envelope
    shared.tableId, or flat config tableId/sourceTableId (stat /
    legacy). None when the widget has no table (text, section_header...)."""
    if not isinstance(w, dict):
        return None
    shared = w.get('shared')
    if isinstance(shared, dict) and shared.get('tableId'):
        return shared.get('tableId')
    cfg = w.get('config')
    if isinstance(cfg, dict):
        env = cfg.get('envelope')
        if isinstance(env, dict):
            esh = env.get('shared')
            if isinstance(esh, dict) and esh.get('tableId'):
                return esh.get('tableId')
        for k in ('tableId', 'sourceTableId'):
            if cfg.get(k):
                return cfg.get(k)
    return None


def strip_hidden_columns_for_role(cfg, roles, tenant_id=None):
    """Remove columns a non-owner role may not see from every widget of a
    normalized page config, so hidden columns never reach the client: no
    empty rendered column, no label/type leak. Two layers (E4 + E18-S3):
    per-column visibleTo on the widget AND the table-global field_meta
    roleAccess (which strips the column from the config regardless of any
    widget setting). Mutates and returns cfg. Owner -> unchanged. T2444: rules
    that will not read REFUSE (503); the names of hidden columns used to go out.

    T1743: ``roles`` is the SET (T56), matching the data endpoint. It used to be
    handed one REPRESENTATIVE role from effective_role(), whose own docstring
    already said a representative cannot answer "is role X among the user's
    roles" -- so for a user holding two roles the config and the data disagreed:
    /data judged the full set and the config judged one slot, which shows up as a
    column present in one and absent in the other. Both inner predicates already
    took a set; only this wrapper's own owner test was scalar-shaped. Measured
    while writing the guard, so it is stated correctly rather than dramatically:
    leaving `role == 'owner'` would NOT have stripped the owner's columns, because
    hidden_fields_for_role and field_role_blocked_cols each exempt owner
    themselves. It would have turned this line into a comparison that is False for
    every set -- dead code shaped like a guard, and the one thing that would stop
    being true if either predicate ever dropped its own owner exemption.
    """
    try:
        roleset = roles if isinstance(roles, set) else coerce_roles(roles)
        if not isinstance(cfg, dict) or 'owner' in roleset:
            return cfg
        closed = hidden_tables(roleset, tenant_id) if tenant_id else set()
        for w in _iter_page_widgets(cfg):
            maps = _widget_column_maps(w)
            hidden = hidden_fields_for_role(roleset, maps) if maps else set()
            if all_closed(w, closed):
                _mark_no_access(w)   # T2517: say so, not "no columns selected"; T2561: every kind of widget
            tid = _widget_table_id(w)  # E18-S3: global per-field role-access
            if tid:
                # a link into a closed table stays, its value reads "No access" (T2139, as in /data)
                hidden = hidden | (field_role_blocked_cols(tid, roleset, tenant_id)
                                   - masked_link_cols(tid, roleset, tenant_id))
            if hidden:
                _strip_cols_from_widget(w, hidden)
    except Exception:
        refuse_unreadable('permissions.strip_hidden_columns_for_role', tenant=str(tenant_id))
    return cfg
