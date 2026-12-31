# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2605 -- sending one batch of new rows, and what may be said about it afterwards.

Three answers, never two: created, refused, unknown. Only a clear refusal
(baserow_client.write_refused) may be followed by a second send. When nobody can tell
whether the rows were stored, nothing is sent again and the caller ends the run.
"""
from .baserow_client import _br_as_user, write_refused
from .public_errors import bulk_error_text

ROW_UNKNOWN = "Outcome unknown: the server did not confirm this row. Check the table before you add it again."
ROW_NOT_SENT = "Not sent: the run stopped at an earlier row with an unknown outcome."


def send_new_rows(current, tid, prepared, timeout, on_created):
    """`prepared` = [(caller index, payload)]. on_created(index, row) runs per stored row.
    Returns (failures, unknown): refused rows, and the indexes whose outcome is unknown."""
    failures = []
    url = f"/api/database/rows/table/{tid}/%s?user_field_names=true"
    try:
        res = _br_as_user(current, url % "batch/", "POST", {"items": [p for _, p in prepared]}, timeout=timeout)
        for (idx, _p), row in zip(prepared, (res.get("items", []) if isinstance(res, dict) else [])):
            on_created(idx, row)
        return failures, []
    except Exception as e:
        if not write_refused(e):
            print(f"[T2605] bulk-create table={tid}: outcome of {len(prepared)} rows unknown, run stopped "
                  f"({bulk_error_text(e, 'bulk_outcome.batch')[:200]})")
            return failures, [i for i, _ in prepared]
    # Baserow's batch is all-or-nothing: a REFUSED one is retried row by row so a
    # single offender is reported as ITS failure, not as 200 failures.
    for idx, payload in prepared:
        try:
            row = _br_as_user(current, url % "", "POST", payload)
        except Exception as e:
            if not write_refused(e):
                print(f"[T2605] bulk-create table={tid}: outcome of 1 row unknown, run stopped "
                      f"({bulk_error_text(e, 'bulk_outcome.row')[:200]})")
                return failures, [idx]
            failures.append({"index": idx, "msg": e.detail if isinstance(e.detail, str) else str(e.detail)})
        else:
            on_created(idx, row)
    return failures, []


def stop_report(failures, unknown, prepared, rest):
    """Complete `failures` for a run that ends here: the unknown rows go first (the list
    may be cut further on), the rows never sent go last."""
    left = [i for i, _ in prepared if i > unknown[-1]] + list(rest)
    failures[:0] = [{"index": i, "msg": ROW_UNKNOWN, "unknown": True} for i in unknown]
    not_sent(failures, left)


def not_sent(failures, indexes):
    failures.extend({"index": i, "msg": ROW_NOT_SENT, "not_sent": True} for i in indexes)


def outcome_counts(failures):
    return {k: sum(1 for f in failures if f.get(k)) for k in ("unknown", "not_sent")}
