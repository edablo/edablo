#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/run_backend_tests.py -- run every backend/scripts/test_*.py.

T2447. CI ran them in a bash loop, one after another (1016 s of a 1095 s job).
This runner keeps what the loop guaranteed -- EVERY file in its OWN interpreter
(T1615), exit code is the verdict, output tail printed for a failure -- and adds:

  * N files at a time (-j, default = CPU count): separate processes, so no shared
    interpreter state; a test that shares a fixed path/port must not.
  * a per-file TIMEOUT (default 300 s). A hanging file is a FAILURE ("TIMEOUT"),
    never an eternal job; the process group is killed.
  * an HONEST COUNT: files found in the tree vs files that reported a verdict.
    Printed always; unequal -> red. A file that vanished, was never started or
    died without a verdict cannot pass silently.
  * KNOWN_FAILING quarantine as before (--known name1,name2): a visible warning,
    and a warning to remove the entry when it starts passing.

  * --only / --skip GLOB and --part 1/3 (T2720): a named part of the files. What is left out is
    counted and printed, and a part that matches nothing is red.

Exit 0 only when every file in the tree passed (or is quarantined and failed).
"""
import argparse, fnmatch, glob, os, signal, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))


# T2720: the longest start first, so that none of them is left running alone at the end. Only the
# order: a name that is not here, or no longer exists, changes nothing.
LONGEST = ("test_selfhosted_install.py", "test_demo_site.py", "test_selfhosted_easy_update.py",
           "test_app_template_apply.py", "test_selfhosted_scripts.py", "test_app_templates.py",
           "test_deps_lines.py", "test_pool_orphans.py", "test_info_subjects.py")


def run_one(path, timeout):
    t0 = time.time()
    p = subprocess.Popen([sys.executable, path], stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True, errors="replace",
                         start_new_session=True)
    try:
        out, _ = p.communicate(timeout=timeout)
        return path, p.returncode, out, time.time() - t0
    except subprocess.TimeoutExpired:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        out, _ = p.communicate()
        return path, "TIMEOUT", (out or "") + "\n[killed after %ss]" % timeout, time.time() - t0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-j", type=int, default=os.cpu_count() or 2)
    ap.add_argument("--timeout", type=int, default=300)
    ap.add_argument("--known", default="", help="comma-separated quarantined file names")
    ap.add_argument("--dir", default=HERE)
    ap.add_argument("--expect", type=int, default=None,
                    help="fail unless exactly this many files exist (self-test hook)")
    ap.add_argument("--only", default="", metavar="GLOB")
    ap.add_argument("--skip", default="", metavar="GLOB")
    ap.add_argument("--part", default="1/1", metavar="N/M")
    a = ap.parse_args()
    known = {x for x in a.known.split(",") if x}
    every = sorted(glob.glob(os.path.join(a.dir, "test_*.py")))
    part, parts = (int(x) for x in a.part.split("/"))
    files = [f for f in every if (not a.only or fnmatch.fnmatch(os.path.basename(f), a.only))
             and not (a.skip and fnmatch.fnmatch(os.path.basename(f), a.skip))][part - 1::parts]
    if len(files) != len(every):
        print("run_backend_tests: %d of %d files here (only=%s skip=%s part=%s)"
              % (len(files), len(every), a.only or "-", a.skip or "-", a.part))
    found = len(files)
    if found == 0 or (a.expect is not None and found != a.expect):
        print("::error::run_backend_tests: found %d test files (expected %s)" % (found, a.expect or ">0"))
        return 1
    files.sort(key=lambda f: os.path.basename(f) not in LONGEST)
    t0 = time.time()
    results, rc = {}, 0
    with ThreadPoolExecutor(max_workers=max(1, a.j)) as ex:
        for path, code, out, dt in ex.map(lambda f: run_one(f, a.timeout), files):
            name = os.path.basename(path)
            results[name] = (code, dt)
            k = name in known
            if code == 0:
                print("PASS  %s  (%.1fs)" % (name, dt))
                if k:
                    print("::warning file=%s::%s is quarantined but now PASSES - remove it from KNOWN_FAILING" % (path, name))
            elif k:
                print("xfail %s (quarantined)" % name)
                print("::warning file=%s::%s failing (quarantined)." % (path, name))
            else:
                print("::error file=%s::%s FAILED (%s, %.1fs)" % (path, name, code, dt))
                print("\n".join(out.rstrip().splitlines()[-25:]))
                rc = 1
    ran = len(results)
    print("run_backend_tests: %d files in tree, %d reported a verdict, -j%d, %.0fs wall"
          % (found, ran, a.j, time.time() - t0))
    slow = sorted(results.items(), key=lambda kv: -kv[1][1])[:5]
    print("slowest: " + ", ".join("%s %.1fs" % (n, d) for n, (_, d) in slow))
    if ran != found:
        print("::error::run_backend_tests: %d files in tree but %d verdicts" % (found, ran))
        return 1
    return rc


if __name__ == "__main__":
    sys.exit(main())
