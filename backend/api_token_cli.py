# SPDX-License-Identifier: AGPL-3.0-or-later
"""`edablo api-token <name> [e-mail]` (T2357). Called from backend.bootstrap (--api-token),
which has prepared the installation first. Out of bootstrap.py for its size (T2658)."""


def new_api_token(name: str, login: str = "", company: str = "") -> int:
    """--api-token: a personal access token (T2357), so an outside program (n8n) works
    with records over the panel's own address, within that person's role. Baserow's own
    tokens need Baserow's port, which the package does not publish. Printed once, like
    the admin link: the terminal is the operator's."""
    from . import personal_tokens, tenant_manager as tm
    from .bootstrap import _env, _home_tenant_id, log
    # T2401: --company, like --reset-2fa: with many companies the token is for THAT company.
    tid = tm.tenant_for_subdomain(company, include_inactive=True) if company else _home_tenant_id()
    if not tid:
        log(f"there is no company with the address {company!r}" if company
            else "no tenant yet -- start the installation first")
        return 1
    login = (login or _env("EDABLO_ADMIN_EMAIL")).strip().lower()
    try:
        token_id, plaintext = personal_tokens.mint(tid, login, name, "cli:edablo api-token")
    except ValueError as e:
        log(f"no token was made: {e}")
        return 1
    log(f"token {token_id} {name!r} acts as {login}. It is shown only now:")
    print(plaintext, flush=True)
    log("send it as the header  Authorization: Bearer <token>")
    log("revoke it in Workspace > API access")
    return 0
