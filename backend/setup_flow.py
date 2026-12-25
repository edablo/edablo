# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2594: the bootstrap's part of setting an installation up in the browser.

backend/bootstrap.py calls this only when EDABLO_SETUP=browser: open_setup() before
anything else (the page answers while the database is prepared), setup_in_browser()
when the registry is empty. The page and its protection are backend/setup_room.py; the
installation's address and the proxy's configuration are backend/proxy_address.py.

Same import rule as the bootstrap's first phase: nothing here may reach tenant_manager.
"""
from __future__ import annotations

import os

from . import bootstrap as b


def wanted() -> bool:
    return b._env("EDABLO_SETUP").lower() == "browser"


def browser_problems(f: dict) -> dict:
    """What is wrong with a submission of the setup page: {field: sentence}. The same
    rules as tenant_settings(), in words for somebody who never saw .env."""
    bad = {}
    name = (f.get("company") or "").strip()
    email = (f.get("email") or "").strip().lower()
    password = f.get("password") or ""
    if not 2 <= len(name) <= 80:
        bad["company"] = "Enter the name of your company or team (2 to 80 characters)."
    if len(email) > 254 or not b._EMAIL_RE.match(email):
        bad["email"] = "Enter your e-mail address."
    elif email == b._env("BASEROW_ADMIN_EMAIL").lower():
        bad["email"] = "This address is used by the system itself. Use another one."
    if len(password) < 8:
        bad["password"] = "Use at least 8 characters."
    elif len(password) > 200:
        bad["password"] = "Use at most 200 characters."
    if (f.get("language") or "") not in ("en", "pl", "de", "es", "it"):
        bad["language"] = "Choose a language."
    return bad


def _browser_tenant(f: dict) -> dict:
    return {"email": f["email"].strip().lower(), "password": f["password"], "owner_name": "",
            "name": f["company"].strip(), "slug": b._env("EDABLO_TENANT_SLUG", "main").lower(),
            "language": f["language"], "ready": "READY: the owner's account was created on the setup page"}


def _state_dir() -> str:
    return b._env("EDABLO_STATE_DIR", "/data/state")


def _setup_marker() -> str:
    return os.path.join(_state_dir(), "setup-done")


def tenant(cur, room):
    """-> (tenant_id, created), for ensure_installation. With a room and an empty
    registry: from the page. With an owner: as always. Without a room (the command
    line) and without an owner: say where to go."""
    if not b._registry_rows(cur):
        if room is None:
            raise b.BootstrapError("this installation has no account yet. Open the address of this server "
                                   "in a browser and fill in the setup page first.")
        out = setup_in_browser(cur, room)
    else:
        out = b.ensure_tenant(cur)
    if room is not None:
        mark_setup_done()
    return out


def open_setup():
    """The setup room and the keeper of the installation's address. The room starts to
    answer at once, unless an earlier start already saw an owner (then the page would
    only stand in the way of people who are waiting for a restart to finish)."""
    if not (wanted() and b.cp._self_hosted()) or b._env("EDABLO_BOOTSTRAP").lower() in ("off", "0", "skip"):
        return None
    from . import proxy_address, setup_room
    proxy_dir = b._env("EDABLO_PROXY_DIR")
    address = proxy_address.Address(_state_dir(), proxy_dir, log=b.log)
    try:
        address.write()
    except (OSError, RuntimeError) as e:
        raise b.BootstrapError(f"the proxy's configuration could not be written to {proxy_dir}: {e}") from e
    if not b._env("EDABLO_PUBLIC_URL") and address.public_url():
        os.environ["EDABLO_PUBLIC_URL"] = address.public_url()
    room = setup_room.Room(_state_dir(), validate=browser_problems,
                           address=address if (proxy_dir or address.fixed) else None,
                           env_code=os.environ.get("EDABLO_SETUP_CODE") or "", log=b.log)
    if not os.path.exists(_setup_marker()):
        _serve(room)
    return room


def _serve(room) -> None:
    try:
        room.serve(port=int(b._env("EDABLO_SETUP_PORT", "8080")))
    except (OSError, ValueError) as e:
        raise b.BootstrapError(f"the setup page could not be opened: {e}") from e


def mark_setup_done() -> None:
    if os.path.exists(_setup_marker()):
        return
    try:
        os.makedirs(_state_dir(), exist_ok=True)
        with open(_setup_marker(), "w", encoding="ascii") as f:
            f.write("an owner exists; the database is what decides, this file only saves a start\n")
    except OSError as e:
        b.log(f"note: {_setup_marker()} could not be written ({e}); the next start opens the setup page "
            "for a moment before it sees the owner")


def setup_in_browser(cur, room):
    """The registry is empty: wait for the one valid submission of the setup page and
    create the tenant from it. -> (tenant_id, created). The advisory lock is given back
    while a person is typing, and taken again for the creation."""
    if not room.serving:
        _serve(room)
    cur.execute("SELECT pg_advisory_unlock(%s)", (b.LOCK_KEY,))
    room.open()
    while True:
        fields = room.wait(60)
        if fields is None:
            cur.execute("SELECT 1")          # keeps the connection, and notices a lost one
            continue
        cur.execute("SELECT pg_advisory_lock(%s)", (b.LOCK_KEY,))
        try:
            out = b.ensure_tenant(cur, settings=_browser_tenant(fields))
        except b.BootstrapError as e:
            if b._registry_rows(cur):
                # Half made. The next start finishes or reports it, like any start that
                # died half-way; another submission must not build on top of it.
                raise
            cur.execute("SELECT pg_advisory_unlock(%s)", (b.LOCK_KEY,))
            b.log(f"the setup page's submission could not be used: {e}")
            room.failed("the server could not create it. The reason is in the log of the panel.")
            continue
        finally:
            fields = None
        room.done()
        if room.address is not None:
            url = room.address.settle()
            if url and not b._env("EDABLO_PUBLIC_URL"):
                os.environ["EDABLO_PUBLIC_URL"] = url
        return out
