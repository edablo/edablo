#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/apply_app_template_file.py -- T2294 S6: try an app-template FILE
# on a tenant before it is committed to app_templates/.
#
# The second half of "Save as template": export_app_template.py writes a JSON
# file; this applies that file through the SAME engine the gallery uses
# (app_template_apply.apply -- journal, rollback, name-clash suffix), so "does
# the exported template actually build" is answered on a throwaway tenant
# instead of by a customer. Internal tool; not reachable from the panel.
#
# Refuses the customer tenants by name: a template under test belongs on
# sandbox or on a tenant made for the purpose.
#
# Run ON PRODUCTION from a serving tree:
#   cd /path/to/edablo && set -a && . ./.env && set +a \
#     && PANEL_DATA_DIR=/path/to/edablo-data \
#        python3 backend/scripts/apply_app_template_file.py --tenant tpl-test \
#          --file /tmp/my-app.json [--sample] [--lang pl] [--fail-after pages]

import argparse
import json
import os
import sys

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

REFUSED = {"northwind", "wingtip", "contoso"}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Apply an app-template file to a test tenant.")
    ap.add_argument("--tenant", required=True)
    ap.add_argument("--file", required=True)
    ap.add_argument("--sample", action="store_true", help="also create the file's sample rows")
    ap.add_argument("--lang", default="en")
    ap.add_argument("--fail-after", default=None, help="test hook: fail after this step and roll back")
    a = ap.parse_args(argv)
    if a.tenant.strip().lower() in REFUSED:
        raise SystemExit(f"refusing to apply a template under test to customer tenant {a.tenant!r}")

    from backend import app_templates
    from backend import app_template_apply as applier
    from backend.app_template_job import TenantLock
    from backend.app_template_ops import BaserowOps
    from backend.tenant_context import tenant_app_id

    with open(a.file, encoding="utf-8") as f:
        tpl = json.load(f)
    problems = app_templates.validate_template(tpl)
    if problems:
        for p in problems:
            print("INVALID  " + p, file=sys.stderr)
        return 1
    app_id = tenant_app_id(a.tenant)
    if not app_id:
        raise SystemExit(f"tenant {a.tenant!r} has no database")
    ops = BaserowOps()
    with TenantLock(a.tenant):
        try:
            applier.recover(a.tenant, ops)
            rec = applier.apply(a.tenant, app_id, tpl, ops, lang=a.lang, sample_rows=a.sample,
                                actor="apply_app_template_file", fail_after=a.fail_after)
        except applier.ApplyFailed as e:
            print(json.dumps({"ok": False, "step": e.step, "rolledBack": e.rolled_back,
                              "leftovers": e.leftovers, "message": str(e)}, ensure_ascii=False))
            return 2
    print(json.dumps({"ok": True, "applyId": rec["id"], "tables": rec["tables"],
                      "tableNames": rec["tableNames"], "pages": rec["pages"],
                      "sectionId": rec["sectionId"],
                      "sampleRows": sum(len(v) for v in rec["sampleRows"].values())}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
