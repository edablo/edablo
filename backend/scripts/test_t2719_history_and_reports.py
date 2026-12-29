#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2719: what goes into error reports, developer statistics, the change history and the
mail answer.

  python3 backend/scripts/test_t2719_history_and_reports.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend import audit, dev_stats, mailer, person_keys  # noqa: E402
from backend.observability.sentry_backend import _before_send  # noqa: E402

FAILS = []


def check(name, cond, detail=""):
    print(("  ok   " if cond else "  FAIL ") + name + ("" if cond else "  %s" % (detail,)))
    if not cond:
        FAILS.append(name)


ev = _before_send({
    "request": {"url": "https://company-2.example.com/api/auth/invite/TOKEN", "query_string": "sig=abc&pageId=p1",
                "headers": {"Referer": "https://company-2.example.com/panel/invite/TOKEN"}},
    "breadcrumbs": {"values": [{"data": {"url": "http://n8n/webhook/TOKEN"}}]},
}, {})
check("report: request address", ev["request"]["url"] == "https://company-2.example.com/api/auth/invite/[hidden]", ev["request"])
check("report: query", ev["request"]["query_string"] == "pageId=p1&[hidden]", ev["request"]["query_string"])
check("report: no key anywhere", "TOKEN" not in repr(ev) and "abc" not in repr(ev), ev)

dev_stats.req_end("tt", "POST", "/api/public-form/TOKEN", 400, dev_stats.req_start("tt"))
kept = repr(list(dev_stats._ERRORS)) + repr(dev_stats._norm_path("/api/auth/invite/TOKEN"))
check("statistics: address masked", "TOKEN" not in kept and "[hidden]" in kept, kept)
check("statistics: ids still collapse", dev_stats._norm_path("/api/rows/8412") == "/api/rows/:n")

cols = {"field_2"}
got = audit.mask_secrets({"field_1": {"old": "a", "new": "b"}, "field_2": {"old": None, "new": "pw"}}, cols)
check("history: update", got["field_1"]["new"] == "b" and got["field_2"]["old"] is None and got["field_2"]["new"] != "pw", got)
got = audit.mask_secrets({"row": {"field_1": "a", "field_2": "pw"}}, cols)
check("history: whole row", got["row"]["field_1"] == "a" and got["row"]["field_2"] != "pw", got)

out, reason = mailer.classify_response(404, 'The requested webhook "POST private-path" is not registered.')
check("mail: status only", out == mailer.TRANSIENT and "404" in reason and "private-path" not in reason, reason)


class People(person_keys.People):
    def __init__(self, open_):
        self.open, self.me, self.tenant = open_, "me@example.com", "tt"

    def names(self):
        return {"other@example.com": "Other Person"}


check("activity filter: an address of somebody else", People(False).logins_for("other@example.com") == [])
check("activity filter: by name", "other@example.com" in People(False).logins_for("Other Person"))
check("activity filter: own address", People(False).logins_for("me@example.com") == ["me@example.com"])
check("activity filter: owner", People(True).logins_for("other@example.com")[0] == "other@example.com")

from backend import notif_email  # noqa: E402

sent = [notif_email._take_rate("t1", "r%d@example.org" % i, "a@example.org") for i in range(notif_email._SENDER_PER_HOUR + 1)]
check("mail: one sender has a cap", all(sent[:-1]) and not sent[-1])
check("mail: a colleague still sends", notif_email._take_rate("t1", "r0@example.org", "b@example.org"))
left = notif_email._WORKSPACE_PER_HOUR - notif_email._SENDER_PER_HOUR - 1
sent = [notif_email._take_rate("t1", "s%d@example.org" % i, "system") for i in range(left + 1)]
check("mail: the workspace has a cap", all(sent[:-1]) and not sent[-1])
check("mail: another workspace is not touched", notif_email._take_rate("t2", "r0@example.org", "a@example.org"))

if FAILS:
    sys.exit("FAILED: %s" % FAILS)
print("OK")
