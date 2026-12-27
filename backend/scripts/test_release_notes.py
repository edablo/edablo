#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2526 -- the GitHub Release of a stable tag. A dry run: the two shell steps of
release-image.yml run as the workflow writes them, the second against a fake `gh`."""
import os
import subprocess
import sys
import tempfile

import yaml

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
failed = 0


def check(what, ok, got=""):
    global failed
    failed += not ok
    print(f"{'PASS' if ok else 'FAIL'}  {what}" + ("" if ok else f": {got!r}"))


with open(os.path.join(ROOT, ".github/workflows/release-image.yml"), encoding="utf-8") as handle:
    jobs = yaml.safe_load(handle)["jobs"]


def step(job, name):
    return next(s for s in jobs[job]["steps"] if s.get("name") == name)


def run(script, cwd, **env):
    return subprocess.run(["bash", "-c", script], cwd=cwd, capture_output=True, text=True,
                          env=dict(os.environ, **env))


def extract(changelog, version):
    """(exit code, notes) of the step "Release notes" on this CHANGELOG.md."""
    with tempfile.TemporaryDirectory() as tmp:
        with open(os.path.join(tmp, "CHANGELOG.md"), "w", encoding="utf-8") as handle:
            handle.write(changelog)
        done = run(step("build", "Release notes")["run"], tmp, VERSION=version, RUNNER_TEMP=tmp)
        with open(os.path.join(tmp, "release-notes.md"), encoding="utf-8") as handle:
            return done.returncode, handle.read()


SAMPLE = """# Changelog

## [Unreleased]

- later

## [1.2.0] - 2027-01-02

### Added

- new [a link](x)

## [1.1.0] - 2026-12-30

- old

[1.1.0]: https://example.com
"""
check("the section of that version only, without its heading",
      extract(SAMPLE, "1.2.0") == (0, "\n### Added\n\n- new [a link](x)\n\n"), extract(SAMPLE, "1.2.0"))
check("the last section stops before the link list", extract(SAMPLE, "1.1.0") == (0, "\n- old\n\n"), extract(SAMPLE, "1.1.0"))
check("no section: the step fails", extract(SAMPLE, "1.3.0")[0] != 0)
check("a heading with nothing under it: the step fails", extract("## [2.0.0]\n\n## [1.0.0]\n- x\n", "2.0.0")[0] != 0)
check("a dot in the version is a dot", extract("## [1x2x0]\n- no\n", "1.2.0")[0] != 0)
with open(os.path.join(ROOT, "CHANGELOG.md"), encoding="utf-8") as handle:
    real = handle.read()
with open(os.path.join(ROOT, "VERSION"), encoding="utf-8") as handle:
    version = handle.read().strip()
code, notes = extract(real, version)
check(f"CHANGELOG.md has the notes of VERSION {version}", code == 0 and "\n## " not in "\n" + notes, code)


D1, D2 = "sha256:" + "a1" * 32, "sha256:" + "b2" * 32
written = ""


def publish(exists, create_fails=False, digest=D1, digest_cad=D2):
    """The gh calls of the step "GitHub Release"; the text it gave to gh is left in `written`."""
    global written
    with tempfile.TemporaryDirectory() as tmp:
        fake = os.path.join(tmp, "gh")
        with open(fake, "w", encoding="utf-8") as handle:
            handle.write('#!/bin/bash\necho "$*" >> "$CALLS"\n'
                         f'[ "$2" != view ] || exit {0 if exists else 1}\n'
                         f'[ "$2" != create ] || exit {1 if create_fails else 0}\n')
        os.chmod(fake, 0o755)
        calls = os.path.join(tmp, "calls")
        notes_file = os.path.join(tmp, "release-notes.md")
        with open(notes_file, "w", encoding="utf-8") as handle:
            handle.write("- new\n")
        open(calls, "w").close()
        done = run(step("release", "GitHub Release")["run"], tmp, PATH=tmp + os.pathsep + os.environ["PATH"],
                   CALLS=calls, RUNNER_TEMP=tmp, GITHUB_REF_NAME="v1.2.0", GITHUB_REPOSITORY="o/r",
                   IMAGE="ghcr.io/o/r", VERSION="1.2.0", DIGEST=digest, DIGEST_CAD=digest_cad)
        with open(notes_file, encoding="utf-8") as handle:
            written = handle.read()
        with open(calls, encoding="utf-8") as handle:
            lines = handle.read().splitlines()
        return done.returncode, [ln.split()[1] for ln in lines], (lines or [""])[-1].replace(tmp, "TMP")


made = publish(exists=False)
check("a new tag: the release is created from the notes, only for an existing tag",
      made == (0, ["view", "create"], "release create v1.2.0 -R o/r --title v1.2.0 --notes-file TMP/release-notes.md --verify-tag"), made)
check("the text of the release names both images with their digests, after the notes (T2657)",
      written.startswith("- new\n") and f"| `ghcr.io/o/r:1.2.0` | `{D1}` |\n| `ghcr.io/o/r:1.2.0-cad` | `{D2}` |\n" in written, written)
check("without a digest no release is written", [publish(False, digest=d, digest_cad=c)[1] for d, c in (("", D2), (D1, "x"))] == [[], []])
check("a release that exists gets the notes", publish(exists=True)[:2] == (0, ["view", "edit"]), publish(exists=True))
check("made by the other workflow meanwhile: edited instead", publish(False, create_fails=True)[:2] == (0, ["view", "create", "edit"]))

writers = [j for j, v in jobs.items() if "write" in str((v.get("permissions") or {}).get("contents"))]
check("one job of this workflow may write to the repository", writers == ["release"], writers)
check("that job checks out nothing", "actions/checkout" not in str(jobs["release"]["steps"]))
check("only a stable tag, after its image", jobs["release"]["if"] == "needs.build.outputs.channel == 'stable'"
      and jobs["release"]["needs"] == ["build", "image"]
      and step("build", "Release notes")["if"] == "steps.v.outputs.channel == 'stable'")

sys.exit(1 if failed else 0)
