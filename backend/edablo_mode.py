# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/edablo_mode.py -- T2338 (epic T719, self-hosted EDABLO): installation mode.
#
#   EDABLO_MODE=multi   (or UNSET)  -> today's platform: many tenants, the EDABLO
#                                      management tenant with Customers, plans and
#                                      limits, the developer code-lab (live
#                                      server telemetry).
#   EDABLO_MODE=single              -> one self-hosted installation, one tenant,
#                                      whose owner is the installation's admin.
#                                      Every surface that assumes OUR platform
#                                      (customer roster, plans / limits / billing,
#                                      tenant provisioning, operator tools that
#                                      assume our server and our git) is hidden in
#                                      the UI AND refused by the API.
#
# UNSET IS MULTI, and that is the whole safety argument: our servers (beta
# and LIVE) never set the variable, so their behaviour cannot change. The maintainer's
# decision 2026-12-11 (top of T719).
#
# The variable is read at REQUEST time, not cached at import: it costs one dict
# lookup, it lets tests flip it without reloading modules, and a reader never
# has to ask "which value did this process start with".
#
# A value that is neither `single` nor `multi` is a misconfiguration. The app
# refuses to START on it (validate_at_startup, called from main.py) rather than
# guessing: guessing `multi` would show a self-hosted owner a platform surface,
# guessing `single` would hide our own Customers page on a typo. Per-request
# reads of a bad value (only reachable when startup validation was bypassed,
# e.g. a test) fall back to `multi` -- today's behaviour -- and never raise
# inside a request.
#
# T2358: SELF-HOSTED FOR MANY COMPANIES. `single` used to mean two things at once:
# "this is somebody's own installation" and "it has one tenant". They are now two
# questions:
#
#   is_self_hosted()  the installation is not OUR platform: its own Anthropic key,
#                     its own mail webhook, ids from its own database, migrations
#                     at start, no code-lab, no Recovery. True for EDABLO_MODE=single
#                     and for EDABLO_SELF_HOSTED=1 (set by the image).
#   is_single()       it has ONE tenant: no Customers, every host is that tenant.
#
#   EDABLO_SELF_HOSTED  EDABLO_MODE     is_self_hosted  is_single   who
#   unset               unset / multi   False           False       our servers
#   (any)               single          True            True        one company
#   1                   multi           True            False       many companies
#
# An installation switched from one company to many (Settings, About) keeps
# EDABLO_MODE=single in .env; the mode stored in its database wins
# (control_plane.stored_mode). There is no way back from many to one.
import os

from fastapi import HTTPException

from . import control_plane as _cp

ENV_VAR = "EDABLO_MODE"
SINGLE = "single"
MULTI = "multi"
_VALID = (SINGLE, MULTI)


def _raw() -> str:
    return (os.environ.get(ENV_VAR) or "").strip().lower()


def mode() -> str:
    """`single` or `multi`. Unset / empty -> `multi` (today's behaviour). An
    installation that was switched to many companies answers `multi` although its
    .env still says `single` (T2358)."""
    v = _raw()
    if v == SINGLE and _cp.stored_mode() == MULTI:
        return MULTI
    return v if v in _VALID else MULTI


def is_self_hosted() -> bool:
    """Somebody's own installation (one company or many), not our platform."""
    return _cp._self_hosted()


def is_single() -> bool:
    """True only when the installation is explicitly `EDABLO_MODE=single`."""
    return mode() == SINGLE


LICENCE_VAR = "EDABLO_COMMERCIAL_LICENCE"


def form_attribution() -> bool:
    """T2389: does a public form carry the line "Built on edablo by EDAB Automation"?
    On a self-hosted installation yes (NOTICE, additional term 1), unless its operator
    entered the number of a commercial licence. The variable is a statement, not a lock:
    nothing is checked or sent anywhere, the licence agreement is what counts. On our own
    servers, where the copyright holder is the host: no."""
    if not is_self_hosted():
        return False
    v = (os.environ.get(LICENCE_VAR) or "").strip().lower()
    return v in ("", "0", "false", "no", "off", "none")


def validate_at_startup() -> str:
    """Refuse to boot on an unknown value. Returns the effective mode."""
    v = _raw()
    if v and v not in _VALID:
        raise RuntimeError(
            f"{ENV_VAR}={os.environ.get(ENV_VAR)!r} is not valid: use 'single' "
            f"(self-hosted, one tenant) or 'multi' (default when unset).")
    return mode()


def require_multi() -> None:
    """FastAPI dependency for platform-only surfaces (Customers, plans/limits,
    tenant provisioning, operator tools). In `single` mode it answers 404 --
    the surface does not exist in this installation, which is the truth, and a
    403 would suggest some other account could reach it."""
    if is_single():
        raise HTTPException(status_code=404, detail="Not available in this installation")


def require_platform() -> None:
    """A surface that assumes OUR servers (deploy, release, git log, backlog,
    Recovery from our backups). 404 in every self-hosted installation, one company
    or many (T2358)."""
    if is_self_hosted():
        raise HTTPException(status_code=404, detail="Not available in this installation")


def require_self_hosted() -> None:
    """The mirror of require_platform (T2357): a surface only a self-hosted
    installation has. On our servers it answers 404, whoever asks."""
    if not is_self_hosted():
        raise HTTPException(status_code=404, detail="Not available in this installation")


require_single = require_self_hosted   # the name T2357 gave it
