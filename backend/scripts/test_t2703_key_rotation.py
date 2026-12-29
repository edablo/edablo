#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2703 -- new keys for "Send email" steps: mail keeps going and no unfinished edit is
published. SQLite for the two tables and the keys, a fake Baserow with a running copy.

  python3 backend/scripts/test_t2703_key_rotation.py
"""
import copy
import itertools
import os
import sqlite3
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend import account_links, automation_key_rotation as R, router_automation_keys as K   # noqa: E402

PASS, FAIL = 0, []


def check(label, cond, extra=None):
    global PASS
    if cond:
        PASS += 1
    else:
        FAIL.append(label + ('' if extra is None else f'  [{extra}]'))


DB = None


def sql(statement, args, fetch=False):
    cur = DB.execute(statement.replace("%s", "?"), args)
    return cur.fetchall() if fetch else None


R._sql = sql
numbers = itertools.count(1)


def mint(tenant, login, scope="mint", label=None):
    key = f"edablok_{next(numbers)}"
    DB.execute("INSERT INTO panel.automation_keys VALUES (?,?,?,?,?,NULL)", (K._key_sha(key), tenant, label, login, scope))
    return key, 1, None


K.mint_key = mint


def step(node_id, key):
    return {"id": node_id, "type": "http_request", "label": "Send email (edablo)",
            "service": {"url": {"formula": "'https://x/api/automations/email'"}, "integration_id": 7,
                        "headers": [{"key": "X-Automation-Key", "value": {"formula": f"'{key}'"}}]}}


def key_of(node):
    return R.email_key_in(node)


def live(key):
    return DB.execute("SELECT revoked_at IS NULL FROM panel.automation_keys WHERE token_sha256=?",
                      (K._key_sha(key),)).fetchone() == (1,)


class Baserow:
    def __init__(self):
        self.flows, self.running, self.published = {}, {}, []
        self.fail_publish = self.fail_patch = self.fail_list = False

    def add(self, i, nodes, state="draft"):
        self.flows[i] = {"wf": {"id": i, "name": f"Auto {i}", "state": state, "published_on": None,
                                "graph": {"0": nodes[0]["id"] if nodes else None}}, "nodes": nodes}

    def __call__(self, path, method="GET", body=None, **_):
        parts = path.strip("/").split("/")
        if parts[1] == "applications":
            if self.fail_list:
                raise RuntimeError("down")
            return {"workflows": [f["wf"] for f in self.flows.values()]}
        if parts[1] == "jobs":
            return {"state": "failed" if self.fail_publish else "finished"}
        if parts[2] == "node":
            if self.fail_patch:
                raise RuntimeError("down")
            node = next(n for f in self.flows.values() for n in f["nodes"] if n["id"] == int(parts[3]))
            node["service"].update({k: v for k, v in body["service"].items() if k != "type"})
            return node
        if parts[2] == "workflow":
            return copy.deepcopy(self.flows[int(parts[3])]["nodes"])
        i = int(parts[3])
        if method == "POST":
            self.published.append(i)
            if not self.fail_publish:
                self.running[i] = copy.deepcopy(self.flows[i]["nodes"])
                self.flows[i]["wf"].update(published_on=f"p{next(numbers)}", state="live")
            return {"id": next(numbers), "state": "pending"}
        return copy.deepcopy(self.flows[i]["wf"])

    def mail_works(self):
        return all(live(key_of(n)) for nodes in self.running.values() for n in nodes if key_of(n))


def world():
    global DB
    DB = sqlite3.connect(":memory:")
    DB.execute("ATTACH ':memory:' AS panel")
    DB.executescript(R.DDL)
    DB.execute("CREATE TABLE panel.automation_keys (token_sha256 text, tenant_id text, label text, "
               "created_by text, scope text, revoked_at text)")
    return Baserow()


def designer_step(br, i, node_id, state="draft", publish=False):
    key = mint("acme", "des@example.org", "email", f"automation wf{i} node{node_id}")[0]
    br.add(i, [step(node_id, key)], state)
    if publish:
        R.publish(br, "acme", i, "des@example.org", sleep=lambda s: None)
    return key


def rotate(br):
    br.published.clear()
    return R.rotate(br, "acme", 9, "des@example.org", "boss@example.org", lambda t, i: None, sleep=lambda s: None)


def publish(br, i):
    R.publish(br, "acme", i, "boss@example.org", sleep=lambda s: None)


def draft_key(br, i):
    return key_of(br.flows[i]["nodes"][0])


# ── published, nothing changed since ─────────────────────────────
br = world()
old = designer_step(br, 1, 11, publish=True)
names = rotate(br)
check('published again by itself, then the old key ends', (names, br.published, live(old)) == ([], [1], False),
      (names, br.published, live(old)))
check('...and mail works with the new key', br.mail_works() and draft_key(br, 1) != old and live(draft_key(br, 1)))

# ── edited since the publish ─────────────────────────────────────
br = world()
old = designer_step(br, 1, 11, publish=True)
br.flows[1]["nodes"][0]["label"] = "half done"
names = rotate(br)
check('unfinished edits are not published', (names, br.published) == (["Auto 1"], []), (names, br.published))
check('...the old key goes on working', live(old) and br.mail_works())
check('asked again, it says the same', rotate(br) == ["Auto 1"] and br.published == [] and live(old))
publish(br, 1)
check('publishing it ends the old key', not live(old) and br.mail_works())

# ── published before the panel recorded publishes ────────────────
br = world()
old = designer_step(br, 1, 11, publish=True)
DB.execute("DELETE FROM panel.automation_published")
check('no record of the publish: the owner publishes', rotate(br) == ["Auto 1"] and br.published == [] and live(old))

# ── never published, paused ──────────────────────────────────────
br = world()
old = designer_step(br, 1, 11)
check('a never published one gets a new key and stays unpublished',
      (rotate(br), br.published, live(old), live(draft_key(br, 1))) == ([], [], False, True))
br = world()
old = designer_step(br, 1, 11, publish=True)
br.flows[1]["wf"]["state"] = "paused"
check('a paused one is not switched on', rotate(br) == ["Auto 1"] and br.published == [] and live(old))

# ── steps that fail ──────────────────────────────────────────────
br = world()
old = designer_step(br, 1, 11, publish=True)
br.fail_publish = True
check('a publish that fails leaves the old key', rotate(br) == ["Auto 1"] and live(old) and br.mail_works())
br.fail_publish = False
publish(br, 1)
check('...until a publish goes through', not live(old) and br.mail_works())
br = world()
old = designer_step(br, 1, 11, publish=True)
br.fail_patch = True
check('a step that cannot be saved leaves the old key', rotate(br) == ["Auto 1"] and br.published == [] and live(old))
br.fail_patch = False
publish(br, 1)
check('...publishing swaps it first', not live(old) and br.mail_works() and draft_key(br, 1) != old)
br = world()
old = designer_step(br, 1, 11, publish=True)
br.fail_list = True
try:
    rotate(br)
    check('unreadable automations raise', False)
except RuntimeError:
    check('...and no key is touched', live(old) and br.mail_works())

# ── a step only the running version still has ────────────────────
br = world()
old = designer_step(br, 1, 11, publish=True)
br.flows[1]["nodes"] = []
check('removed in the editor, still running: kept and named', rotate(br) == ["Auto 1"] and live(old))
publish(br, 1)
check('...ends with the publish', not live(old))

# ── one key in two automations ───────────────────────────────────
br = world()
old = designer_step(br, 1, 11, publish=True)
br.add(2, [step(21, old)])
publish(br, 2)
br.flows[2]["nodes"][0]["label"] = "half done"
check('one key, two holders: it stays for the unpublished one', rotate(br) == ["Auto 2"] and live(old) and br.mail_works())
R.forget("acme", 2)
del br.flows[2], br.running[2]
check('deleting that one ends it', not live(old) and br.mail_works())

# ── nobody's keys ────────────────────────────────────────────────
br = world()
check('no keys, no work', rotate(br) == [] and account_links.lost_building({"tenant_id": "acme"}, "a@example.org") == {})
R.move_keys("acme", "des@example.org", "new@example.org")
designer_step(br, 1, 11)
R.move_keys("acme", "des@example.org", "new@example.org")
check('keys follow a changed address', len(R.keys_of("acme", "new@example.org")) == 1 and not R.keys_of("acme", "des@example.org"))

print(f'{PASS} passed, {len(FAIL)} failed')
for f in FAIL:
    print('FAIL: ' + f)
sys.exit(1 if FAIL else 0)
