# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2443 -- an admin act leaves a trace, and a new admin route cannot forget to.

Changing a role, suspending a customer, deleting a snapshot or publishing the
interface wrote nothing to panel.audit_log, so "who did this, and when" had no
answer. A call in every handler is what was forgotten thirty times; here the router
declares its acts once:

    router = APIRouter(route_class=audited_routes(
        update_user_role=admin_act("user.role", "email", "roles"),
        change_password=None,              # writes its own entry
    ))

A writing route (POST/PUT/PATCH/DELETE) that is not declared stops the program at
import. The entry is written after the route SUCCEEDED, with the caller resolved by
deps.get_current_user, the numbers in the path and ONLY the body fields named here:
name no password, token or link. Fail-open like log_change: a lost entry never
undoes the act.
"""
import json

from fastapi.concurrency import run_in_threadpool
from fastapi.routing import APIRoute

from .audit import log_change

_WRITES = {"POST", "PUT", "PATCH", "DELETE"}
_MAX_VALUE = 300        # characters of one recorded value


def remember_caller(request, current):
    """Called by the dependency that resolved the caller; returns it."""
    state = getattr(request, "state", None)
    if state is not None:
        state.caller = current
    return current


def skip_audit(request):
    """T2448: a handler that found nothing changed says so, and the entry is not written
    (Designer autosave saves the same page again and again; that is not an act)."""
    state = getattr(request, "state", None)
    if state is not None:
        state.audit_skip = True


def unchanged(stored, new, rev_key="_rev"):
    """True when `new` equals `stored` apart from the revision stamp. A first save (nothing
    stored) is a change."""
    if not isinstance(stored, dict) or not stored or not isinstance(new, dict):
        return False
    return ({k: v for k, v in stored.items() if k != rev_key}
            == {k: v for k, v in new.items() if k != rev_key})


def _short(v):
    return v if v is None or isinstance(v, (bool, int, float)) else \
        (v if isinstance(v, str) else json.dumps(v, ensure_ascii=False, default=str))[:_MAX_VALUE]


def admin_act(action, *fields):
    """What to record for one route: the action and the body fields worth keeping.
    A field may carry the route's default as "name=value" (T2417 follow-up: the
    logo's `variant` is "light" when the query leaves it out, and the entry has
    to say which logo changed either way)."""
    def write(current, path_params, body):
        changes = {k: _short(v) for k, v in path_params.items()}
        for f in fields:
            k, has_default, default = f.partition("=")
            if k in body:
                changes[k] = _short(body[k])
            elif has_default:
                changes[k] = default
        log_change(action, None, None, changes, current=current)
    return write


async def _body_of(request):
    """The JSON object the route has already read (starlette keeps it), else {}."""
    if "json" not in (request.headers.get("content-type") or ""):
        return {}
    try:
        body = json.loads(await request.body() or b"{}")
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}


def audited_routes(**acts):
    class AuditedRoute(APIRoute):
        def __init__(self, path, endpoint, **kw):
            super().__init__(path, endpoint, **kw)
            if self.methods & _WRITES and endpoint.__name__ not in acts:
                raise RuntimeError("%s %s: declare %s in audited_routes() (or None and say why)"
                                   % (sorted(self.methods), path, endpoint.__name__))

        def get_route_handler(self):
            handle = super().get_route_handler()
            write = acts.get(self.endpoint.__name__)
            if write is None or not self.methods & _WRITES:
                return handle

            async def handle_and_record(request):
                response = await handle(request)
                if response.status_code < 400 and not getattr(request.state, "audit_skip", False):
                    current = getattr(request.state, "caller", None)
                    # T2417 follow-up (release review): a field can travel as a
                    # QUERY parameter (the logo's ?variant=dark) or in a multipart
                    # body, which _body_of does not read. The query fills in what
                    # the JSON body does not carry; the body wins on a clash.
                    fields = {**dict(request.query_params), **(await _body_of(request))}
                    await run_in_threadpool(write, current, request.path_params, fields)
                return response
            return handle_and_record
    return AuditedRoute


# router_provision stands at its file-size limit, so its acts are declared here.
PROVISION_ACTS = {
    "add_database": admin_act("database.add", "mode", "name", "app_id"),
    "clone_database": admin_act("database.clone", "source_app_id"),
    "detach_database": admin_act("database.detach", "app_id"),
    "provision_user": admin_act("user.create", "email", "role", "roles", "tenant_id", "designer", "developer"),
    "change_password": None,        # writes auth.password_change itself, with the revoked sessions
    "update_user_role": admin_act("user.role", "email", "role", "roles"),
    "update_user_capabilities": admin_act("user.capabilities", "email", "designer", "developer"),
    "update_user_email": admin_act("user.email", "email", "new_email"),
    "update_user_active": admin_act("user.active", "email", "active"),
    "update_user_name": admin_act("user.profile", "email", "name"),
    "set_user_avatar": admin_act("user.profile"),       # a form with a file: only who and when
    "clear_user_avatar": admin_act("user.profile", "email"),
    "new_invite": admin_act("user.invite", "email"),
    "reset_user_twofa": admin_act("user.2fa_reset", "email"),
    "delete_user": admin_act("user.delete", "email"),
}
