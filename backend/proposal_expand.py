# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/proposal_expand.py -- T2224 / T2570: from the ops an issuer sends to the writes
# a proposal stores. A partial op (one section, one widget, one view) becomes the
# whole-config op it abbreviates, and all the ops of one page / card become one write.
# Called once, by router_ai_builder.propose_core, BEFORE validation; writes nothing.
from fastapi import HTTPException
from fastapi.concurrency import run_in_threadpool

from . import builder_partial
from .builder_read import BadTarget, served


def _config_key(kind, target):
    """(whole-config kind, id) of the page / card / form / menu an op writes, or None."""
    if kind == "sidebar.save":
        return (kind, "")
    if kind == "page.save":
        oid = target.get("pageId") or target.get("page_id")
    elif kind in ("record_layout.save", "record_form.save"):
        oid = target.get("tableId", target.get("table_id"))
    else:
        return None
    return (kind, str(oid).strip()) if oid not in (None, "") else None


MAX_STEPS = 200


_NOTED = {"partial", "partials"}


async def expand_partial(body, current):
    """T2224: turn every partial op (builder_partial.PARTIAL_KINDS -- one section or one
    page widget) into the whole-config op it abbreviates: the element spliced into the
    stored draft as the read path serves it (markers included, restored with the rest
    by router_ai_builder._graft_reads), the stored revision pinned as target.baseRev, and
    target.partial = {kind, id, path} so validation judges only that element. Raises
    422 with every reason, the way validation does.

    T2570: all the ops of ONE page / card become ONE write. Each write raises the stored
    revision, so a second one pinned to the same revision was always refused (409) and
    the whole proposal rolled back; raising the revision between steps instead would
    let the second write, made without the first, erase it. The merged op stands where the LAST of
    them stood (a step names only earlier steps, so what they need exists by then) and
    lists its elements in target.partials. A whole save followed by partial ops takes
    them into its own payload; a whole save AFTER another change of the same config
    would erase it and is refused."""
    ops = body.get("ops") if isinstance(body, dict) else None
    if not isinstance(ops, list):
        return body
    if len(ops) > MAX_STEPS:   # before any step copies a page; the merged count has its own ceiling
        raise HTTPException(422, {"error": "proposal_rejected", "applied": 0, "reasons": [
            "proposal: %d ops exceeds the %d-step ceiling" % (len(ops), MAX_STEPS)]})
    # which elements a write changes is noted here, never by the issuer
    if any(isinstance(op, dict) and isinstance(op.get("target"), dict) and _NOTED & set(op["target"]) for op in ops):
        ops = [dict(op, target={k: v for k, v in op["target"].items() if k not in _NOTED})
               if isinstance(op, dict) and isinstance(op.get("target"), dict) else op for op in ops]
        body = dict(body, ops=ops)
    groups = {}                         # config key -> [op index]
    for i, op in enumerate(ops):
        if isinstance(op, dict):
            spec = builder_partial.PARTIAL_KINDS.get(op.get("kind"))
            t = op.get("target") if isinstance(op.get("target"), dict) else {}
            key = _config_key(spec[0] if spec else op.get("kind"), t)
            if key is None and spec:
                key = (spec[0], "", i)     # no id: refused below, with its own reason
            if key:
                groups.setdefault(key, []).append(i)
    replaced, gone, reasons = {}, set(), []
    for idx in groups.values():
        if len(idx) == 1 and ops[idx[0]].get("kind") not in builder_partial.PARTIAL_KINDS:
            continue
        merged, why = await _one_write(ops, idx, current)
        reasons += why
        if merged:
            replaced[idx[-1]] = merged
            gone.update(idx[:-1])
    if reasons:
        raise HTTPException(422, {"error": "proposal_rejected", "reasons": reasons, "applied": 0})
    if not replaced:
        return body
    return dict(body, ops=[replaced.get(i, op) for i, op in enumerate(ops) if i not in gone])


async def _one_write(ops, idx, current):
    """(the one whole-config op that does what ops[idx] ask, reasons) -- see expand_partial.
    (None, []) = leave them as they are (whole saves of a config not stored yet)."""
    steps = [ops[i] for i in idx]
    where = ["ops[%d] %s" % (i, ops[i]["kind"]) for i in idx]
    specs = [builder_partial.PARTIAL_KINDS.get(op["kind"]) for op in steps]
    spec = next((s for s in specs if s), None)
    whole = spec[0] if spec else steps[0]["kind"]
    target = dict(steps[0].get("target") or {}) if isinstance(steps[0].get("target"), dict) else {}
    skind = spec[1] if spec else None
    try:
        stored = await served(whole, target, current)
    except BadTarget:
        if not spec:
            return None, []                # validation names it
        return None, ["%s: target.%s is missing or not valid"
                      % (w, "pageId" if skind == "page" else "tableId") for w in where]
    except HTTPException as e:
        return None, ["%s: %s" % (w, e.detail) for w in where]
    if not isinstance(stored, dict):
        if not spec:
            return None, []
        return None, ["%s: there is no stored %s to change -- create it whole first"
                      % (w, "page" if skind == "page" else "record card") for w, s in zip(where, specs) if s]
    late = [w for w, s in list(zip(where, specs))[1:] if not s]
    if late:
        return None, ["%s: it replaces the whole %s that %s also changes, so that change would be lost -- "
                      "send it once, with all the changes in it"
                      % (w, {"page.save": "page", "sidebar.save": "menu", "record_layout.save": "record card",
                             "record_form.save": "record form"}[whole], where[0]) for w in late]
    first_whole = specs[0] is None
    if first_whole:
        cfg = steps[0].get("payload")
        if not isinstance(cfg, dict):
            return None, ["%s: payload must be an object" % where[0]]
        steps, where = steps[1:], where[1:]
    else:
        cfg = (await run_in_threadpool(builder_partial.project, skind, stored))["config"]
    cfg, parts, reasons = await run_in_threadpool(builder_partial.splice_all, cfg, [
        (op["kind"], op.get("target") if isinstance(op.get("target"), dict) else {}, op.get("payload"), w)
        for op, w in zip(steps, where)])
    if reasons:
        return None, reasons
    base = steps[-1] if not first_whole else ops[idx[0]]
    keep = dict(target) if first_whole else \
        {k: target[k] for k in ("pageId", "page_id", "tableId", "table_id") if k in target}
    rev = stored.get("_rev")
    # An issuer's own revision wins -- and when they differ, the one that is NOT current:
    # it says part of this was made from an older config, and the apply must refuse it.
    given = [ops[i]["target"]["baseRev"] for i in idx
             if isinstance(ops[i].get("target"), dict) and "baseRev" in ops[i]["target"]]
    pin = next((g for g in given if g != rev), rev)
    if pin is not None:
        keep["baseRev"] = pin
    if not first_whole:
        if len(parts) == 1:
            keep["partial"] = parts[0]
        else:
            keep["partials"] = parts
    out = dict(base, kind=whole, target=keep, payload=cfg)
    if not first_whole:
        out.update(method=spec[2], endpoint=spec[3])
    return out, []
