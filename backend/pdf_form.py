# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/pdf_form.py -- T1400: the multi-step form (Wizard widget) on paper.
#
# The Wizard is RecordFormModal rendered inline in wizard mode: one form SECTION
# per step, Back / Next, the row is created on the last step. Until then the
# values exist in exactly one place -- the browser's `draft` (field title ->
# typed value) -- so "print what I see on screen" (the maintainer, 2026-09-04) can only
# mean: the client sends those typed values. That is the ONE named exception to
# pdf_render's "the client sends the query, never values" rule, and it is safe
# for the reason the rule exists: the rule protects role-gated TABLE data from
# a browser that asserts values it may not read; a form draft is the user's own
# unsaved input, nothing was fetched, nothing can leak. The form's STRUCTURE
# (steps, fields, labels) is still read here, in the printed namespace, and the
# fields the real role may not read are stripped by the same
# field_role_blocked_cols every reader uses -- a value typed into a field the
# role cannot see is not painted.
#
# Paper = the whole form as a filled document: a step bar naming every step
# with the current one marked, then each step as a record section (the very
# machinery pdf_record uses for a record layout -- the form's sections have the
# same shape), each field printed label + value, an untyped field as a blank.
# The screen shows one step at a time; paper shows all of them because a sheet
# that stops at step 2 of 4 is not a document. No form (unset / deleted formId,
# T927) -> placeholder, never a synthetic form.
import json
import os

from .observability.swallow import swallowed
from .permissions import field_role_blocked_cols
from .permissions_common import interface_namespace
from .router_export import _field_map
from .router_recordform import normalize_record_forms
from .tenant_context import require_table_in_tenant
from .tenant_paths import record_forms_dir
from .pdf_common import _esc, _placeholder, widget_config, _PRINT_DRAFT
from .pdf_limits import safe_int
from .pdf_record import _RecordCtx, _pdf_roles, record_sections, _render_record_section


def blank_record(fmap, draft, blocked):
    """Every field the role may read, with its typed value or '' -- so an untyped
    field prints as an empty box rather than vanishing (pdf_record renders
    nothing for a name absent from the record: that is the ROLE-STRIP signal,
    and it must stay the only reason a field is missing)."""
    draft = draft if isinstance(draft, dict) else {}
    rec = {}
    for fid, (name, _model) in fmap.items():
        if ('field_%d' % fid) in blocked:
            continue
        v = draft.get(name)
        rec[name] = '' if v is None else v
    return rec


def pick_form(cfg, form_id):
    """The pinned form or None. Mirrors RecordFormModal (T913/T927): an unset
    formId opens NOTHING (no fall-through to a default or the first form), and
    a pinned id that is gone is the answer, not some other form."""
    if not form_id:
        return None
    for f in (cfg or {}).get('forms') or []:
        if isinstance(f, dict) and str(f.get('formId') or '') == str(form_id):
            return f
    return None


def step_bar_html(secs, step):
    titles = [((s.get('header') or {}).get('title') or '').strip() or ('Step %d' % (i + 1)) for i, s in enumerate(secs)]
    return '<div class="wz-steps">' + ''.join(
        '<span class="wz-step%s"><span class="wz-n">%d</span>%s</span>' % (' wz-cur' if i == step else '', i + 1, _esc(t))
        for i, t in enumerate(titles)) + '</div>'


def render_wizard_html(form, ctx, roles, step, page_id=None):
    """Pure paint: the form's sections as steps, through pdf_record's section
    renderer, with the step bar on top. `ctx.record` is blank_record(...)."""
    secs = record_sections(form, roles, ctx, page_id)
    if not secs:
        return _placeholder('Nothing to print')
    step = safe_int(step, 0, 0, len(secs) - 1)      # T2493: Infinity raised here
    body = ''.join(p for p in (_render_record_section(s, ctx, page_id) for s in secs) if p)
    return '<div class="wizard">%s%s</div>' % (step_bar_html(secs, step), body)


def _render_wizard(w, state, current, page_id):
    """pdf_render entry: the `wizard` page widget with its published state
    {kind:'wizard', tableId, formId, step, draft}."""
    cfg = widget_config(w)
    state = state if isinstance(state, dict) else {}
    try:
        tid = int(cfg.get('tableId') or 0)      # T2493 (R2-65): the setup's table and form, not the state's
    except (TypeError, ValueError):
        tid = 0
    if not tid:
        return _placeholder('Choose a table and a form in the widget setup')
    try:
        require_table_in_tenant(tid, current.get('tenant_id'))
    except Exception:   # noqa: BLE001 -- the guard raises HTTPException; on paper that is a placeholder (T1300: named substitution)
        return swallowed('pdf_form._render_wizard', _placeholder('Form not available'), table_id=tid)
    form_id = str(cfg.get('formId') or '')
    ns = interface_namespace(current, _PRINT_DRAFT.get())
    path = os.path.join(record_forms_dir(current.get('tenant_id'), ns), '%d.json' % tid)
    forms_cfg = {}
    if os.path.exists(path):
        with open(path, encoding='utf-8') as fh:
            forms_cfg = json.load(fh)
    form = pick_form(normalize_record_forms(forms_cfg, tid), form_id)
    if form is None:
        return _placeholder('This widget has no form' if not form_id else 'The pinned form was deleted')
    roles = _pdf_roles(current)
    fmap = _field_map(tid)
    blocked = field_role_blocked_cols(tid, roles, current.get('tenant_id'))
    ctx = _RecordCtx(tid, None, blank_record(fmap, state.get('draft'), blocked), fmap, {}, current)
    return render_wizard_html(form, ctx, roles, state.get('step'), page_id)
