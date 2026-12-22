# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/builder_read.py -- the stored config the AI Builder reads, grafts onto and
# splices into, through the designer's own GET handlers (T2093; its own module T2471).
import json

from fastapi.concurrency import run_in_threadpool


# T2093: what the AI reads is what it may send back. The whole-config kinds and
# the designer read each one goes through, so the projection starts from exactly
# the config a designer would see (normalised, grid at res 2) -- and the graft
# puts back what was cut from THAT, not from a raw file in an older shape.
READ_KINDS = {"page": "page.save", "sidebar_config": "sidebar.save",
              "record_layout": "record_layout.save", "record_form": "record_form.save"}


class BadTarget(ValueError):
    """The op / read names no valid table id. Its own class (T2471): catching a bare
    TypeError here renamed a bug of ours (an `await` on a handler that had become
    plain def) into "id must be a table id" and, in _graft_reads, skipped the graft."""


def _table_target(target):
    try:
        return str(int(target.get("tableId")))
    except (TypeError, ValueError):
        raise BadTarget("tableId must be a table id")


async def served(kind, target, current):
    """The DRAFT config an op of `kind` replaces, as the designer reads it, or
    None when there is none yet. Calls the designer's own GET handlers so there
    is one reader, not a second copy of their normalisation chain. The handlers
    are plain def (T2426) and read files, so they run in the threadpool."""
    if kind == "page.save":
        from .router_pageconfig import get_page_config
        pid = str(target.get("pageId") or target.get("page_id") or "")
        resp = await run_in_threadpool(get_page_config, page_id=pid, request=None, draft=1, user=current)
        cfg = json.loads(resp.body)
        return None if cfg.get("_missing") else cfg
    if kind == "sidebar.save":
        from .router_sidebar import get_sidebar_config
        return (await run_in_threadpool(get_sidebar_config, draft=1, current=current)).get("full")
    if kind == "record_layout.save":
        from .router_recordlayout import get_record_layouts
        resp = await run_in_threadpool(get_record_layouts, table_id=_table_target(target), draft=1, user=current)
        return json.loads(resp.body)
    if kind == "record_form.save":
        from .router_recordform import get_record_forms
        resp = await run_in_threadpool(get_record_forms, table_id=_table_target(target), draft=1, user=current)
        return json.loads(resp.body)
    return None
