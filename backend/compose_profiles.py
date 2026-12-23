# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/compose_profiles.py -- T2531: which optional services a self-hosted installation
# switched on (COMPOSE_PROFILES in .env; compose hands the whole .env to the panel).
#
# Standard library only: cad_derivative.py is also imported outside the package.
import os


def enabled(name, env=None):
    env = os.environ if env is None else env
    return name in [p.strip() for p in (env.get("COMPOSE_PROFILES") or "").split(",")]


def previews_off(env=None):
    """The previews this self-hosted installation has switched off: "office", "cad".
    EDABLO_SELF_HOSTED comes from the image; everywhere else (our servers, a run from
    source) the converters are installed on the machine and nothing is off."""
    env = os.environ if env is None else env
    if env.get("EDABLO_SELF_HOSTED") != "1":
        return []
    return [p for p in ("office", "cad") if not enabled(p, env)]
