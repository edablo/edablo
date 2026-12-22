#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_demo_public_seed.py -- T2396 S7: the public demo is the rental demo
without the parts that leave the tenant, and its reset refuses BEFORE it deletes.

    python3 backend/scripts/test_demo_public_seed.py
"""
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.realpath(__file__))
for p in (HERE, os.path.dirname(os.path.dirname(HERE))):
    if p not in sys.path:
        sys.path.insert(0, p)
os.environ["PANEL_DATA_DIR"] = tempfile.mkdtemp(prefix="t2396s7_")
os.environ.pop("DEMO_FILMS", None)
os.environ["DEMO_LOGIN_PASSWORD"] = ""

from backend.scripts.skip_policy import skip_import  # noqa: E402

try:
    import demo_rental_story as story
    import demo_reset as R
    import seed_demo_northfield as N
    import seed_demo_northfield_s5 as S5
    import seed_demo_public as P
except Exception as exc:                                  # pragma: no cover
    skip_import("test_demo_public_seed", exc)

PASS, FAIL = [], []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS  " if cond else "FAIL  ") + name + ("" if cond else "  " + str(detail)))


class FakeWorkflow:
    """Records the steps of an automation instead of writing them to Baserow."""
    steps = {}

    def __init__(self, cfg, F, name):
        self.name = name
        self.steps[name] = []

    def ref(self, node, table, name, row="", tail=""):
        return "x"

    def _step(self, kind):
        self.steps[self.name].append(kind)
        return len(self.steps[self.name])

    def publish(self):
        pass

    def __getattr__(self, kind):
        return lambda *a, **k: self._step(a[0] if kind == "add" else kind)


def built(cfg, receiver="https://receiver.example/x"):
    FakeWorkflow.steps = {}
    calls = []
    keep = {n: getattr(S5, n) for n in ("Workflow", "next_numbers", "webhook", "ai_profile", "receiver")}
    S5.Workflow, S5.next_numbers = FakeWorkflow, lambda T: None
    S5.webhook = lambda cfg, T: calls.append("webhook")
    S5.ai_profile = lambda cfg: calls.append("ai")
    S5.receiver = lambda tenant_id: receiver
    try:
        S5.start(cfg, {}, None)
    finally:
        for n, v in keep.items():
            setattr(S5, n, v)
    return FakeWorkflow.steps, calls


check("public: films off, Visitor, not a designer",
      P.CFG.films is False and P.CFG.public_demo and P.CFG.demo_login_role == N.VISITOR and not P.CFG.demo_login_designer)
check("rental: films on", N.CFG.films is True and not N.CFG.public_demo)

steps, calls = built(P.CFG)
outgoing = {k for v in steps.values() for k in v if k in ("mail", "http_request")}
check("public: no automation sends mail or calls out, even with a receiver on the host", not outgoing, steps)
check("public: A1-A5 and the numbering of enquiries stay",
      {S5.A1, S5.A2, S5.A3, S5.A4, S5.A5, S5.A7} == set(steps), list(steps))
check("public: an enquiry from the form still gets its number", "write" in steps.get(S5.A7, []), steps.get(S5.A7))
check("public: no webhook, no AI profile", calls == [], calls)
from backend import ai_settings  # noqa: E402
check("public: AI is switched off", ai_settings.load("demo-public")["enabled"] is False)

steps, calls = built(N.CFG)
check("films: mail and the customer call are there",
      "mail" in steps[S5.A7] and "http_request" in steps[S5.A6] and calls == ["webhook", "ai"], (steps, calls))

# ---- the reset: whatever can refuse does so before the first delete
deleted = []
fake = {"get_tenant": lambda t: {"baserow_app_id": 1}, "tenant_users_table": lambda t: (9, {})}
keep_tm = {k: getattr(R.tm, k) for k in fake}
for k, v in fake.items():
    setattr(R.tm, k, v)
R._domain_tables = lambda app, users: [(1, "Bookings")]
R._row_ids = lambda tid: [1, 2]
R._delete_rows = lambda tid, ids: deleted.append(tid)
S5.stop = lambda cfg, T: deleted.append("stop:" + cfg.tenant_id)
try:
    check("reset of the public demo without its password: refused, nothing deleted",
          R.main(["demo-public", "--yes"]) == 1 and deleted == [], deleted)
    P.CFG.demo_login_password = "shown"
    good = story.check_story
    story.check_story = lambda S: ["broken on purpose"]
    try:
        R.main(["demo-public", "--yes"])
        refused = False
    except SystemExit as e:
        refused = "story inconsistent" in str(e.code)
    finally:
        story.check_story = good
    check("reset with a story that does not add up: refused, nothing deleted", refused and deleted == [], deleted)
    ran = []
    R.runpy.run_path = lambda p, run_name: ran.append((os.path.basename(p), os.environ.get("DEMO_SEED_SKIP_CONFIGS")))
    R._public_history = lambda cfg: ran.append("history")
    rc = R.main(["demo-public", "--yes"])
    check("a good reset stops the automations and leaves the emptying to the seed", deleted == ["stop:demo-public"], deleted)
    check("a good reset writes the pages again and then the history",
          rc == 0 and ran == [("seed_demo_public.py", None), "history"], ran)
finally:
    for k, v in keep_tm.items():
        setattr(R.tm, k, v)

# ---- the morning: hires left for the visitor to hand over, never all of them
import types  # noqa: E402
from datetime import date  # noqa: E402


def morning(n):
    """n hires handed over today -> how many protocols the seed takes back."""
    day, gone = date.today().isoformat(), []
    rows = [{"id": i, "Number": f"BK-{i}", "From": day, "Equipment": [{"id": i}], "Status": {"value": "Out"},
             "Handovers": [{"id": i}], "Deliveries": []} for i in range(1, n + 1)]
    keep, keep_ux = S5._br_j, sys.modules.get("seed_demo_ux")
    sys.modules["seed_demo_ux"] = types.SimpleNamespace(all_rows=lambda tid: rows)
    S5._br_j = lambda path, method="GET", body=None: gone.append(path) if method == "DELETE" else None
    try:
        S5.morning({"Bookings": 1, "Handovers": 2, "Equipment": 3})
    finally:
        S5._br_j, sys.modules["seed_demo_ux"] = keep, keep_ux
    return len(gone)


check("the morning leaves up to four hires to hand over and one handed over",
      [morning(n) for n in (0, 1, 3, 7)] == [0, 0, 2, 4], [morning(n) for n in (0, 1, 3, 7)])

check("mail domains end at a whole word",
      [story.mail_domain(n) for n in ("Riverside Construction and Assembly Company, X", "Havelbau Construction")]
      == ["riversideconstruction.example", "havelbauconstruction.example"],
      story.mail_domain("Riverside Construction and Assembly Company, X"))

print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
sys.exit(1 if FAIL else 0)
