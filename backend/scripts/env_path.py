# SPDX-License-Identifier: AGPL-3.0-or-later
"""Where `.env` lives, for Python callers. T1628 Faza 0.

The Python twin of `env_file.sh`, kept deliberately tiny and dependency-free so a
standalone script can import it without pulling in the app.

    from env_path import env_file, env_value
    pw = env_value('BASEROW_ADMIN_PASS')

WHY THIS EXISTS. `edablo-ticket` reads BASEROW_ADMIN_PASS from a hard-coded
the .env of the DEV SERVING tree. That tree goes to
PRODUCTION when the machine splits, while the sessions that run `edablo-ticket`
live on the DEVELOPMENT MACHINE. Every session would lose the backlog at the moment of the
split, and the failure would look like a Baserow problem rather than a path one.

RESOLUTION ORDER matches env_file.sh, and the order is safe here for a measured
reason rather than a hopeful one: BASEROW_ADMIN_PASS is present in all three .env
files and carries the SAME value in each (compared by hash 2026-09-12, never by
printing). So no caller changes which secret it gets, only which file it reads it
from -- and after the split each machine reads a file it actually has.

A missing .env is a LOUD failure, never an empty string: "no .env" must not be
indistinguishable from "an .env whose value happens to be blank", which is exactly
how a wrong password turns into a confusing 401 three layers away.
"""
import os

CANDIDATES = (
    '/srv/edablo-src/.env',          # edit tree -- the development machine, and today's single machine
    '/srv/edablo/.env',              # LIVE serving tree -- production after the split
    '/srv/edablo-dev/.env',    # DEV serving tree -- narrowest, so last
)


def env_file():
    """Path of the first readable .env, or None. $EDABLO_ENV always wins."""
    override = os.environ.get('EDABLO_ENV')
    for c in ((override,) if override else ()) + CANDIDATES:
        if c and os.access(c, os.R_OK):
            return c
    return None


def env_value(key, default=None):
    """One key, read from the environment first, then from the resolved .env.

    The environment wins so a caller can override without touching files -- the
    same escape hatch every script here already offered for its own key.
    Raises SystemExit with a message naming the key when nothing has it and no
    default was given: a backlog tool that silently authenticates as nobody is
    worse than one that refuses to start.
    """
    live = os.environ.get(key)
    if live:
        return live
    path = env_file()
    if path:
        with open(path, encoding='utf-8') as fh:
            for line in fh:
                if line.startswith(key + '='):
                    return line.split('=', 1)[1].strip()
    if default is not None:
        return default
    raise SystemExit(
        '%s not found: not in the environment, and not in %s.\n'
        '  Tried, in order: $EDABLO_ENV, %s'
        % (key, path or 'any readable .env', ', '.join(CANDIDATES)))
