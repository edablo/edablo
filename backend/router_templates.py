# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_templates.py -- T1542: page templates, the HTTP surface.
#   GET  /api/templates                  -> the catalogue the picker lists (no ai_only, T2090)
#   POST /api/templates/{id}/apply       -> validate a mapping, then write the page
# T2294, app templates (tables + pages + menu) -- same gallery, same gate:
#   GET  /api/templates/gallery          -> page cards + app cards + sample-data state
#   GET  /api/templates/preview          -> one template rendered on FAKE ids (read-only)
#   POST /api/templates/app/{id}/apply   -> create everything, or roll all of it back
#   GET  /api/templates/status           -> progress of the running apply, end of the last one
#   POST /api/templates/sample-data/move-dates -> sample dates to this week (whole weeks)
#   GET  /api/templates/sample-data      -> which applies still hold sample rows
#   POST /api/templates/sample-data/remove -> delete exactly those rows
#
# The interesting half is the refusal, not the write. A template declares the
# field TYPES its layout reads, and this endpoint checks them against the
# tenant's REAL catalogue before anything is written -- the maintainer, 2026-09-08: "a
# silent template that attaches itself to the wrong table is worse than an empty
# page". The rule and its reasoning live in page_templates.py; this module is the
# gate, the tenant guard and the write.
#
# WHY THE TABLE IDS ARE RE-CHECKED HERE and not trusted from the request: the
# mapping arrives from the client by construction (the designer picks the tables),
# so a request could name a table belonging to ANOTHER tenant and the template
# would happily render a page pointed at it. require_table_in_tenant answers that
# with a 404 per mapped table, before validation and before any write.

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse

from .router_auth import require_auth, _live_name
from .observability.swallow import swallowed
from .permissions import can_design, effective_roles
from .pageconfig_schema import validate_page_config, GRID_RES
from .tenant_paths import page_configs_dir, NS_DRAFT
from .tenant_context import require_table_in_tenant
from .atomic_json import write_json_atomic
from .pg import pg_connect, PgError
from .schema_lookup import field_catalog, link_meta_many
from . import people_map   # T1762: is this link the tenant's people table?
from .page_templates import (picker_catalog, load_template, validate_mapping, render,
                             localized, TemplateProblem)

from .tenant_context import tenant_app_id
from . import app_templates
from . import app_template_apply as applier
from . import app_template_job as jobs
from . import template_dates
from .app_template_ops import BaserowOps
from .router_pdf import _print_tz
from contextlib import contextmanager
from zoneinfo import ZoneInfo

import os

router = APIRouter()


def _require_designer(user):
    # Creating a page from a template IS interface design, so it sits behind the
    # same capability as saving a page config -- not behind "is owner" (T63).
    if not can_design(user):
        raise HTTPException(status_code=403, detail='Interface design requires the designer capability')


@router.get('/api/templates')
def list_templates(user=Depends(require_auth)):
    """The catalogue: id, label, description and the REQUIREMENTS each template
    declares. The picker needs the requirements up front -- it has to ask for a
    table and the fields before it can offer Apply, and it names them in the
    template's own words."""
    _require_designer(user)
    # T2090: the picker's catalogue -- ai_only templates are not listed here, and
    # stay appliable below (the AI builder proposes them by id).
    return JSONResponse({'templates': picker_catalog()})


@router.post('/api/templates/{template_id}/apply')
def apply_template(template_id: str, body: dict, user=Depends(require_auth)):
    """Write `template_id`'s layout into `pageId`, with the tenant's own tables and
    fields substituted in. Refuses -- 422 with a LIST of human-readable problems --
    when the mapping does not satisfy what the template declares.

    The list is deliberate: a picker that reports one missing requirement at a
    time makes someone fix three things in three round trips.
    """
    _require_designer(user)
    tpl = load_template(template_id)
    if not tpl:
        raise HTTPException(status_code=404, detail='Template not found')
    # T2294: the template's own words in the caller's interface language (page
    # titles, view names, and the requirement labels a refusal quotes).
    tpl = localized(tpl, _lang((body or {}).get('lang')))

    # T2294: `addToMenu` -- the gallery's flow. The server mints the page id and
    # adds the menu entry itself, so a template is applied in ONE place and
    # does not depend on an open Sidebar Setup draft. Without the flag the
    # route behaves exactly as before (the AI builder names its own pageId).
    add_to_menu = bool((body or {}).get('addToMenu'))
    page_id = (body or {}).get('pageId') or (applier.new_id() if add_to_menu else None)
    safe = ''.join(c for c in str(page_id or '') if c.isalnum() or c in '-_')
    if not safe:
        raise HTTPException(status_code=400, detail='Invalid pageId')

    mapping = (body or {}).get('mapping') or {}
    tables = (mapping.get('tables') or {})
    tenant_id = user.get('tenant_id')

    # Tenant guard FIRST: a table from another tenant must not even reach
    # validation, let alone the rendered page.
    catalog = {}
    link_targets = {}
    for key, tid in tables.items():
        try:
            tid_int = int(tid)
        except (TypeError, ValueError):
            raise HTTPException(status_code=400, detail=f'Invalid table id for "{key}"')
        require_table_in_tenant(tid_int, tenant_id)          # 404 cross-tenant
        conn = pg_connect()
        try:
            cur = conn.cursor()
            catalog[tid_int] = {int(fid): model for fid, _name, model in field_catalog(cur, tid_int)}
            # T1762: what each LINK field points at. Needed to check that an
            # "assignee" link actually reaches the people table -- a link to
            # anything else cannot mean "mine", and the failure would be an
            # empty panel rather than a refusal.
            _links = [fid for fid, _n, model in field_catalog(cur, tid_int)
                      if model == 'linkrowfield']
            link_targets[tid_int] = {int(fid): meta[0] for fid, meta
                                     in link_meta_many(cur, _links).items()} if _links else {}
        finally:
            conn.close()

    people = (people_map.mapping_for(tenant_id) or {}).get('tableId')
    problems = validate_mapping(tpl, mapping, catalog,
                                link_targets=link_targets, people_table_id=people)
    if problems:
        raise HTTPException(status_code=422, detail={'problems': problems})

    try:
        # T1762: render needs the chosen fields' TYPES, because the filter's
        # operator follows the type (user_is vs link_row_has).
        _models = {str(fid): model
                   for _tid, cols in catalog.items()
                   for fid, model in cols.items()}
        cfg = render(tpl, mapping, field_models=_models)
    except TemplateProblem as e:
        # Only reachable when a template declares a placeholder it never required
        # -- a catalogue bug, not a user one, so it is reported as 422 with the
        # placeholder named rather than written into the page.
        raise HTTPException(status_code=422, detail={'problems': e.problems})

    cfg['pageId'] = safe          # the identity the save path guards on
    cfg['_gridRes'] = GRID_RES
    errs = validate_page_config(cfg)
    if errs:
        # The template shipped a layout the schema rejects: our bug, and it must
        # be loud here rather than producing a page that half-loads.
        raise HTTPException(status_code=500, detail={'error': 'Template produced an invalid page config',
                                                     'errors': errs})
    # Writes go to the DRAFT namespace, like every other page-config write --
    # live is published-only (T58).
    path = os.path.join(page_configs_dir(tenant_id, NS_DRAFT), f'{safe}.json')
    if add_to_menu and os.path.exists(path):
        raise HTTPException(status_code=409, detail='A page with this id already exists')
    # T2438 (Gemini audit part 27): without addToMenu this REPLACES an existing
    # draft page, so it takes the page save's own rules (router_pageconfig): a
    # `_rev` the page has moved past is refused (409, T1767), the written file is
    # stamped with a new revision, and the old one goes to .history first.
    from .atomic_json import read_json_or_empty
    from .pageconfig_schema import REV_KEY, envelope_rev, is_stale_page_write, stamp_page_rev
    from .router_pageconfig import _backup_prev
    stored = read_json_or_empty(path)
    base_rev = (body or {}).get(REV_KEY)
    if is_stale_page_write(stored, base_rev):
        raise HTTPException(status_code=409, detail={
            'error': 'stale_page_config',
            'message': 'This page was changed by someone else after you opened it.',
            'storedRev': envelope_rev(stored), 'baseRev': base_rev})
    cfg = stamp_page_rev(cfg, stored)
    _backup_prev(path, safe, actor=(user.get('session') or {}).get('login'))
    write_json_atomic(path, cfg, ensure_ascii=False, indent=2)
    out = {'ok': True, 'pageId': safe, 'templateId': template_id}
    if add_to_menu:
        try:
            out['menu'] = applier.add_page_to_menu(tenant_id, safe, tpl.get('label') or safe,
                                                   tpl.get('icon') or None)
        except (OSError, ValueError) as e:
            # The page without its menu row is the invisible outcome T1740 fixed:
            # take the page back and say so, rather than announce "created".
            os.remove(path)
            raise HTTPException(status_code=500, detail=f'Could not add the page to the menu: {type(e).__name__}')
    return JSONResponse(out)


# ----------------------------------------------------------------- T2294 ----
# App templates. The gate is the same designer capability as above (decision 8).
# The interface language lives in the BROWSER (i18n/index.js, localStorage), so
# every call that produces text takes `lang` from the client; anything outside
# the supported set falls back to English.

def _lang(value):
    return value if value in app_templates.LANGS else 'en'


def _me(user):
    """The person applying, for the "@me" tokens of sample rows (the Team
    template puts them into its People table, so "My tasks" shows something
    on day one). The name is read the way /api/auth/me reads it."""
    sess = user.get('session') or {}
    email = (sess.get('login') or user.get('email') or '').strip().lower()
    name = _live_name(email, user.get('tenant_id')) or (user.get('user') or {}).get('name') \
        or user.get('name') or sess.get('name') or ''
    return {'name': name, 'email': email}


def _may_add_roles(user):
    """T2593: roles belong to the owner in person -- not to a designer, not to a token."""
    return 'owner' in effective_roles(user) and not (user.get('session') or {}).get('pat')


def _roles_offer(user, cards):
    """What the window needs to offer the roles of a template: may this person, and how many
    unused roles are left. Counted only when a template brings roles."""
    if not any(c.get('roleNames') for c in cards) or not _may_add_roles(user):
        return {'may': False, 'free': 0}
    try:
        return {'may': True, 'free': len(BaserowOps().free_role_slots(user.get('tenant_id')))}
    except (OSError, ValueError, RuntimeError, PgError) as e:       # T2621: the gallery opens without the database, too
        return swallowed('router_templates.roles_offer', {'may': True, 'free': 0}, error=str(e))


def _own_people(user):
    """Has this workspace a list of people already? An install never changes it, so "me" in the
    pages of a new template finds nobody, and the window says so (T2593)."""
    try:
        return BaserowOps().has_people_map(user.get('tenant_id'))
    except (OSError, ValueError, RuntimeError, PgError) as e:
        return swallowed('router_templates.own_people', False, error=str(e))


def _page_cards(lang):
    """Page-template cards in the gallery's shape. `previewFrom` names the app
    template whose sample data a page template is previewed on -- a page
    template has no data of its own, and a preview on an empty table would show
    exactly the empty page this feature exists to replace."""
    owners = {}                       # page template id -> [(app id, page index, app category)]
    for _tid, tpl, err in app_templates.load_all():
        if tpl is None or err or not app_templates.offered(tpl):
            continue
        for i, pg in enumerate(tpl.get('pages') or []):
            if pg.get('template'):
                owners.setdefault(pg['template'], []).append((tpl['id'], i, tpl.get('category')))
    out = []
    for t in picker_catalog(lang):
        card = dict(t)
        card['kind'] = 'page'
        # Several bundles can reuse one page template ("Orders" is the deals page
        # of the CRM too). Preview it on the bundle of its OWN category first --
        # an orders page shown on sales deals reads as the wrong template.
        cands = owners.get(t['id']) or []
        best = next((c for c in cands if c[2] == t.get('category')), cands[0] if cands else None)
        card['previewFrom'] = {'app': best[0], 'page': best[1]} if best else None
        out.append(card)
    return out


@router.get('/api/templates/gallery')
def templates_gallery(lang: str = 'en', user=Depends(require_auth)):
    """Everything the gallery shows: both kinds of template, and whether this
    tenant still holds sample rows from an earlier apply."""
    _require_designer(user)
    lang = _lang(lang)
    apps = app_templates.catalog(lang)
    return JSONResponse({'pageTemplates': _page_cards(lang),
                         'appTemplates': apps, 'roles': _roles_offer(user, apps),
                         'ownPeople': _own_people(user),
                         'sampleData': applier.sample_summary(user.get('tenant_id'))})


@router.get('/api/templates/preview')
def template_preview(kind: str, id: str, lang: str = 'en', user=Depends(require_auth)):
    """One template rendered against FAKE table and field ids, with its sample
    rows -- the data the gallery's live preview runs on. Pure: nothing is read
    from or written to the tenant, and the ids are far outside any real range."""
    _require_designer(user)
    lang = _lang(lang)
    page_index = None
    if kind == 'page':
        owner = next((c.get('previewFrom') for c in _page_cards(lang) if c['id'] == id), None)
        if not owner:
            raise HTTPException(status_code=404, detail='No preview for this template')
        id, page_index = owner['app'], owner['page']
    elif kind != 'app':
        raise HTTPException(status_code=400, detail='kind must be "app" or "page"')
    tpl = app_templates.load_app_template(id)
    if not tpl or not app_templates.offered(tpl):
        raise HTTPException(status_code=404, detail='Template not found')
    try:
        out = app_templates.preview(tpl, lang=lang, me=_me(user))
    except (app_templates.AppTemplateError, TemplateProblem) as e:
        raise HTTPException(status_code=500, detail={'error': 'Template is not valid',
                                                     'problems': e.problems})
    if page_index is not None:
        out['pages'] = [out['pages'][page_index]]
    return JSONResponse(out)


def _zone(request):
    """T2593: the zone of the browser that applies, so 09:30 in a template is 09:30 there."""
    name = _print_tz(request)
    return ZoneInfo(name) if name else None


@router.post('/api/templates/app/{template_id}/apply')
def apply_app_template(template_id: str, request: Request, body: dict = None, user=Depends(require_auth)):
    """Create the template's tables, fields, pages and menu section in the
    caller's OWN tenant -- all of it, or none (app_template_apply.py).

    Body: {sampleRows: bool, roles: bool, lang: 'en'|'pl', background: bool}. Any other key is
    ignored. `roles` (T2593) adds the roles of the template: the owner only, like Workspace > Roles.
    `background` answers 202 {jobId} at once; GET /api/templates/status tells the rest.
    T2296: this route carries NO test switch. The forced-failure rollback is
    exercised by test_app_template_apply.py and, on a real tenant, by the CLI
    backend/scripts/apply_app_template_file.py --fail-after (not HTTP)."""
    _require_designer(user)
    # T2147: a personal access token builds only through a proposal it names.
    from .pat_inverse_guard import guard_table_create
    guard_table_create(user)
    body = body or {}
    tpl = app_templates.load_app_template(template_id)
    if not tpl or not app_templates.offered(tpl):
        raise HTTPException(status_code=404, detail='Template not found')
    problems = app_templates.validate_template(tpl)
    if problems:
        raise HTTPException(status_code=500, detail={'error': 'Template is not valid',
                                                     'problems': problems})
    tenant_id = user.get('tenant_id')
    # The tenant's OWN primary base, resolved server-side: the request carries
    # no table or base id at all, so there is nothing to point at another tenant.
    app_id = tenant_app_id(tenant_id)
    if not app_id:
        raise HTTPException(status_code=409, detail='This workspace has no database yet')
    lang, me, tz = _lang(body.get('lang')), _me(user), _zone(request)
    with_roles = bool(body.get('roles') and tpl.get('roles'))
    if with_roles and not _may_add_roles(user):
        raise HTTPException(status_code=403, detail='Only the owner can add roles')

    def work(job=None):
        ops = BaserowOps()
        applier.recover(tenant_id, ops)
        record = applier.apply(tenant_id, app_id, tpl, ops, lang=lang,
                               sample_rows=bool(body.get('sampleRows')), me=me,
                               actor=me['email'] or None, tz=tz, job=job, with_roles=with_roles)
        return {'applyId': record['id'], 'templateId': template_id,
                'tables': record['tables'], 'tableNames': record['tableNames'],
                'pages': record['pages'], 'sectionId': record['sectionId'],
                'sampleRows': sum(len(v) for v in record['sampleRows'].values()),
                'peopleSet': record['peopleSet'], 'roles': list(record['roles'].values())}

    if body.get('background'):
        return _in_background(tenant_id, work)
    with _held(tenant_id, 'Another template is being applied to this workspace'):
        try:
            result = work()
        except applier.ApplyFailed as e:
            raise HTTPException(status_code=e.status, detail={
                'error': 'template_apply_failed', 'message': str(e), 'step': e.step,
                'rolledBack': e.rolled_back, 'leftovers': e.leftovers})
    return JSONResponse({'ok': True, **result})


@contextmanager
def _held(tenant_id, busy):
    """The tenant's template lock for the length of a request, or 409."""
    lock = jobs.TenantLock(tenant_id)
    if not lock.acquire(jobs.START_WAIT):
        raise HTTPException(status_code=409, detail=busy)
    try:
        yield
    finally:
        lock.release()


def _in_background(tenant_id, work):
    """Start work(job) in a thread that keeps the lock; the window asks /status (T2593)."""
    lock = jobs.TenantLock(tenant_id)
    if not lock.acquire(jobs.START_WAIT):
        raise HTTPException(status_code=409, detail='Another template is being applied to this workspace')
    job = applier.new_id('j_')
    jobs.start(tenant_id, lock, job, lambda: work(job))
    return JSONResponse({'started': True, 'jobId': job}, status_code=202)


@router.get('/api/templates/status')
def template_status(user=Depends(require_auth)):
    """What is being added right now, how far it is, and how the last one ended."""
    _require_designer(user)
    return JSONResponse(jobs.status(user.get('tenant_id'), BaserowOps))


@router.post('/api/templates/sample-data/move-dates')
def move_sample_dates(body: dict = None, user=Depends(require_auth)):
    """Move the dates of one template's sample rows to this week (T2593), in the background."""
    _require_designer(user)
    tenant_id, apply_id = user.get('tenant_id'), str((body or {}).get('applyId') or '')
    if not any(a['applyId'] == apply_id for a in applier.sample_summary(tenant_id)):
        raise HTTPException(status_code=404, detail='No sample data of this template')
    return _in_background(tenant_id, lambda job: template_dates.move(tenant_id, BaserowOps(), apply_id, job))


@router.get('/api/templates/sample-data')
def sample_data_state(user=Depends(require_auth)):
    _require_designer(user)
    return JSONResponse({'sampleData': applier.sample_summary(user.get('tenant_id'))})


@router.post('/api/templates/sample-data/remove')
def remove_sample_data(body: dict = None, user=Depends(require_auth)):
    """Delete exactly the rows an apply recorded as sample (by id). A row added
    by hand afterwards is not in that list and cannot be touched."""
    _require_designer(user)
    tenant_id = user.get('tenant_id')
    with _held(tenant_id, 'A template is being applied to this workspace'):
        removed = applier.remove_sample_rows(tenant_id, BaserowOps(),
                                             apply_id=(body or {}).get('applyId') or None)
    return JSONResponse({'ok': True, 'removed': removed,
                         'sampleData': applier.sample_summary(tenant_id)})
