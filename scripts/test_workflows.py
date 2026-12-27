#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""No workflow merges, approves or pushes: only the project owner merges (CONTRIBUTING.md).

    python3 scripts/test_workflows.py

Reads .github/workflows. Refused: a command or an API that merges or approves a pull
request or pushes a branch, a known auto-merge action, a right to write that is not listed
in WRITES, `pull_request_target` anywhere but in the CLA bot, and the CLA bot checking out
anything but `main`. Adding to WRITES is a decision the reviewer sees in the diff.
"""
import glob
import json
import os
import re
import sys

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WRITES = {   # (workflow file, job or None for the whole file) -> rights
    ("cla.yml", None): {"contents", "pull-requests", "issues", "statuses"},
    ("docs.yml", "release-pdf"): {"contents"},
    ("pages.yml", "publish"): {"pages", "id-token"},
    ("release-image.yml", "image"): {"packages", "id-token", "attestations"},   # signs the images, no key
    ("release-image.yml", "release"): {"contents"},   # the text of the GitHub Release; no checkout
}
MERGES = re.compile(
    r"gh\s+pr\s+(?:merge|review)|/pulls/[^\s\"']*/(?:merge|reviews)|/merges\b|auto-?merge|"
    r"mergePullRequest|addPullRequestReview|merge_method|git\s+push|approve-action", re.I)


def rights(p):
    if p is None:
        return set()
    if isinstance(p, str):
        return {"everything"} if p == "write-all" else set()
    return {k for k, v in p.items() if v == "write"}


def problems(name, text):
    """What is wrong with one workflow file."""
    doc = yaml.safe_load(text)
    on = doc.get("on", doc.get(True))   # YAML 1.1 reads the key `on` as true
    code = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))
    bad = ["%s: %r merges, approves or pushes" % (name, m.group(0)) for m in MERGES.finditer(code)]
    if "permissions" not in doc:
        bad.append("%s: no top-level permissions" % name)
    for job, p in [(None, doc.get("permissions"))] + [(j, d.get("permissions")) for j, d in doc["jobs"].items()]:
        extra = rights(p) - WRITES.get((name, job), set())
        if extra:
            bad.append("%s, %s: may write %s" % (name, job or "whole file", ", ".join(sorted(extra))))
    if "pull_request_target" in on or "workflow_run" in on:
        refs = re.findall(r"^\s*ref:\s*(\S+)", code, re.M)
        if name != "cla.yml" or refs != ["main"] * code.count("actions/checkout@"):
            bad.append("%s: runs with rights on a pull request and does not keep to `main`" % name)
    return bad


def main():
    ok = True

    def check(label, cond, detail=""):
        nonlocal ok
        ok = ok and cond
        print(("ok    " if cond else "FAIL  ") + label + ("" if cond else "\n      " + str(detail)))

    head = "on: push\npermissions:\n  contents: read\njobs:\n  a:\n    runs-on: x\n    steps:\n      - run: "
    for planted in ("gh pr merge 5 --auto", "curl -X PUT $API/pulls/5/merge", "git push origin main",
                    "gh pr review 5 --approve"):
        check("finds: " + planted, problems("x.yml", head + planted))
    check("a harmless file passes", problems("x.yml", head + "echo hi") == [])
    check("finds a right to write", problems("x.yml", head.replace("read", "write") + "echo hi"))
    check("finds write-all", problems("x.yml", head.replace("\n  contents: read", " write-all") + "echo hi"))
    check("finds pull_request_target", problems("x.yml", head.replace("push", "pull_request_target", 1) + "echo hi"))

    files = sorted(glob.glob(os.path.join(ROOT, ".github", "workflows", "*.y*ml")))
    check("there are workflows to read", len(files) > 3, files)
    for path in files:
        with open(path, encoding="utf-8") as fh:
            bad = problems(os.path.basename(path), fh.read())
        check(os.path.basename(path), not bad, "\n      ".join(bad))
    with open(os.path.join(ROOT, "scripts", "cla.py"), encoding="utf-8") as fh:
        check("the CLA bot does not merge or approve", not MERGES.search(fh.read()))
    with open(os.path.join(ROOT, ".github", "CODEOWNERS"), encoding="utf-8") as fh:
        lines = [line.split() for line in fh if line.strip() and not line.startswith("#")]
    check("CODEOWNERS: one owner of everything", len(lines) == 1 and lines[0][0] == "*" and len(lines[0]) == 2, lines)

    rules = os.path.join(ROOT, "private", "rulesets", "1-checks.json")   # not published
    if os.path.exists(rules):
        with open(rules, encoding="utf-8") as fh:
            need = {c["context"] for r in json.load(fh)["rules"] if r["type"] == "required_status_checks"
                    for c in r["parameters"]["required_status_checks"]}
        with open(os.path.join(ROOT, ".github", "workflows", "ci.yml"), encoding="utf-8") as fh:
            jobs = set(yaml.safe_load(fh)["jobs"])
        check("required checks = the jobs of CI and the CLA", need == jobs | {"CLA"}, (need, jobs))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
