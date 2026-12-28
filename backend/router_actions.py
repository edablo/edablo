# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_actions.py
# POST /api/actions/run  -- execute a widget-level action button.
#
# E2 (action buttons), slice 1: Open URL only. The pipeline is the point here
# (server-authoritative button lookup + role gate + typed dispatch); later
# slices add kind="n8n" (slice 2), "endpoint" (slice 3/7 reviewed scripts) and
# the built-in CRUD kinds -- "form" (create) and "delete" (T775) landed; both
# only RESOLVE a target here and let the ordinary row endpoints do the write.
#
# SECURITY: the button definition is read from the page config ON THE SERVER and
# never trusted from the client. The client sends only identifiers
# (pageId / widgetId / buttonId) + a small context. The server re-derives the
# action, the allowed roles and the URL from disk. This is the same trust model
# the rest of the panel uses for page configs.

import os
import re
import json
import time
import logging
import threading
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse

from .router_auth import require_auth
from .edablo_mode import is_self_hosted
from .outbound_http import secret_headers, tenant_may_call, webhook_hosts   # T2443, T2458
from .webhook_address import AddressRefused, read_address   # T2671
from .pg import pg_connect                     # T1528: resolve field ids -> titles
from .schema_lookup import field_catalog
from .action_dynamic_values import _DYNAMIC_SOURCES, _relative_ymd, _resolve_dynamic_value, base_value, VALUE_SOURCES   # noqa: F401  T1528/T2009 (moved: size cap)
from .pageconfig_schema import normalize_page_config, iter_widgets as _iter_widgets_any
from .pg import pg_connect

router = APIRouter()

from .tenant_paths import page_configs_dir, record_layouts_dir, NS_LIVE
from .permissions import interface_namespace, can_design
from .recordlayout_schema import normalize_record_layouts
from .tenant_context import require_table_in_tenant


def _page_path(page_id: str, tenant_id=None, namespace=NS_LIVE) -> str:
    """Resolve a page-config path, sanitised identically to router_pageconfig."""
    safe = ''.join(c for c in str(page_id) if c.isalnum() or c in '-_')
    if not safe:
        raise HTTPException(status_code=400, detail='Invalid pageId')
    return os.path.join(page_configs_dir(tenant_id, namespace), f'{safe}.json')


def _load_page(page_id: str, tenant_id=None, namespace=NS_LIVE) -> dict:
    # `namespace` picks the interface-config namespace (NS_DRAFT/NS_LIVE); a
    # designer testing a button before publish reads NS_DRAFT (page-config writes
    # always land there -- router_pageconfig). Callers gate NS_DRAFT on can_design
    # via interface_namespace, so a non-designer can never reach it.
    path = _page_path(page_id, tenant_id, namespace)
    if not os.path.exists(path):
        raise HTTPException(status_code=404, detail='Page not found')
    with open(path, encoding='utf-8') as f:
        cfg = json.load(f)
    # Normalize to v2 envelope so views[].typeConfig is always present.
    return normalize_page_config(cfg)


def _iter_widgets(page_cfg: dict):
    """Yield widget dicts from a page config (v2 flat layout AND v3 sections).

    Delegates to pageconfig_schema.iter_widgets -- the single source of truth
    for widget descent. A data widget has its OWN nested 'views' envelope --
    that is handled by _find_button, not here. (In v3, section-level buttons
    live on header.buttons and are resolved separately -- T44 S2.)
    """
    yield from _iter_widgets_any(page_cfg)


def _find_button(page_cfg: dict, widget_id: str, button_id: str):
    """Locate (widget, button) by id. Buttons live in a view's typeConfig.buttons
    (envelope v2) and/or on a flat widget config. Search both, server-side."""
    wid = str(widget_id)
    bid = str(button_id)
    for w in _iter_widgets(page_cfg):
        if str(w.get('id') or w.get('widgetId') or w.get('i') or '') != wid:
            continue
        # Collect candidate button lists: flat config + every view's typeConfig.
        buckets = []
        cfg = w.get('config')
        if isinstance(cfg, dict) and isinstance(cfg.get('buttons'), list):
            buckets.append(cfg['buttons'])
        if isinstance(cfg, dict) and isinstance(cfg.get('recordButtons'), list):
            buckets.append(cfg['recordButtons'])
        if isinstance(w.get('buttons'), list):
            buckets.append(w['buttons'])
        for v in (w.get('views') or []):
            if not isinstance(v, dict):
                continue
            tc = v.get('typeConfig')
            if isinstance(tc, dict) and isinstance(tc.get('buttons'), list):
                buckets.append(tc['buttons'])
            if isinstance(tc, dict) and isinstance(tc.get('recordButtons'), list):
                buckets.append(tc['recordButtons'])
        # E7 S3: widgets that carry their OWN v2 envelope in config (the
        # master_detail shell) keep their per-view buttons at
        # config.envelope.views[].typeConfig.buttons -- search those too.
        env = cfg.get('envelope') if isinstance(cfg, dict) else None
        if isinstance(env, dict):
            for v in (env.get('views') or []):
                if not isinstance(v, dict):
                    continue
                tc = v.get('typeConfig')
                if isinstance(tc, dict) and isinstance(tc.get('buttons'), list):
                    buckets.append(tc['buttons'])
                if isinstance(tc, dict) and isinstance(tc.get('recordButtons'), list):
                    buckets.append(tc['recordButtons'])
        for bucket in buckets:
            for b in bucket:
                if isinstance(b, dict) and str(b.get('buttonId') or b.get('id') or '') == bid:
                    return w, b
    # T44 S2 (v3): section-level action buttons live on a section's
    # header.buttons; the section id IS the widget id (SectionHeader is rendered
    # with widgetId = section id), so iter_widgets never yields them. Scan the
    # section headers of every view as a fallback.
    if isinstance(page_cfg, dict) and page_cfg.get('_v') == 3:
        for view in (page_cfg.get('views') or []):
            if not isinstance(view, dict):
                continue
            for sec in (view.get('sections') or []):
                if not isinstance(sec, dict) or str(sec.get('id') or '') != wid:
                    continue
                header = sec.get('header') or {}
                for b in (header.get('buttons') or []):
                    if isinstance(b, dict) and str(b.get('buttonId') or b.get('id') or '') == bid:
                        return header, b
    return None, None


def _role_allowed(button: dict, current) -> bool:
    """T917: the button's role gate. ONE predicate, shared with the op gate
    (permissions.button_role_allowed) since T2147 -- a section header is judged
    there by the buttons it carries, and the two must not drift."""
    from .permissions import button_role_allowed
    return button_role_allowed(button, current)


# ── n8n webhook dispatch (slice 2) ────────────────────────
_N8N_TIMEOUT = 25  # seconds


def _allowed_hosts() -> set:
    """Host allowlist for outbound webhook URLs (SSRF guard). Comma-separated
    N8N_WEBHOOK_HOSTS in env; the default is DEFAULT_WEBHOOK_HOSTS (outbound_http.py)."""
    return webhook_hosts()


def _hosts_hint() -> str:
    """Self-hosted (T2357): who can fix a refused host, and where."""
    return ('. The person who runs the server adds it to N8N_WEBHOOK_HOSTS in the .env file '
            '(Workspace, Integrations).') if is_self_hosted() else ''


def _require_webhook_url(url, ctx):
    """T2458 (R2-17): the one gate of every call that can carry the shared secret: https,
    a host of ours, and an address THIS workspace may call (outbound_http.tenant_may_call).
    -> the checked address (T2671); the caller sends to THIS, not to the text it had."""
    try:
        host, _path, checked = read_address(url)
    except AddressRefused as exc:
        raise HTTPException(status_code=400, detail='The webhook address ' + str(exc)) from None
    if host not in _allowed_hosts():
        raise HTTPException(status_code=400, detail=f'Webhook host not allowed: {host}' + _hosts_hint())
    if not tenant_may_call((ctx or {}).get('tenant_id'), checked):
        hint = (' The person who runs the server adds the workspace to N8N_WEBHOOK_TENANTS in the '
                '.env file.') if is_self_hosted() else ''
        raise HTTPException(status_code=403, detail='This workspace may not call this webhook address.' + hint)
    return checked


def _derive_test_url(url):
    """n8n exposes TWO urls off one webhook node path: /webhook/<id> (production,
    live only once the workflow is activated) and /webhook-test/<id> (test, live
    only while "Listen for test event" is armed, captures a single event). The
    button stores the PRODUCTION url; the test url is derived by swapping the
    path segment. Returns None when the url isn't an n8n-style /webhook/ url (the
    designer must then supply an explicit testUrl override)."""
    if not url or not isinstance(url, str):
        return None
    u = url.strip()
    if '/webhook-test/' in u:
        return u                                   # already a test url
    if '/webhook/' in u:
        return u.replace('/webhook/', '/webhook-test/', 1)
    return None


def _resolve_table_name(table_id):
    """Look up a Baserow table name by id (server-side; never trust the client
    for this). Returns None on any failure -- name is best-effort metadata."""
    if table_id is None:
        return None
    try:
        conn = pg_connect()
        try:
            cur = conn.cursor()
            cur.execute('SELECT name FROM database_table WHERE id = %s', (table_id,))
            row = cur.fetchone()
            return row[0] if row else None
        finally:
            conn.close()
    except Exception:
        return None


def _build_webhook_payload(button, action, context, ctx, page_id, widget_id, block_id=None, record_table_id=None):
    """Assemble the JSON body POSTed to n8n. actor is the username only -- never
    the user dict / password.

    T2405 (point 4): the record part (tableId, rowId, recordUuid, fields) is
    rebuilt on the SERVER -- a table outside the caller's tenant is dropped, and
    fields is the row as the caller may read it, never the client's copy
    (action_webhook_guard.server_webhook_context)."""
    from .action_webhook_guard import server_webhook_context
    rec = server_webhook_context(context, ctx, record_table_id=record_table_id)
    table_id = rec.get('tableId')
    payload = {
        'source':   'edablo',
        'pageId':   page_id,
        'widgetId': widget_id,
        'buttonId': button.get('buttonId') or button.get('id'),
        'label':    button.get('label'),
        'tableId':  table_id,
        'tableName': _resolve_table_name(table_id),
        'actor':    (ctx.get('session') or {}).get('login'),
        'role':     ctx.get('role'),
        'ts':       time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
    }
    # E2x: blockId identifies the record-layout block the button lives on.
    if block_id is not None:
        payload['blockId'] = block_id
    # Record-level context -- server-read (T2405), same keys as before.
    for k in ('rowId', 'recordUuid', 'fields'):
        if rec.get(k) is not None:
            payload[k] = rec[k]
    # Static extras declared on the button config.
    extra = action.get('payload')
    if isinstance(extra, dict) and extra:
        payload['extra'] = extra
    return payload


def _post_webhook(url, method, payload, headers, timeout):
    # T2405 (point 3): never follow a redirect. requests keeps custom headers on a
    # redirect to ANOTHER host, so a 30x would hand X-EDABLO-Secret to wherever it
    # points. n8n webhooks do not redirect; a 3xx comes back as an answer instead.
    import requests as _requests
    if method == 'GET':
        return _requests.get(url, params={'payload': json.dumps(payload)}, headers=headers, timeout=timeout,
                             allow_redirects=False)
    return _requests.post(url, json=payload, headers=headers, timeout=timeout, allow_redirects=False)


log = logging.getLogger(__name__)

# n8n's answer when the PATH exists but not under the method we used. Measured
# against live n8n 2026-08-27 (T1193):
#   {"code":404,"message":"This webhook is not registered for POST requests.
#                          Did you mean to make a GET request?"}
# It names the method that WOULD work, which is the whole answer to the bug --
# so we parse it out and say it in our own words too, rather than hoping the
# designer reads to the end of a quoted sentence.
# The suggestion clause is OPTIONAL on purpose: the first half ("not registered
# for POST requests") is what identifies the case, the second ("Did you mean to
# make a GET request?") is what lets us name the cure. n8n corroborates the
# split structurally -- it omits the `hint` key for this 404 and sets one for
# every other 404 -- but only the prose carries the method NAME, so the prose is
# what we read, and we still recognise the case if the suggestion ever goes away.
_N8N_METHOD_MISMATCH = re.compile(
    r'not registered for\s+(?P<got>[A-Za-z]+)\s+requests?'
    r'(?:.*?make\s+an?\s+(?P<want>[A-Za-z]+)\s+request)?',
    re.IGNORECASE | re.DOTALL)

_UPSTREAM_MAX = 400


def _upstream_message(resp):
    """What the upstream service ACTUALLY said, bounded. '' when it said nothing
    quotable.

    n8n replies to a failed webhook call with {"code","message","hint"}; the
    hint is where "the workflow must be active" and "click Execute workflow"
    live, so both fields are worth carrying.
    """
    try:
        data = resp.json()
    except ValueError:   # T1300: requests' JSONDecodeError is a ValueError; a non-JSON body is the only expected failure
        return (getattr(resp, 'text', '') or '').strip()[:_UPSTREAM_MAX]
    if isinstance(data, dict):
        parts = [str(data[k]).strip() for k in ('message', 'hint') if data.get(k)]
        if parts:
            return ' '.join(parts)[:_UPSTREAM_MAX]
    return (getattr(resp, 'text', '') or '').strip()[:_UPSTREAM_MAX]


def _webhook_error_detail(resp, what='Webhook'):
    """One line the designer can ACT on: our frame plus the service's own words.

    T1193: three surfaces reported "returned 404" while n8n was answering, every
    single time, with the sentence that solved it -- including which method to
    use. A status code is not a diagnosis; never collapse an upstream error to
    one. The method mismatch gets promoted to the front because it is both the
    commonest cause and the one whose fix lives in OUR UI (the button's Method
    field), not in n8n.
    """
    said = _upstream_message(resp)
    m = _N8N_METHOD_MISMATCH.search(said)
    if m:
        got = m.group('got').upper()
        want = (m.group('want') or '').upper()
        cure = (f'Set the button\'s Method to {want}, or change the method on the n8n Webhook node.'
                if want else
                "Change the button's Method, or the method on the n8n Webhook node, so the two agree.")
        registered = f' but n8n has this path registered for {want}' if want else ' but n8n has it registered for another method'
        return f'{what} was sent as {got},{registered}. {cure} n8n said: {said}'
    if said:
        return f'{what} returned {resp.status_code}: {said}'
    return f'{what} returned {resp.status_code}'


def _webhook_transport_detail(exc, what='Webhook'):
    """A call that never got an answer: say WHICH way it failed.

    The three call sites used to carry byte-identical `f'...: {exc}'` lines, and
    a bare requests exception often str()s to something like '' or a bare URL --
    so a connect timeout, a TLS failure and a refused connection all reached the
    designer looking the same. The class name is the one word that separates
    them, and it costs nothing to keep.

    T2494: a READ timeout is not a failed delivery. The workflow has the call and may
    still finish, so "could not be delivered" invited a second press (and a second mail).
    """
    from requests.exceptions import ReadTimeout
    if isinstance(exc, ReadTimeout):
        return (f'{what} was sent, but no answer came within {_N8N_TIMEOUT} seconds. The workflow may still '
                'finish: check the result before you press again.')
    name = type(exc).__name__
    text = str(exc).strip()
    return f'{what} could not be delivered ({name}){": " + text if text else ""}'


def _webhook_failure_status(resp) -> int:
    """T1353: the status the PANEL answers when the user's webhook answered badly.

    Same rule as T1292's _bulk_failure_status, one layer out: a proven upstream 4xx
    is a refusal with a definite outcome, so it must not wear 502 -- which says "we
    do not know whether it landed" and, for a webhook, reads to the designer as
    "the panel broke" instead of "your n8n is not listening on that path". Upstream
    5xx and every transport failure stay 502, because there the uncertainty is real.

    409 rather than the upstream code, deliberately: this router's own 403 already
    means "your role may not run this action" and its 404 means "button not found"
    (useActions.js branches on both), so mirroring upstream would answer a question
    the client did not ask. 409 is already this file's idiom for "your n8n setup is
    wrong, and here is the cure" -- T1193 carved out exactly one such case (the test
    listener that is not armed); this finishes the carve-out for the rest.

    Measured: five GlitchTip issues on 2026-08-27 (webhook 404, method mismatch,
    ConnectionError), every one of them a designer's configuration, all filed as
    panel faults."""
    try:
        code = int(getattr(resp, 'status_code', 0) or 0)
    except (TypeError, ValueError):
        return 502
    return 409 if 400 <= code < 500 else 502


def _log_fire_and_forget(url, resp=None, exc=None):
    """awaitResult=false means the USER is not told -- it never meant nobody is.
    A 404 that reaches no one is how a button reports success while doing
    nothing (T1193)."""
    if exc is not None:
        log.warning('fire-and-forget webhook %s failed: %s', url, exc)
    elif resp is not None and resp.status_code >= 400:
        log.warning('fire-and-forget webhook %s -> %s', url, _webhook_error_detail(resp))


def _load_record_layout_button(table_id, layout_id, widget_id, button_id, tenant_id=None, namespace=None):
    """Resolve a button defined in a record-detail layout's `buttons` widget.
    Read from record_layouts/{tableId}.json ON THE SERVER (never trusted from the
    client) -- same trust model as page-config buttons. Tenant-guarded (404
    cross-tenant). `namespace` (NS_DRAFT/NS_LIVE) picks the interface-config
    namespace; None falls back to live (record_layouts_dir default). Returns the
    button dict or None."""
    if table_id is None or widget_id is None:
        return None
    try:
        tid = int(table_id)
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail='Invalid tableId')
    require_table_in_tenant(tid, tenant_id)            # 404 cross-tenant
    path = os.path.join(record_layouts_dir(tenant_id, namespace), f'{tid}.json')
    if not os.path.exists(path):
        return None
    with open(path, encoding='utf-8') as f:
        cfg = normalize_record_layouts(json.load(f), tid)
    layouts = cfg.get('layouts') or []
    bid = str(button_id)
    wid = str(widget_id)

    def _in_layout(layout):
        if not isinstance(layout, dict):
            return None
        # Legacy flat layout: layout.widgets[widget_id].config.buttons. E2x: buttons
        # may live on ANY block carrying config.buttons (the standalone `buttons`
        # widget OR a section_header / text block) -- type is not gated.
        w = (layout.get('widgets') or {}).get(wid)
        if isinstance(w, dict):
            for b in ((w.get('config') or {}).get('buttons') or []):
                if isinstance(b, dict) and str(b.get('buttonId') or b.get('id') or '') == bid:
                    return b
        # T44 sections mode: a sections-mode record layout has NO top-level widgets
        # map (normalize_record_layouts pops it). Section-level buttons live on
        # layout.sections[].header.buttons -- the record-detail SectionHeader sends
        # the SECTION id as widget_id -- while a body block's buttons live on
        # section.body.widgets[widget_id].config.buttons. Mirrors _find_button's v3
        # page fallback. Without this, section-header buttons 404 ("Button not found").
        for sec in (layout.get('sections') or []):
            if not isinstance(sec, dict):
                continue
            if str(sec.get('id') or '') == wid:
                for b in (((sec.get('header') or {}).get('buttons')) or []):
                    if isinstance(b, dict) and str(b.get('buttonId') or b.get('id') or '') == bid:
                        return b
            bw = ((sec.get('body') or {}).get('widgets') or {}).get(wid)
            if isinstance(bw, dict):
                for b in ((bw.get('config') or {}).get('buttons') or []):
                    if isinstance(b, dict) and str(b.get('buttonId') or b.get('id') or '') == bid:
                        return b
        return None

    # T937: an explicit layoutId means THAT layout and nothing else -- naming one
    # that is gone resolves to nothing, not to a stand-in (T913/T927/T931 applied
    # to the action path). With no layoutId the widget id decides: since T936 it
    # belongs to exactly one layout, so a single match is the answer, while 2+
    # (pre-T936 twins, which drift apart once edited) is a refusal rather than a
    # coin flip over which webhook fires.
    if layout_id:
        layout = next((l for l in layouts if l.get('layoutId') == layout_id), None)
        return _in_layout(layout) if layout else None
    hits = [b for b in (_in_layout(l) for l in layouts) if b is not None]
    return hits[0] if len(hits) == 1 else None


@router.post('/api/actions/run')
# T299b: all four handlers below flipped from `async def` to sync `def`
# (threadpool). None of them awaited anything, so every blocking call --
# _post_webhook / requests with _N8N_TIMEOUT, config reads, PG -- ran ON the
# event loop; one slow webhook froze the whole server (the T299 bug class).
def run_action(body: dict, ctx=Depends(require_auth)):
    button_id = body.get('buttonId')
    rl        = body.get('recordLayout')
    if not button_id:
        raise HTTPException(status_code=400, detail='buttonId is required')

    # Two server-authoritative sources for the button definition:
    #   recordLayout -> record_layouts/{tableId}.json (record-detail buttons widget)
    #   page         -> page_configs/{pageId}.json    (table header / record buttons)
    if isinstance(rl, dict):
        page_id   = None
        widget_id = rl.get('widgetId')
        # T58/T63: a designer firing a button from the embedded record-layout
        # designer sends draft:true -> resolve the def from the DRAFT namespace
        # so WIP buttons are testable before publish. interface_namespace gates
        # this on can_design, so a non-designer sending draft:true still gets live.
        ns        = interface_namespace(ctx, bool(rl.get('draft')))
        button    = _load_record_layout_button(
            rl.get('tableId'), rl.get('layoutId'), widget_id, button_id, ctx.get('tenant_id'), namespace=ns)
    else:
        page_id   = body.get('pageId')
        widget_id = body.get('widgetId')
        if not page_id or widget_id is None:
            raise HTTPException(status_code=400, detail='pageId, widgetId and buttonId are required')
        # T58/T63 parity with the record-layout branch above: a designer firing a
        # button while editing/previewing the DRAFT interface sends draft:true, so
        # the button is resolved from the draft page-config -- where page-config
        # writes always land (router_pageconfig). Without this a freshly authored
        # (unpublished) button 404s as 'not found'. interface_namespace gates draft
        # on can_design, so a non-designer sending draft:true still reads live.
        ns        = interface_namespace(ctx, bool(body.get('draft')))
        page_cfg = _load_page(page_id, ctx.get('tenant_id'), namespace=ns)
        _widget, button = _find_button(page_cfg, widget_id, button_id)
    if not button:
        raise HTTPException(status_code=404, detail='Button not found')
    if button.get('visibility') == 'hidden' or button.get('hidden') is True:
        raise HTTPException(status_code=404, detail='Button not found')

    # T2405 (point 2): a page button is reachable only through its page and its
    # widget/section. Without this a role shut out of the page (sidebar) or of the
    # widget/section (visibleTo, ownerOnly) could still run the button over the API
    # with known ids -- the button's own roles default to "all". Same gate every
    # data read on that page already passes (is_widget_accessible also applies
    # nav_page_blocked; a section id is judged by its header, T2147).
    if not isinstance(rl, dict):
        from .permissions import is_widget_accessible
        if not is_widget_accessible(ctx, page_id, str(widget_id)):
            raise HTTPException(status_code=403, detail='Your role is not allowed to run this action')
    else:   # T2455 (R2-18): the record twin -- the card's table, and the widget or section the button sits on
        from .widget_context import require_record_block_open
        require_record_block_open(ctx, rl.get('tableId'), widget_id, ns, 'Your role is not allowed to run this action')
    if not _role_allowed(button, ctx):
        raise HTTPException(status_code=403, detail='Your role is not allowed to run this action')

    action = button.get('action') or {}
    kind   = action.get('kind')

    if kind == 'url':
        src = action.get('urlSource') or 'static'
        if src == 'static':
            url = action.get('url')
        else:
            # T1956: the address comes from the record this button sits on.
            from .action_url import resolve_url
            if not isinstance(rl, dict):
                raise HTTPException(status_code=400, detail='A url taken from a field is only available on a record button')
            try:
                tid_, rid_ = int(rl.get('tableId')), int((body.get('context') or {}).get('rowId'))
            except (TypeError, ValueError):
                raise HTTPException(status_code=400, detail='This url action needs a record')
            conn = pg_connect()
            try:
                id_to_title = {int(fid): name for fid, name, _m in field_catalog(conn.cursor(), tid_)}
            finally:
                conn.close()
            from .router_baserow import get_table_record
            resp = get_table_record(table_id=str(tid_), row_id=rid_, pageId=None, widgetId=None, current=ctx)
            row = json.loads(resp.body.decode('utf-8') if isinstance(resp.body, (bytes, bytearray)) else resp.body)
            url = resolve_url(action, row, id_to_title)
        if not url or not isinstance(url, str):
            raise HTTPException(status_code=400, detail='Action has no url')
        low = url.strip().lower()
        if not (low.startswith('http://') or low.startswith('https://')):
            raise HTTPException(status_code=400, detail='Only http(s) urls are allowed')
        return JSONResponse({'ok': True, 'kind': 'url', 'url': url, 'source': src})

    if kind == 'form':
        table_id = action.get('tableId')
        if not table_id:
            raise HTTPException(status_code=400, detail='Form action has no tableId')
        return JSONResponse({'ok': True, 'kind': 'form', 'tableId': str(table_id), 'formId': action.get('formId') or None})

    if kind == 'delete':
        # T775: a record-only kind. The target is THE record the button renders
        # in, so the action exists only on a record surface -- a page button has
        # no single row and the client never offers the kind there.
        #
        # NOTHING IS DELETED HERE, deliberately. The client runs the ordinary
        # row-delete endpoint, which owns the delete permission gate, the audit
        # entry and the SSE fan-out, and lands on the session undo stack. This
        # branch is the ROLE gate on the button (above) plus target resolution:
        # one delete path in the app, not two.
        #
        # tableId comes from the SERVER-resolved record layout, which
        # _load_record_layout_button already tenant-checked
        # (require_table_in_tenant); only the row id is runtime context, so it is
        # the one value validated here.
        if not isinstance(rl, dict):
            raise HTTPException(status_code=400, detail='Delete action is only available on a record button')
        table_id = rl.get('tableId')
        try:
            row_id = int((body.get('context') or {}).get('rowId'))
        except (TypeError, ValueError):
            raise HTTPException(status_code=400, detail='Delete action needs a rowId')
        if not table_id or row_id <= 0:
            raise HTTPException(status_code=400, detail='Delete action needs a rowId')
        return JSONResponse({'ok': True, 'kind': 'delete', 'tableId': str(table_id), 'rowId': row_id})

    if kind == 'setValues':
        # T1528: "set field values" -- the root T1531 (the stages stepper) waits on.
        #
        # NOTHING IS WRITTEN HERE, deliberately, exactly as with kind='delete'
        # above. The client runs the ordinary row-PATCH endpoint, which owns the
        # field-level write gate (_reject_hidden_write), the audit entry, the SSE
        # fan-out and the session undo stack. One write path in the app, not two.
        #
        # WHY NOT THE FORM PATH, which looks like the natural home ("a form also
        # sets field values", and someone will want to move this there for
        # consistency): the form path passes skip_edit_roles=True to
        # _reject_hidden_write, because _enforce_form has already stripped the
        # role's blocked input and legitimately keeps server-owned locked /
        # currentUser values that must not be re-gated. That makes it SILENT about
        # a field the role may not write -- correct for a form, fatal here. A
        # button that says "Approve", confirms, and changes nothing is worse than
        # no button at all. Measured on the ordinary path 2026-09-11 (sandbox
        # table 938, field_15152 editRoles=['role3'], caller role1):
        #   blocked field alone        -> 403 "No access to one or more fields"
        #   same caller, allowed field -> 200        (so the 403 is about the FIELD)
        #   both in ONE body           -> 403, and the allowed field stays UNCHANGED
        # The last one is what matters for this kind: it writes SEVERAL fields, so
        # a partial apply would leave the record in a state nobody asked for while
        # the button reported failure. It does not partially apply.
        #
        # `values` comes from the SERVER-resolved button, never from the request:
        # the client is not trusted with action internals (same rule as url /
        # webhook), so it cannot aim this at a field the button does not name.
        values = action.get('values')
        if not isinstance(values, dict) or not values:
            raise HTTPException(status_code=400, detail='Set-values action has no values')
        if not isinstance(rl, dict) and action.get('scope') == 'selected':
            # T2035: a table-widget button acting on the SELECTED rows.
            from .action_selected import resolve_selected
            return JSONResponse(resolve_selected(values, body.get('context') or {}, ctx, page_id, widget_id))
        if not isinstance(rl, dict):
            # Record-only for the same reason delete is: the target is THE record
            # the button renders in, and a page button has no single row.
            raise HTTPException(status_code=400,
                                detail='Set-values action is only available on a record button')
        table_id = rl.get('tableId')
        try:
            row_id = int((body.get('context') or {}).get('rowId'))
        except (TypeError, ValueError):
            raise HTTPException(status_code=400, detail='Set-values action needs a rowId')
        if not table_id or row_id <= 0:
            raise HTTPException(status_code=400, detail='Set-values action needs a rowId')
        # The stored config keys values by FIELD ID, and the row PATCH wants field
        # TITLES (user_field_names). Resolving here, server-side, is the whole
        # reason the config does not simply store titles: a renamed field would
        # silently stop being written, and the button would keep reporting
        # success -- the config would name a field that no longer exists under
        # that name. Ids survive renames; titles are a rendering of them.
        #
        # A field id that is no longer in the table REFUSES rather than being
        # dropped: a button that sets two of the three fields it promises is
        # worse than one that says it cannot run.
        conn = pg_connect()
        try:
            cur = conn.cursor()
            id_to_title = {int(fid): name for fid, name, _model in field_catalog(cur, int(table_id))}   # int-ok: the stored record layout
        finally:
            conn.close()
        resolved, missing = {}, []
        # T2035: a source computed from the record's OWN value (next Friday after
        # the current date) needs the row -- read once, through the ordinary scoped
        # read, so a row the caller may not see is a 404 here as everywhere.
        cur_row = {}
        if any(isinstance(v, dict) and v.get('src') in VALUE_SOURCES for v in values.values()):
            from .router_baserow import get_table_record
            resp = get_table_record(table_id=str(table_id), row_id=row_id, pageId=None, widgetId=None, current=ctx)
            cur_row = json.loads(resp.body.decode('utf-8') if isinstance(resp.body, (bytes, bytearray)) else resp.body)
        for key, val in values.items():
            try:
                fid = int(str(key).replace('field_', ''))
            except (TypeError, ValueError):
                missing.append(str(key)); continue
            title = id_to_title.get(fid)
            if title is None:
                missing.append(str(key))
            else:
                # T1528: literals pass through, dynamic sources resolve here --
                # AFTER the field is known to exist, so a button naming a dead
                # field still fails with that (clearer) reason first.
                resolved[title] = _resolve_dynamic_value(val, ctx, base_value(val, title, cur_row, id_to_title))
        if missing:
            raise HTTPException(status_code=422, detail={
                'error': 'This button names field(s) that are no longer in the table',
                'fields': missing})
        out = {'ok': True, 'kind': 'setValues', 'tableId': str(table_id), 'rowId': row_id, 'values': resolved}
        from . import also_set   # T2602: values for the linked records, each one checked before the first write
        if also_set.has(action):
            out['also'] = also_set.resolve(action['alsoSet'], table_id, also_set.read(table_id, row_id, ctx), ctx)
        return JSONResponse(out)

    if kind == 'n8n':
        from . import public_demo   # T2386: the demo calls nothing outside
        public_demo.refuse_outbound(ctx)
        url = action.get('url')
        if not url or not isinstance(url, str):
            raise HTTPException(status_code=400, detail='Action has no url')
        url = _require_webhook_url(url, ctx)

        method  = (action.get('method') or 'POST').upper()
        if method not in ('POST', 'GET'):
            method = 'POST'
        await_result = action.get('awaitResult', True)
        payload = _build_webhook_payload(button, action, body.get('context'), ctx, page_id, widget_id,
                                         block_id=(widget_id if isinstance(rl, dict) else None),
                                         record_table_id=(rl.get('tableId') if isinstance(rl, dict) else None))

        headers = secret_headers(url, base={'Content-Type': 'application/json'}, tenant=ctx.get('tenant_id'))   # T2443

        if not await_result:
            # Fire-and-forget on a daemon thread; return immediately.
            def _bg():
                try:
                    _log_fire_and_forget(url, resp=_post_webhook(url, method, payload, headers, _N8N_TIMEOUT))
                except Exception as exc:
                    _log_fire_and_forget(url, exc=exc)
            threading.Thread(target=_bg, daemon=True).start()
            return JSONResponse({'ok': True, 'kind': 'n8n', 'queued': True})

        # Await the webhook result and surface a compact summary to the client.
        try:
            resp = _post_webhook(url, method, payload, headers, _N8N_TIMEOUT)
        except Exception as exc:
            raise HTTPException(status_code=502, detail=_webhook_transport_detail(exc))
        if resp.status_code >= 400:
            raise HTTPException(status_code=_webhook_failure_status(resp),
                                detail=_webhook_error_detail(resp))
        result = None
        try:
            result = resp.json()
        except Exception:
            txt = (resp.text or '')[:500]
            result = {'text': txt} if txt else None
        return JSONResponse({'ok': True, 'kind': 'n8n', 'status': resp.status_code, 'result': result})

    # Other kinds arrive in later slices (endpoint, built-in CRUD). 'pdf' USED to
    # live here (T45 S2/S5) and was removed in T755 S0: exporting is no longer an
    # action a button carries, it is the icon on a page, a section header (T741)
    # and the record toolbar (T751), which call /api/pdf/page and /api/pdf/record
    # directly. A button restored from an old version snapshot never reaches this
    # -- the client drops unknown kinds before rendering (utils/actionKinds) --
    # and if one somehow does, it lands on the 501 below like any retired kind.
    raise HTTPException(status_code=501, detail=f'Action kind not supported yet: {kind!r}')


@router.post('/api/actions/test-webhook')
def test_webhook(body: dict, ctx=Depends(require_auth)):
    """Design-time "Play test" for an n8n webhook button. Fires the TEST url
    (/webhook-test/...) so a designer can arm "Listen for test event" in n8n and
    capture the exact payload shape a real press will send -- WITHOUT touching
    the button's production url or swapping addresses back and forth.

    DESIGNER-ONLY (can_design). This deliberately accepts the url from the client
    rather than re-deriving it from a page/record-layout locator (the locator
    isn't available in every designer surface), but it preserves the ONE
    security-relevant invariant of /api/actions/run: the server only ever POSTs
    to an allowlisted n8n host over https. A designer can already fire any
    allowlisted webhook via a real button, so this widens nothing for end users.

    The payload is assembled by the SAME _build_webhook_payload used in
    production, so what n8n captures in test == what it receives live (plus a
    test:true marker). A picked sample row (context.rowId + context.fields)
    reproduces a record-scoped press; omitting it reproduces a header press."""
    if not can_design(ctx):
        raise HTTPException(status_code=403, detail='Only designers can run a test webhook')
    from . import public_demo   # T2458: as in run_action and fire_url
    public_demo.refuse_outbound(ctx)

    prod_url = body.get('url')
    override = (body.get('testUrl') or '').strip()
    test_url = override or _derive_test_url(prod_url)
    if not test_url:
        raise HTTPException(status_code=400,
            detail='No test URL: the webhook URL is not an n8n /webhook/ URL — set a Test URL override')
    # T2458: a TEST fires a test address. Without this testUrl was a way to run any
    # production workflow with a made-up payload.
    test_url = _require_webhook_url(test_url, ctx)
    if not read_address(test_url).path.startswith('/webhook-test/'):
        raise HTTPException(status_code=400, detail='A test URL must be an n8n /webhook-test/ address')

    method = (body.get('method') or 'POST').upper()
    if method not in ('POST', 'GET'):
        method = 'POST'

    button = {'buttonId': body.get('buttonId'), 'label': body.get('label')}
    action = {'payload': body.get('payload')}
    context = body.get('context') if isinstance(body.get('context'), dict) else {}
    payload = _build_webhook_payload(
        button, action, context, ctx, body.get('pageId'), body.get('widgetId'))
    payload['test'] = True

    headers = secret_headers(test_url, base={'Content-Type': 'application/json'}, tenant=ctx.get('tenant_id'))   # T2443

    if body.get('awaitResult') is False:
        def _bg():
            try:
                _log_fire_and_forget(test_url, resp=_post_webhook(test_url, method, payload, headers, _N8N_TIMEOUT))
            except Exception as exc:
                _log_fire_and_forget(test_url, exc=exc)
        threading.Thread(target=_bg, daemon=True).start()
        return JSONResponse({'ok': True, 'kind': 'n8n', 'test': True, 'queued': True, 'testUrl': test_url})

    try:
        resp = _post_webhook(test_url, method, payload, headers, _N8N_TIMEOUT)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=_webhook_transport_detail(exc, 'Test webhook'))
    result = None
    try:
        result = resp.json()
    except Exception:
        txt = (resp.text or '')[:500]
        result = {'text': txt} if txt else None
    # A 404 on a TEST url usually means the one-shot listener is not armed --
    # but NOT always, and until T1193 every 404 got that message. A method
    # mismatch was therefore answered with "click Listen for test event", which
    # sends the designer to press a button in n8n that cannot fix it. Ask the
    # response which 404 this is instead of assuming, and carry n8n's own words
    # either way.
    detail = _webhook_error_detail(resp, 'Test webhook')
    if resp.status_code == 404 and not _N8N_METHOD_MISMATCH.search(_upstream_message(resp)):
        raise HTTPException(status_code=409,
            detail='n8n test webhook is not listening — click "Listen for test event" in n8n, then retry. ' + detail)
    if resp.status_code >= 400:
        raise HTTPException(status_code=_webhook_failure_status(resp), detail=detail)
    return JSONResponse({'ok': True, 'kind': 'n8n', 'test': True, 'status': resp.status_code,
                         'result': result, 'testUrl': test_url})


@router.post('/api/actions/fire-url')
def fire_url(body: dict, ctx=Depends(require_auth)):
    """Fire a SILENT formula button (field_meta.webhookSilent) server-side, without
    the browser navigating. T2405 (point 1): the request names the CELL --
    {tableId, rowId, fieldId} -- and the server reads the URL from it through the
    caller's own scoped row read; a URL in the body is refused. Before, any
    logged-in user could send any URL on an allowlisted host and the server added
    the n8n secret. Host allowlist + https stay (SSRF guard); redirects are not
    followed (point 3). GET by default (a formula button is a GET link)."""
    from . import public_demo   # T2386: the demo calls nothing outside
    public_demo.refuse_outbound(ctx)
    from .action_webhook_guard import resolve_silent_button_url
    u = resolve_silent_button_url(body if isinstance(body, dict) else {}, ctx)
    u = _require_webhook_url(u, ctx)
    method = (body.get('method') or 'GET').upper()
    if method not in ('GET', 'POST'):
        method = 'GET'
    headers = secret_headers(u, tenant=ctx.get('tenant_id'))   # T2443
    import requests as _requests
    try:
        if method == 'POST':
            resp = _requests.post(u, headers=headers, timeout=_N8N_TIMEOUT, allow_redirects=False)
        else:
            resp = _requests.get(u, headers=headers, timeout=_N8N_TIMEOUT, allow_redirects=False)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=_webhook_transport_detail(exc))
    if resp.status_code >= 400:
        raise HTTPException(status_code=_webhook_failure_status(resp),
                            detail=_webhook_error_detail(resp))
    return JSONResponse({'ok': True, 'status': resp.status_code})


def _collect_record_buttons(page_cfg: dict, widget_id: str) -> list:
    """Return the recordButtons list for a widget (drawer-scoped buttons).
    Searched in the same places as _find_button: flat config + each view's
    typeConfig. First non-empty list wins."""
    wid = str(widget_id)
    for w in _iter_widgets(page_cfg):
        if str(w.get('id') or w.get('widgetId') or w.get('i') or '') != wid:
            continue
        cfg = w.get('config')
        if isinstance(cfg, dict) and isinstance(cfg.get('recordButtons'), list) and cfg['recordButtons']:
            return cfg['recordButtons']
        for v in (w.get('views') or []):
            if not isinstance(v, dict):
                continue
            tc = v.get('typeConfig')
            if isinstance(tc, dict) and isinstance(tc.get('recordButtons'), list) and tc['recordButtons']:
                return tc['recordButtons']
    return []


def _public_button(b: dict) -> dict:
    """Render-safe projection of a button for the client: never expose action
    internals (urls, secrets). The client renders this and sends buttonId back
    to /api/actions/run, which re-reads the full definition server-side."""
    return {
        'buttonId': b.get('buttonId') or b.get('id'),
        'label':    b.get('label'),
        'icon':     b.get('icon'),
        'style':    b.get('style'),
        'confirm':  b.get('confirm'),
    }


@router.get('/api/actions/buttons')
def list_record_buttons(pageId: str, widgetId: str, draft: bool = False, ctx=Depends(require_auth)):
    """List the record-detail buttons for a widget, filtered to the caller's
    role. Used by the record body / drawer to know which buttons to show.

    T940: `draft` picks the namespace, exactly like every other interface-config
    GET (the client adds it through state/interfaceView.withDraft). Without it
    this endpoint always answered from LIVE, so a designer who had just added a
    record button saw an empty strip in Designer AND in View-As until publish --
    while POST /api/actions/run already honoured the same flag, so the button
    the designer could not see was one the server was willing to run.
    interface_namespace gates draft on can_design, so a non-designer asking for
    draft still gets live."""
    if not pageId or not widgetId:
        raise HTTPException(status_code=400, detail='pageId and widgetId are required')
    from .permissions import is_widget_accessible   # T2455 (R2-40): a widget the role cannot open lists no buttons
    page_cfg = _load_page(pageId, ctx.get('tenant_id'),
                          namespace=interface_namespace(ctx, bool(draft)))
    out = []
    for b in (_collect_record_buttons(page_cfg, widgetId) if is_widget_accessible(ctx, pageId, str(widgetId)) else []):
        if isinstance(b, dict) and b.get('visibility') != 'hidden' and b.get('hidden') is not True and _role_allowed(b, ctx):
            out.append(_public_button(b))
    return JSONResponse({'buttons': out})
