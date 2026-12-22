#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The bot of .github/workflows/cla.yml: has everyone in this pull request signed CLA.md?

    python3 scripts/cla.py          run by the workflow (GITHUB_EVENT_PATH, GITHUB_TOKEN)

Asked are the author of the pull request and the author of every commit. Signing = a
comment with exactly PHRASE, from one's own account. Signatures are kept as
signatures.json on the branch `cla-signatures` of this repository: account number, name,
date and a link to the comment. The result is the commit status "CLA"; a branch rule that
requires it is what blocks a merge.

It runs on pull_request_target, with write access, so it must never run or check out the
code of the pull request, and must treat all text in the event as data.
"""
import base64
import json
import os
import sys
import urllib.error
import urllib.request

PHRASE = "I have read the CLA and I agree to it"
BRANCH, FILE = "cla-signatures", "signatures.json"
MARK = "<!-- edablo-cla -->"


class Api:
    def __init__(self, repo, token):
        self.base = "https://api.github.com/repos/" + repo
        self.token = token

    def __call__(self, method, path, body=None, missing_ok=False):
        req = urllib.request.Request(self.base + path, method=method, headers={
            "Authorization": "Bearer " + self.token, "Accept": "application/vnd.github+json"},
            data=None if body is None else json.dumps(body).encode())
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read() or b"null")
        except urllib.error.HTTPError as e:
            if e.code == 404 and missing_ok:
                return None
            raise


def all_pages(api, path):
    out, page = [], 1
    while True:
        got = api("GET", "%s?per_page=100&page=%d" % (path, page))
        out += got
        if len(got) < 100:
            return out
        page += 1


def read_signatures(api):
    """({account id: entry}, the file's sha or None)"""
    f = api("GET", "/contents/%s?ref=%s" % (FILE, BRANCH), missing_ok=True)
    if not f:
        return {}, None
    return json.loads(base64.b64decode(f["content"])), f["sha"]


def add_signature(api, comment, number):
    user = comment["user"]
    for attempt in range(3):
        signed, sha = read_signatures(api)
        if str(user["id"]) in signed:
            return
        if sha is None and not api("GET", "/git/ref/heads/" + BRANCH, missing_ok=True):
            base = api("GET", "/git/ref/heads/" + api("GET", "")["default_branch"])
            api("POST", "/git/refs", {"ref": "refs/heads/" + BRANCH, "sha": base["object"]["sha"]})
        signed[str(user["id"])] = {"login": user["login"], "date": comment["created_at"],
                                   "comment": comment["html_url"]}
        body = {"message": "CLA signed in #%d" % number, "branch": BRANCH,
                "content": base64.b64encode((json.dumps(signed, indent=1, sort_keys=True) + "\n").encode()).decode()}
        if sha:
            body["sha"] = sha
        try:
            api("PUT", "/contents/" + FILE, body)
            return
        except urllib.error.HTTPError as e:
            if e.code not in (409, 422) or attempt == 2:   # somebody signed in the same second
                raise


def unsigned(pr, commits, signed, exempt=()):
    """(names still to sign, commits whose author has no GitHub account)"""
    people, strangers = {pr["user"]["id"]: pr["user"]}, []
    for c in commits:
        if c.get("author"):
            people[c["author"]["id"]] = c["author"]
        else:
            strangers.append(c["sha"][:8])
    names = [u["login"] for i, u in people.items()
             if u.get("type") != "Bot" and str(i) not in signed and u["login"].lower() not in exempt]
    return sorted(names), strangers


def message(names, strangers, cla_url):
    out = [MARK, "Thank you for the pull request. Before it can be merged, please read the short "
           "[contributor agreement](%s)." % cla_url]
    if names:
        out.append("To sign, %s: post a comment with exactly this sentence:\n\n> %s\n\nOnce is enough for all "
                   "your pull requests." % (", ".join("@" + n for n in names), PHRASE))
    if strangers:
        out.append("The author of commit %s is not linked to a GitHub account. Add the e-mail address of the commit "
                   "to your account, or change the commit's author." % ", ".join("`%s`" % s for s in strangers))
    return "\n\n".join(out)


def run(event, api, server, repo, exempt=()):
    comment = event.get("comment")
    if comment:
        if "pull_request" not in event["issue"] or event.get("action") != "created":
            return "not a pull request"
        if comment["body"].strip().lstrip("> ").rstrip(".") != PHRASE:
            return "another comment"
        number = event["issue"]["number"]
        add_signature(api, comment, number)
    else:
        number = event["pull_request"]["number"]
    pr = api("GET", "/pulls/%d" % number)
    signed, _sha = read_signatures(api)
    names, strangers = unsigned(pr, all_pages(api, "/pulls/%d/commits" % number), signed, exempt)
    done = not names and not strangers
    cla_url = "%s/%s/blob/%s/CLA.md" % (server, repo, pr["base"]["ref"])
    api("POST", "/statuses/" + pr["head"]["sha"], {
        "context": "CLA", "state": "success" if done else "failure", "target_url": cla_url,
        "description": "Everyone has signed" if done else "Waiting for a signature"})
    if not done and not any(MARK in (c.get("body") or "") for c in all_pages(api, "/issues/%d/comments" % number)):
        api("POST", "/issues/%d/comments" % number, {"body": message(names, strangers, cla_url)})
    return "signed" if done else "waiting for " + ", ".join(names + strangers)


if __name__ == "__main__":
    with open(os.environ["GITHUB_EVENT_PATH"], encoding="utf-8") as fh:
        ev = json.load(fh)
    repository = os.environ["GITHUB_REPOSITORY"]
    skip = {n.strip().lower() for n in os.environ.get("CLA_EXEMPT", "").split(",") if n.strip()}
    print(run(ev, Api(repository, os.environ["GITHUB_TOKEN"]), os.environ["GITHUB_SERVER_URL"], repository, skip))
    sys.exit(0)
