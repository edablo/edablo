# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/error_answers.py -- answers the whole panel gives to an error no route caught.
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from .observability.swallow import swallow
from .permissions_common import FieldMetaUnreadable, UNREADABLE_DETAIL
from .row_scope_store import RowScopeUnreadable


async def rules_unreadable(request, exc):
    """T2444: rules that cannot be read REFUSE -- and say so. A gate that lets one of these
    out of a route without refuse_unreadable() answered a bare 500."""
    swallow("main.rules_unreadable", path=request.url.path, error=type(exc).__name__)
    return JSONResponse({"detail": UNREADABLE_DETAIL}, status_code=503)


def _plain(v):
    return str(v).encode("utf-8", "replace").decode()


async def malformed(request, exc):
    """T2585: malformed input is a 422 on every route. FastAPI's own answer repeats the input it
    refused; NaN and half of a surrogate pair cannot be written as JSON, so that answer was
    itself a 500. Then the input is left out of it."""
    try:
        return await request_validation_exception_handler(request, exc)
    except ValueError:   # also UnicodeEncodeError
        return JSONResponse(status_code=422, content={"detail": [
            {"type": _plain(e.get("type")), "msg": _plain(e.get("msg")),
             "loc": [x if isinstance(x, int) else _plain(x) for x in e.get("loc") or ()]} for e in exc.errors()]})


def install(app):
    app.add_exception_handler(FieldMetaUnreadable, rules_unreadable)
    app.add_exception_handler(RowScopeUnreadable, rules_unreadable)
    app.add_exception_handler(RequestValidationError, malformed)
