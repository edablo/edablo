#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/story_pool.py -- the process pool of the story tests (T2612).

A worker of a plain ProcessPoolExecutor holds both ends of the call queue, so it
never sees end of file: when the parent alone is ended (timeout, kill, closed
session) the workers sleep on for ever. Here every worker watches its parent and
leaves when the parent is gone, whatever the start method.
"""
import multiprocessing
import os
import threading
from concurrent.futures import ProcessPoolExecutor


def _leave_with_parent():
    parent = multiprocessing.parent_process()

    def watch():
        parent.join()
        os._exit(1)

    threading.Thread(target=watch, daemon=True).start()


def story_pool(workers, **kwargs):
    """ProcessPoolExecutor whose workers do not outlive the process that made them."""
    return ProcessPoolExecutor(workers, initializer=_leave_with_parent, **kwargs)
