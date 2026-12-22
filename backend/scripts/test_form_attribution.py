#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2389: which installation shows "Built on edablo by EDAB Automation" on public forms.

Self-hosted: yes, unless EDABLO_COMMERCIAL_LICENCE holds a licence number. Our hosting:
no. Both answers a form can give (the public page and the designer's preview) carry it.

    python3 backend/scripts/test_form_attribution.py
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend.scripts.skip_policy import skip_import  # noqa: E402

try:
    from backend import edablo_mode
    from backend.public_form_visibility import _rules_payload
except Exception as exc:  # noqa: BLE001
    skip_import("test_form_attribution", exc)

failed = 0


def check(name, ok):
    global failed
    failed += not ok
    print(("PASS  " if ok else "FAIL  ") + name)


def shown(**env):
    for k in ("EDABLO_MODE", "EDABLO_SELF_HOSTED", "EDABLO_COMMERCIAL_LICENCE"):
        os.environ.pop(k, None)
    os.environ.update(env)
    return edablo_mode.form_attribution()


def read(p):
    with open(os.path.join(ROOT, p), encoding="utf-8") as fh:
        return fh.read()


# EDABLO_SELF_HOSTED=1 answers without a database; `single` asks the stored mode only in mode()
check("our hosting (no variable set): no line", shown() is False)
check("our hosting is not switched on by the licence variable", shown(EDABLO_COMMERCIAL_LICENCE="") is False)
check("self-hosted, one company: the line is there", shown(EDABLO_MODE="single") is True)
check("self-hosted, many companies: the line is there", shown(EDABLO_SELF_HOSTED="1", EDABLO_MODE="multi") is True)
check("a licence number removes it", shown(EDABLO_MODE="single", EDABLO_COMMERCIAL_LICENCE="EDB-2027-001") is False)
for v in ("", "  ", "0", "false", "No"):
    check(f"{v!r} is not a licence number", shown(EDABLO_MODE="single", EDABLO_COMMERCIAL_LICENCE=v) is True)

router = read("backend/router_public_form.py")
check("the public form and the preview use the same builder", router.count("**_rules_payload(proj)") == 2)
os.environ["EDABLO_COMMERCIAL_LICENCE"] = ""
os.environ["EDABLO_MODE"] = "single"
check("...which carries the answer, also for a link without a designed form",
      _rules_payload(None)["attribution"] is True)
for p in ("frontend/src/pages/PublicFormPage.jsx", "frontend/src/components/StandingFormLinkModal.jsx"):
    check(f"{p} shows it", re.search(r"attribution && <Attribution", read(p)) is not None)
notice = read("NOTICE")
check("NOTICE names public forms and the variable",
      "public form" in notice and edablo_mode.LICENCE_VAR in notice)
check("the variable is in .env.example", f"# {edablo_mode.LICENCE_VAR}=\n" in read("selfhosted/.env.example"))

sys.exit(1 if failed else 0)
