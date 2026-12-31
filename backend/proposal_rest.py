# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/proposal_rest.py -- T2728: a proposal of which only the beginning was saved.
#
# Neighbouring record changes travel in one request, and the server can run out of time
# before it has sent them all. The steps that are in the data stay, the others are KNOWN not
# to have been sent: unlike a step without an answer they may simply be run. The row then
# reads `failed` with the inverses of the saved steps and `kept` = how many steps they are,
# always the first ones. A person may undo them, or apply the rest: failed -> applying with
# `rest` = that number, so a tab that shows an older state is refused.
from fastapi import HTTPException

from . import ai_record_ops, proposal_inverse, proposal_package


def asked(body, to, token):
    """The `rest` of a status request, or None."""
    n = (body or {}).get("rest")
    if to != "applying" or n is None:
        return None
    if token:
        raise HTTPException(403, "The rest of a proposal is applied by a person in the panel.")
    if type(n) is not int or n < 1:
        raise HTTPException(400, "rest must be the number of steps already saved")
    return n


def kept_steps(proposal, inverse_ops, kept):
    """`kept` as it may be stored: every one of the first `kept` steps has its inverse in
    `inverse_ops` (already checked) and there is a step after them. None otherwise: then the
    rest cannot be run alone, and the row is a plain `failed`."""
    ops = (proposal or {}).get("ops") or []
    if type(kept) is not int or not 0 < kept < len(ops) or proposal_package.is_package(proposal):
        return None
    want = [proposal_inverse.INVERSE_OF.get(op.get("kind")) for op in ops[:kept]]
    return kept if want == [inv.get("kind") for inv in inverse_ops or []] else None


def refresh(current, proposal, rest):
    """ai_record_ops.refresh of the steps still to run; the saved ones stay as they are."""
    if not rest:
        return ai_record_ops.refresh(current, proposal)
    ops = (proposal or {}).get("ops") or []
    fresh = ai_record_ops.refresh(current, dict(proposal, ops=ops[rest:]))
    return dict(proposal, ops=ops[:rest] + fresh["ops"]) if fresh else None


def floor(proposal, rest, old, probe):
    """The id floor of the second lock. What the saved steps replaced was read at the first
    lock and stays (their Undo is checked again with the final report); for the others the
    values of now count."""
    ops = proposal["ops"]
    old = old if isinstance(old, dict) else {}
    new = proposal_inverse.capture_floor(dict(proposal, ops=ops[rest:]), probe)
    out = {**new, **{k: v for k, v in old.items() if k not in ("values", "before", "rows")}}
    if old.get("rows") or new.get("rows"):
        out["rows"] = {**(new.get("rows") or {}), **(old.get("rows") or {})}
    saved, was = {}, old.get("values") or {}
    docs = set()
    for op in ops[:rest]:
        key = proposal_inverse._value_key(op)
        have = was.get(key) if key else None
        if isinstance(have, dict) and isinstance(op.get("payload"), dict):
            saved.setdefault(key, {}).update({k: have[k] for k in op["payload"] if k in have})
        docs.add(proposal_inverse._before_key(op))
    values = dict(new.get("values") or {})
    for key, have in saved.items():
        values[key] = {**(values.get(key) or {}), **have}
    if values:
        out["values"] = values
    befores = {**(new.get("before") or {}), **{k: v for k, v in (old.get("before") or {}).items() if k in docs}}
    if befores or "before" in new:
        out["before"] = befores
    return out
