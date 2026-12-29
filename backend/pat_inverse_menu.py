# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/pat_inverse_menu.py -- T2681: what pat_inverse_guard compares a connector token's
# menu save and page delete with (split off for the file size cap).
import json
import os

from fastapi import HTTPException

from .pageconfig_schema import envelope_rev, normalize_page_rev


def menu_of(doc, without=()):
    """The menu part of a sidebar document, as a save keeps it; `without` = page ids taken out."""
    from .router_sidebar import _FULL_KEYS
    out = {k: doc[k] for k in _FULL_KEYS if k in doc}
    if isinstance(out.get("sections"), list):
        out["sections"] = [
            dict(s, subs=[x for x in s["subs"] if str((x or {}).get("id")) not in without])
            if isinstance(s, dict) and isinstance(s.get("subs"), list) else s
            for s in out["sections"] if not (isinstance(s, dict) and s.get("system"))]
    return out


def page_unchanged(current, pid, inverses):
    """T2681: the undo of a created page takes it only at the revision the apply left
    (the rule of mcp/builder.py, read here from the draft itself)."""
    from .tenant_paths import NS_DRAFT, page_configs_dir
    path = os.path.join(page_configs_dir((current or {}).get("tenant_id"), NS_DRAFT), "%s.json" % pid)
    try:
        with open(path, encoding="utf-8") as fh:
            rev = envelope_rev(normalize_page_rev(json.load(fh)))
    except FileNotFoundError:
        return
    if not any(str(d.get("rev")) == str(rev) for d in inverses):
        raise HTTPException(403, "This page was edited after the proposal was applied: it stays. "
                                 "A person can delete it in the panel.")
