# SPDX-License-Identifier: AGPL-3.0-or-later
"""`edablo designer-token create|list|revoke` (T2379): the token an AI assistant builds
with, through the MCP server (mcp/server.py). Called from backend.bootstrap
(--designer-token), which has prepared the installation first."""
import argparse
import datetime

DESIGNER_TOKEN_DAYS = 90


def designer_token(argv) -> int:
    """--designer-token create <name> [e-mail] [--days N] | list | revoke <id>  (T2379).
    A designer token lets an AI assistant build in this edablo (tables, fields, pages)
    through the MCP server, as one OWNER. It always has an end date; the panel checks
    the owner role again on every request, so taking the role away stops the token too.
    `--company <name in its address>` picks a company on an installation with many."""
    from . import personal_tokens, tenant_manager as tm
    from .bootstrap import _env, _home_tenant_id, log
    ap = argparse.ArgumentParser(prog="edablo designer-token")
    ap.add_argument("action", choices=("create", "list", "revoke"))
    ap.add_argument("args", nargs="*")
    ap.add_argument("--days", type=int, default=DESIGNER_TOKEN_DAYS)
    ap.add_argument("--company", default="")
    try:
        a = ap.parse_args(argv)
    except SystemExit:
        return 2
    tid = tm.tenant_for_subdomain(a.company, include_inactive=True) if a.company else _home_tenant_id()
    if not tid:
        log(f"there is no company with the address {a.company!r}" if a.company
            else "no tenant yet -- start the installation first")
        return 1
    if a.action == "list":
        rows = [r for r in personal_tokens.list_tokens(tid) if r.get("scope") == "designer"]
        if not rows:
            log("no designer token")
        for r in rows:
            state = "revoked" if r.get("revoked_at") else "active"
            exp = r.get("expires_at")
            if state == "active" and exp and exp < datetime.datetime.now(exp.tzinfo):
                state = "expired"
            print(f"{r['id']}  {state:8}  {r['login']}  ends {str(exp)[:10]}  "
                  f"last used {str(r.get('last_used_at') or 'never')[:16]}  {r['name']!r}", flush=True)
        return 0
    if a.action == "revoke":
        if len(a.args) != 1:
            log("usage: edablo designer-token revoke <id>   (the id from: edablo designer-token list)")
            return 2
        hit = [r for r in personal_tokens.list_tokens(tid)
               if r["id"] == a.args[0] and r.get("scope") == "designer"]
        if not hit or not personal_tokens.revoke(tid, a.args[0], "cli:edablo designer-token"):
            log(f"there is no active designer token {a.args[0]!r}; nothing changed")
            return 1
        log(f"token {a.args[0]} is revoked; the next request with it gets 401")
        return 0
    if not a.args or len(a.args) > 2:
        log("usage: edablo designer-token create <name> [e-mail] [--days N]")
        return 2
    if not 1 <= a.days <= 366:
        log("--days must be between 1 and 366; a designer token always has an end date")
        return 2
    name = a.args[0]
    login = (a.args[1] if len(a.args) > 1 else _env("EDABLO_ADMIN_EMAIL")).strip().lower()
    rec = tm.get_user_record(login, tid)
    if not rec or "owner" not in tm._parse_roles(rec.get("role")):
        log(f"no token was made: {login or '(no e-mail)'} is not an owner of {tid!r}. "
            "A designer token is made for an owner only.")
        return 1
    try:
        token_id, plaintext = personal_tokens.mint(tid, login, name, "cli:edablo designer-token",
                                                   expires_days=a.days, scope="designer")
    except ValueError as e:
        log(f"no token was made: {e}")
        return 1
    log(f"designer token {token_id} {name!r} acts as {login} for {a.days} days. It is shown only now:")
    print(plaintext, flush=True)
    log("give it to the MCP server as EDABLO_TOKEN with EDABLO_MCP_SCOPE=designer")
    log(f"revoke it: edablo designer-token revoke {token_id}   or in Workspace > API access")
    return 0
