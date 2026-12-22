# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/version.py -- T2341 (epic T719): the version of the application.
#
# ONE source: the file `VERSION` in the repository root (semver, e.g. 0.9.0).
# The backend reads it here, the panel shows it in Settings > About (it arrives
# with /api/health) and /api/version answers with it; frontend/package.json
# carries the same number and test_migrations.py fails when the two differ.
#
# It is the number a self-hosted installation is updated BY: the Docker image is
# tagged with it (T2342) and the migration ledger records which version applied
# each migration. Bump it in the commit that is released -- MAJOR for a change an
# installation has to act on, MINOR for features, PATCH for fixes. The schema
# version (backend/migrations.py) is a separate counter and moves only when a
# migration is added.
#
# Leaf module: standard library only (bootstrap and migrations import it before
# anything else is loaded).
from __future__ import annotations

import os
import re

_SEMVER = re.compile(r"^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?$")


def _read() -> str:
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "VERSION")
    try:
        with open(path, encoding="utf-8") as f:
            v = f.read().strip()
    except OSError:
        return "0.0.0"      # a tree without the file (never a release): visibly not a version
    return v if _SEMVER.match(v) else "0.0.0"


APP_VERSION = _read()
