# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/automation_publish_race.py -- T2659 (GlitchTip 467, 471, 433).

Three answers of Baserow that are no failure of the panel:

  * publish: Baserow runs at most two publish jobs of one account at a time -- and the
    account is the panel's, so somebody else's publish counts. The third got 400
    ERROR_MAX_JOB_COUNT_EXCEEDED, which came out as 502. Now a 409 with a sentence.
  * delete: a publish makes a copy of the workflow, and the delete removes that copy too.
    While a publish is running the delete answers 500; the same delete a moment later
    works (measured on sandbox 2026-12-28).
  * a branch step whose edge has no uid is a bare 500. The editor always sends one, other
    callers need not know: a new edge gets one here. A WRONG uid stays Baserow's to refuse.
"""
import time
import uuid

from fastapi import HTTPException

_DELETE_WAITS = (0.5, 1.5, 3.0)      # seconds before each further try


def publish(br_j, wf_id):
    try:
        return br_j(f"/api/automation/workflows/{wf_id}/publish/async/", "POST")
    except HTTPException as e:
        if "ERROR_MAX_JOB_COUNT_EXCEEDED" in str(e.detail):
            raise HTTPException(409, "Another publish is still running. Try again in a moment.") from e
        raise


def delete_workflow(br_j, wf_id, sleep=time.sleep):
    """Deletes the workflow. Only a Baserow 500 is tried again; "does not exist" on a
    further try means the try before it did the work."""
    for i in range(len(_DELETE_WAITS) + 1):
        try:
            return br_j(f"/api/automation/workflows/{wf_id}/", "DELETE")
        except HTTPException as e:
            said = str(e.detail)
            if i and "DOES_NOT_EXIST" in said:
                return {}
            if i == len(_DELETE_WAITS) or not said.startswith("Baserow 500"):
                raise
        sleep(_DELETE_WAITS[i])


def with_edge_uids(service) -> dict:
    """A copy of the step's settings in which every edge has a uid."""
    out = dict(service)
    if isinstance(out.get("edges"), list):
        out["edges"] = [{"uid": str(uuid.uuid4()), **e} if isinstance(e, dict) else e for e in out["edges"]]
    return out
