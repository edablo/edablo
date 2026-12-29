# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/baserow_ws.py
from contextlib import closing
import asyncio
import json, logging
from . import sse as sse_manager
from .pg import pg_connect
from .tenant_manager import all_app_ids
from .baserow_admin import get_admin_jwt, BaserowJwtUnavailable

log = logging.getLogger(__name__)
from .baserow_client import BASEROW_URL   # T1347: one default, in one place
BASEROW_WS  = BASEROW_URL.replace('https://', 'wss://').replace('http://', 'ws://') + '/ws/core/'

_MAX_FRAME = 32 * 1024 * 1024   # T2404: ~250x the 128 KB the platform logs as its largest request body
_PARSE_INLINE = 256 * 1024
_APP_COUNT = [0]
_FRAME_MAX = [0]


def _note_frame(n: int) -> None:
    """Log every new largest frame above 256 KB: the number the cap is judged by."""
    if n > _PARSE_INLINE and n > _FRAME_MAX[0]:
        _FRAME_MAX[0] = n
        log.info(f'[BaserowWS] largest frame so far: {n} bytes (cap {_MAX_FRAME})')


def _resolve_watched_tables() -> list[int]:
    """All non-trashed table ids across every Baserow app the panel serves
    (built-in + provisioned tenants), resolved live from Postgres on each
    (re)connect and every _RESYNC_S on the live socket - new tables/tenants are
    picked up with zero hardcoding. Returns [] on failure (self-heals next round)."""
    app_ids = all_app_ids()
    _APP_COUNT[0] = len(app_ids)   # T2404: the log line reads this instead of calling all_app_ids() on the loop
    if not app_ids:
        return []
    try:
        with closing(pg_connect(connect_timeout=5)) as conn:
            cur = conn.cursor()
            cur.execute(
                'SELECT id FROM database_table WHERE NOT trashed AND database_id = ANY(%s) ORDER BY id',
                (app_ids,))
            ids = [r[0] for r in cur.fetchall()]
        return ids
    except Exception as e:
        log.warning(f'[BaserowWS] table resolve failed: {e}')
        return []


# T1008: Baserow checks the JWT once, when the socket opens (ws/auth.py), and never
# closes an open socket because the token expired. So the socket is not re-opened
# for the token. What the old 9-minute reconnect also did was pick up new tables;
# _follow_new_tables does that on the live socket instead. The hourly renewal stays
# as a bound on anything else that could go stale on a long-lived connection.
_RESYNC_S = 540
_MAX_LIFE_S = 3600

# T2494: a table made a minute ago had NO live updates until the next round, up to nine
# minutes later. A page that opens with a table this socket does not follow asks for a
# round at once (sse.register -> want_tables), however the table was made.
_watched: set = set()      # what the open socket follows
_asked: set = set()        # asked for and not followed yet: one extra round per table, not one per tab
_wake = None               # asyncio.Event, owned by the loop of _follow_new_tables


def want_tables(table_ids) -> None:
    """Called on the event loop when a client subscribes. Cheap when everything is known."""
    new = {int(t) for t in table_ids if str(t).isdigit()} - _watched - _asked
    if new and _wake is not None:
        _asked.update(new)
        _wake.set()


def _get_jwt() -> str:
    """Fresh admin JWT for the WS loop. force_refresh=True bypasses the shared
    cache (the loop owns the reconnect timing); retry_transient
    rides out a Baserow restart instead of reporting it as an auth failure
    (T683)."""
    return get_admin_jwt(force_refresh=True, retry_transient=True)


_ROW_KINDS = {'rows_created', 'rows_updated', 'rows_deleted',
              'row_created', 'row_updated', 'row_deleted'}


def _row_ids(msg: dict, mtype: str):
    """T1984: (changed, deleted) row ids carried by a Baserow row event, or
    (None, None) when the frame does not name its rows -- the caller then sends
    a table-only event and clients fall back to a full reload. Created and
    updated are both "changed": the client upserts either way."""
    try:
        if mtype in ('rows_created', 'rows_updated'):
            return [int(r['id']) for r in (msg.get('rows') or [])], []
        if mtype == 'rows_deleted':
            ids = msg.get('row_ids')
            if ids is None:
                ids = [r['id'] for r in (msg.get('rows') or [])]
            return [], [int(i) for i in ids]
        if mtype in ('row_created', 'row_updated'):
            return [int((msg.get('row') or {})['id'])], []
        if mtype == 'row_deleted':
            return [], [int(msg['row_id'])]
    except (KeyError, TypeError, ValueError):
        pass   # silent-ok: an unexpected frame shape degrades to a full reload, never to a missed one
    return None, None


async def _subscribe(ws, table_ids) -> None:
    for tid in table_ids:
        await ws.send(json.dumps({'page': 'table', 'table_id': tid}))


async def _follow_new_tables(ws, watched: set) -> None:
    """Subscribe the open socket to tables created since it connected. A failed
    resolve returns [] and therefore adds nothing; the next round retries."""
    global _watched, _wake
    loop = asyncio.get_running_loop()
    _watched, _wake = watched, asyncio.Event()
    _asked.clear()
    while True:
        try:
            await asyncio.wait_for(_wake.wait(), timeout=_RESYNC_S)
        except asyncio.TimeoutError:   # silent-ok: nobody asked, this is the regular round
            pass
        _wake.clear()
        try:
            new = [t for t in await loop.run_in_executor(None, _resolve_watched_tables) if t not in watched]
            if new:
                await _subscribe(ws, new)
                watched.update(new)
                for t in _asked.intersection(new):       # what changed while nobody listened
                    await sse_manager.broadcast(str(t))
                _asked.difference_update(new)
                log.info(f'[BaserowWS] subscribed to {len(new)} new table(s), {len(watched)} in total')
        except Exception as e:                                   # noqa: BLE001
            log.warning(f'[BaserowWS] new-table check failed: {e}')   # a dead socket ends _read_frames, not this


async def _run_ws(jwt: str):
    import websockets
    url = f"{BASEROW_WS}?jwt_token={jwt}"
    log.info('[BaserowWS] connecting...')
    # Baserow pushes large batch change-frames during bulk syncs; the websockets
    # default (1 MB) made the client reject them with 1009 (message too big) and
    # reconnect in a loop, dropping real-time updates. T2404: not unlimited
    # either -- one runaway frame would take the RAM of every tenant. The cap is
    # far above the biggest frame seen (_note_frame logs each new maximum).
    async with websockets.connect(url, ping_interval=20, ping_timeout=10, max_size=_MAX_FRAME) as ws:
        auth_msg = await asyncio.wait_for(ws.recv(), timeout=10)
        auth = json.loads(auth_msg)
        if not auth.get('success', False):
            raise RuntimeError(f'Auth failed: {auth_msg[:100]}')
        log.info(f"[BaserowWS] connected id={auth.get('web_socket_id')}")
        watched = await asyncio.get_running_loop().run_in_executor(None, _resolve_watched_tables)   # also sets _APP_COUNT
        await _subscribe(ws, watched)
        log.info(f'[BaserowWS] subscribed to {len(watched)} tables across {_APP_COUNT[0]} app(s)')
        follower = asyncio.create_task(_follow_new_tables(ws, set(watched)))
        try:
            await _read_frames(ws)
        finally:
            follower.cancel()


async def _read_frames(ws):
    async for raw in ws:
        try:
            _note_frame(len(raw))
            if len(raw) > _PARSE_INLINE:   # T2404: a big frame is parsed off the event loop
                msg = await asyncio.get_running_loop().run_in_executor(None, json.loads, raw)
            else:
                msg = json.loads(raw)
            mtype = msg.get('type', '')
            tid = (msg.get('table_id')
                   or msg.get('parameters', {}).get('table_id')
                   or (msg.get('field') or {}).get('table_id'))
            # skip page_add confirmations and pings
            if mtype in ('page_add', 'ping', ''):
                continue
            if tid and mtype in (
                'rows_created', 'rows_updated', 'rows_deleted',
                'row_created',  'row_updated',  'row_deleted',
                # E12 S1: schema changes refresh subscribed grids' row data
                # (a type conversion rewrites cell values server-side)
                'field_created', 'field_updated', 'field_deleted', 'field_restored',
            ):
                # Invalidate stat cache BEFORE broadcast
                # (so StatTile re-fetches fresh data when SSE arrives)
                try:
                    from .router_stat import _ROW_CACHE
                    _ROW_CACHE.pop(str(tid))
                # silent-ok: no cached entry (or no stat router) means there is nothing to invalidate
                except Exception:
                    pass
                if mtype.startswith('field_'):   # T2694: also a field made in Baserow itself
                    from .permissions_fields import forget_dependency_graph
                    forget_dependency_graph()
                from .people_map import table_changed
                table_changed(tid)   # T2673: a write made in Baserow itself counts at once too
                if mtype in _ROW_KINDS:   # T1984: row ids ride along -> clients re-read only these rows
                    changed, deleted = _row_ids(msg, mtype)
                    await sse_manager.broadcast(str(tid), changed=changed, deleted=deleted)
                else:
                    await sse_manager.broadcast(str(tid))
        except Exception as e:
            log.warning(f'[BaserowWS] parse error: {e}')


async def start_baserow_ws_loop():
    RECONNECT_DELAY = 5
    JWT_RETRY_DELAY = 30
    # T683: a Baserow restart takes the login down for tens of seconds, which is
    # normal operations, not an incident -- _get_jwt() already retries with a
    # backoff, and only after this many consecutive failed cycles (~2.5 min of
    # Baserow being unreachable) does it stop looking like a restart and become
    # an outage worth an ERROR (i.e. worth a GlitchTip event; WARNING is a
    # breadcrumb only). Credential failures never wait: they are not
    # BaserowJwtUnavailable and take the branch below.
    JWT_DOWN_CYCLES = 3
    jwt_failures = 0
    while True:
        try:
            jwt = await asyncio.get_running_loop().run_in_executor(None, _get_jwt)
            jwt_failures = 0
            log.info('[BaserowWS] JWT obtained')
            try:
                await asyncio.wait_for(_run_ws(jwt), timeout=_MAX_LIFE_S)
                log.info('[BaserowWS] closed by Baserow - reconnecting')
                await asyncio.sleep(RECONNECT_DELAY)
            except asyncio.TimeoutError:
                log.info('[BaserowWS] hourly renewal - reconnecting')
            except Exception as e:
                log.warning(f'[BaserowWS] ws error: {e}')
                await asyncio.sleep(RECONNECT_DELAY)
        except BaserowJwtUnavailable as e:
            jwt_failures += 1
            detail = getattr(e, 'detail', e)
            if jwt_failures >= JWT_DOWN_CYCLES:
                log.error(f'[BaserowWS] Baserow still unreachable after '
                          f'{jwt_failures} refresh cycles: {detail}')
            else:
                log.warning(f'[BaserowWS] JWT unavailable (cycle {jwt_failures}), '
                            f'looks like a Baserow restart: {detail}')
            await asyncio.sleep(JWT_RETRY_DELAY)
        except Exception as e:
            log.error(f'[BaserowWS] JWT error: {e}')
            await asyncio.sleep(30)
