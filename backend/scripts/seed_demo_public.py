#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/seed_demo_public.py -- T2386: the PUBLIC demo tenant for the
open-source launch (epic T719, the maintainer's decision 2026-12-15 #7).

WHAT IT IS. The rental demo `demo-rental` (Northfield Rentals: invented, English, every
widget and view on screen) seeded a second time into its own tenant `demo-public`
(the maintainer, 2026-12-19). The differences:
  * the sign-in printed on its login page is an ORDINARY user, the Visitor (role5, not
    owner, not designer), who sees every page;
  * PUBLIC_DEMO.json switches on the guards in backend/public_demo.py (no mail, no
    outgoing calls, no AI, small uploads, the shared account cannot be taken over);
  * films=False leaves out what those guards do not cover: an automation's HTTP step and
    a table webhook run on any visitor's row change (T2396 S7).

WHY NOT demo-rental ITSELF. Its pages are photographed for the manual and the films, so
a public visitor must not be able to change them.

The owner is a made-up address nobody can sign in as -- the tenant is maintained
by this seed, not in the Designer -- so no real address is ever shown to visitors.

  cd <serving tree> && set -a && . ./.env && set +a \\
    && PANEL_DATA_DIR=/path/to/edablo-data \\
       DEMO_LOGIN_PASSWORD="$(cat <0600 file>)" python3 backend/scripts/seed_demo_public.py

The nightly reset is `demo_reset.py demo-public --yes` (about 25 minutes). A tenant still
holding the older demo-ux tables needs `--rebuild` once.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.realpath(__file__)))))
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))

import seed_demo_northfield as N  # noqa: E402
from demo_seed_kit import DemoTenant  # noqa: E402

CFG = DemoTenant(
    tenant_id="demo-public",
    # The host until the maintainer says "publikuj": the name `demo` (demo.edablo.com) is
    # set in the registry at that moment, not before -- see T2386.
    subdomain=os.environ.get("DEMO_PUBLIC_SUBDOMAIN", "demo-public"),
    name="Northfield Rentals",
    owner_email="owner@northfield.example",
    owner_name="Northfield Owner",
    palette="amber", sidebar_tone="tint",
    demo_login_email="demo@northfield.example",
    demo_login_role=N.VISITOR, demo_login_designer=False, demo_login_name="Demo visitor",
    public_demo=True, films=False,
)

if __name__ == "__main__":
    if not CFG.demo_login_password:
        raise SystemExit("ABORT: DEMO_LOGIN_PASSWORD is empty -- a public demo without "
                         "its printed sign-in is a locked door.")
    raise SystemExit(N.main(CFG))
