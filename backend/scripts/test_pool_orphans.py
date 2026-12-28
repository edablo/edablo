#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2612: workers of the story tests must end when their parent is ended.

Starts a parent with two busy workers, ends the parent ALONE (SIGTERM and
SIGKILL, under every start method) and waits for the workers to disappear. A bare
ProcessPoolExecutor is run first as the control: if its workers ended too, this
test would prove nothing. Also: no story test may build a bare pool.
"""
import glob
import os
import signal
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))

PARENT = '''
import multiprocessing, os, sys, time
sys.path.insert(0, %r)
from concurrent.futures import ProcessPoolExecutor
from story_pool import story_pool


def busy(folder):
    open(os.path.join(folder, str(os.getpid())), 'w').close()
    time.sleep(120)


if __name__ == '__main__':
    method, kind, folder = sys.argv[1:]
    multiprocessing.set_start_method(method)
    pool = story_pool(2) if kind == 'story' else ProcessPoolExecutor(2)
    list(pool.map(busy, [folder, folder]))
''' % HERE


def alive(pid):
    try:
        with open('/proc/%d/stat' % pid) as fh:
            return fh.read().rsplit(')', 1)[1].split()[0] != 'Z'
    except (FileNotFoundError, ProcessLookupError):   # gone between open and read
        return False


def left_after(script, method, kind, sig, wait):
    """Workers still running `wait` seconds after the parent alone was ended."""
    with tempfile.TemporaryDirectory() as folder:
        parent = subprocess.Popen([sys.executable, script, method, kind, folder],
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                  start_new_session=True)
        try:
            end = time.time() + 30
            while len(os.listdir(folder)) < 2 and time.time() < end:
                time.sleep(0.05)
            pids = [int(n) for n in os.listdir(folder)]
            assert len(pids) == 2, '%s/%s: the workers did not start' % (method, kind)
            parent.send_signal(sig)
            parent.wait(10)
            end = time.time() + wait
            while any(alive(p) for p in pids) and time.time() < end:
                time.sleep(0.05)
            return [p for p in pids if alive(p)]
        finally:
            try:                                  # only the group this test made
                os.killpg(parent.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            parent.wait(10)


def main():
    bad = []
    for path in sorted(glob.glob(os.path.join(HERE, 'test_story_*.py'))):
        with open(path, encoding='utf-8') as fh:
            text = fh.read()
        if 'ProcessPoolExecutor' in text or 'multiprocessing.Pool' in text:
            bad.append('%s builds a pool of its own: use story_pool()' % os.path.basename(path))
    with tempfile.TemporaryDirectory() as tmp:
        script = os.path.join(tmp, 'parent.py')
        with open(script, 'w', encoding='utf-8') as fh:
            fh.write(PARENT)
        for method in ('fork', 'forkserver', 'spawn'):
            for sig in (signal.SIGTERM, signal.SIGKILL):
                if not left_after(script, method, 'plain', sig, 2):
                    bad.append('%s %s: the control left no orphan, so nothing is proven' % (method, sig.name))
                left = left_after(script, method, 'story', sig, 15)
                if left:
                    bad.append('%s %s: %d worker(s) outlived the parent' % (method, sig.name, len(left)))
    for line in bad:
        print('FAIL ' + line)
    print('FAILED' if bad else 'OK -- no worker outlives its parent (fork, forkserver, spawn)')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
