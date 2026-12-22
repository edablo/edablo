#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The CLA bot (scripts/cla.py) against a pretend GitHub.

    python3 scripts/test_cla.py
"""
import base64
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import cla  # noqa: E402

ANNA, TOM, BOT = ({"id": 1, "login": "anna", "type": "User"}, {"id": 2, "login": "tom", "type": "User"},
                  {"id": 3, "login": "robot[bot]", "type": "Bot"})
fails = []


def check(what, ok, detail=""):
    if not ok:
        fails.append("%s %s" % (what, detail))


class Fake:
    def __init__(self, commits):
        self.commits, self.file, self.branch, self.status, self.comments = commits, None, False, None, []

    def __call__(self, method, path, body=None, missing_ok=False):
        if method == "GET":
            if path.startswith("/contents/"):
                return self.file and {"sha": "f1", "content": base64.b64encode(json.dumps(self.file).encode()).decode()}
            if path == "/git/ref/heads/" + cla.BRANCH:
                return {} if self.branch and not missing_ok else ({"x": 1} if self.branch else None)
            if path == "/git/ref/heads/main":
                return {"object": {"sha": "m1"}}
            if path == "":
                return {"default_branch": "main"}
            if path == "/pulls/7":
                return {"user": ANNA, "head": {"sha": "h1"}, "base": {"ref": "main"}}
            if path.startswith("/pulls/7/commits"):
                return self.commits
            if path.startswith("/issues/7/comments"):
                return self.comments
        if path == "/git/refs":
            self.branch = True
        elif path.startswith("/contents/"):
            assert self.branch and body["branch"] == cla.BRANCH
            self.file = json.loads(base64.b64decode(body["content"]))
        elif path == "/statuses/h1":
            self.status = body["state"]
        elif path == "/issues/7/comments":
            self.comments.append(body)
        else:
            raise AssertionError((method, path))


def says(user, body, pull=True):
    issue = {"number": 7, **({"pull_request": {}} if pull else {})}
    return {"action": "created", "issue": issue,
            "comment": {"user": user, "body": body, "created_at": "2027-01-01T00:00:00Z", "html_url": "u"}}


OPENED = {"pull_request": {"number": 7}}
go = lambda ev, api, **kw: cla.run(ev, api, "https://github.com", "o/r", **kw)  # noqa: E731

api = Fake([{"sha": "c" * 40, "author": ANNA}, {"sha": "d" * 40, "author": TOM}, {"sha": "e" * 40, "author": BOT}])
go(OPENED, api)
check("a new contributor blocks", api.status == "failure")
check("both authors are asked, the bot is not", "@anna, @tom" in api.comments[0]["body"] and "robot" not in api.comments[0]["body"])
check("the sentence and the agreement are shown", cla.PHRASE in api.comments[0]["body"] and "/o/r/blob/main/CLA.md" in api.comments[0]["body"])
go(OPENED, api)
check("asked once, not at every push", len(api.comments) == 1)
go(says(ANNA, "nice work, I agree"), api)
check("another comment signs nothing", api.file is None)
go(says(ANNA, cla.PHRASE, pull=False), api)
check("a comment under an issue signs nothing", api.file is None)
go(says(ANNA, cla.PHRASE), api)
check("one of two is not enough", api.status == "failure" and set(api.file) == {"1"}, api.file)
go(says({"id": 9, "login": "eve", "type": "User"}, cla.PHRASE), api)
check("a stranger's signature does not count for tom", api.status == "failure")
go(says(TOM, "> " + cla.PHRASE + "."), api)
check("everybody signed", api.status == "success" and api.file["2"]["login"] == "tom", api.file)

api = Fake([{"sha": "c" * 40, "author": None}])
api.file, api.branch = {"1": {}}, True
go(OPENED, api)
check("a commit without an account blocks and is named", api.status == "failure" and "cccccccc" in api.comments[0]["body"])
api = Fake([{"sha": "c" * 40, "author": ANNA}])
go(OPENED, api, exempt={"anna"})
check("an exempt account need not sign", api.status == "success" and not api.comments)

with open(os.path.join(HERE, "..", ".github", "workflows", "cla.yml"), encoding="utf-8") as fh:
    flow = fh.read()
check("the workflow never checks out the pull request", "head" not in flow.split("jobs:")[1] and "${{ github.event" not in flow)

print("\n".join("FAIL  " + f for f in fails) or "PASS: CLA bot")
sys.exit(1 if fails else 0)
