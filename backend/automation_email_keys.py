# SPDX-License-Identifier: AGPL-3.0-or-later
"""The X-Automation-Key a "Send email (edablo)" step carries, and revoking it
when the step or its whole automation is deleted (T1746; T2407: delete of a
whole automation used to leave every key of its mail steps live).

Moved out of router_automations.py (size cap) unchanged in behaviour."""
from typing import Optional

from .baserow_admin import _br_j


def email_key_in(node) -> Optional[str]:
    """The X-Automation-Key a "Send email (edablo)" node carries, else None."""
    svc = (node or {}).get("service") or {}
    url = svc.get("url")
    url = url.get("formula") if isinstance(url, dict) else url
    if "/api/automations/email" not in str(url or ""):
        return None
    for h in (svc.get("headers") or []):
        if h.get("key") != "X-Automation-Key":
            continue
        v = h.get("value")
        v = v.get("formula") if isinstance(v, dict) else v
        return str(v or "").strip().strip("'") or None
    return None


def collect_email_keys(wf_id: int, node_id=None) -> list:
    """The mail keys of the workflow (or of `node_id` only), read BEFORE the delete:
    afterwards the node config -- the only copy of the key -- is gone. None when the
    nodes could not be read (T2450: the caller SAYS so -- [] would read as "no keys",
    while the keys of the deleted steps stay live)."""
    keys = []
    try:
        for n in (_br_j(f"/api/automation/workflow/{wf_id}/nodes/") or []):
            if node_id is not None and n.get("id") != node_id:
                continue
            key = email_key_in(n)
            if key:
                keys.append(key)
    except Exception as exc:
        print(f"[T1746] key read before delete failed wf={wf_id} node={node_id}: {exc}")
        return None
    return keys


def revoke_collected(keys: list, tenant_id: str) -> tuple:
    """Revoke keys read earlier; (revoked, failed). T2448: runs AFTER the Baserow DELETE
    succeeded, so a failed delete leaves live mail steps with live keys."""
    revoked = failed = 0
    for key in keys or []:
        try:
            from .router_automation_keys import revoke_key_by_value
            if revoke_key_by_value(key, tenant_id):
                revoked += 1
            else:
                failed += 1
        except Exception as exc:
            failed += 1
            print(f"[T1746] key revoke after delete failed: {exc}")
    return revoked, failed


def revoke_email_keys(wf_id: int, tenant_id: str, node_id=None) -> int:
    """Read and revoke in one go (kept for callers that delete nothing themselves)."""
    return revoke_collected(collect_email_keys(wf_id, node_id), tenant_id)[0]
