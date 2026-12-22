# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/prewarm_status.py -- what the last thumbnail pre-warm did, for Server stats. [T1010]
#
# The hourly job and the panel are two processes that share only the thumbnail cache
# directory, so the job leaves one small file there and the panel reads it. Counts
# only, never a file name: the cache is shared by every company.
#
# `ts` is the point of the file: a job that stopped running logs nothing and fails
# nothing, and new drawings simply have no picture. An old `ts` is the only sign.
#
# Pure stdlib: thumbnail_prewarm.py runs as a script, without the app.
import json
import os
import time

FILE = ".prewarm_last.json"


def summary(failed_state: dict, **counts) -> dict:
    """The record of one run. `too_large` and `broken` split the remembered failures:
    the first is a limit doing its job, the second is a file nobody can draw."""
    too_large = sum(1 for v in failed_state.values() if "too large" in str(v.get("err", "")))
    return {"ts": time.time(), **counts,
            "too_large": too_large, "broken": len(failed_state) - too_large}


def read(cache_dir: str):
    """The last run plus `age_s`, or None when no run has left a record."""
    try:
        with open(os.path.join(cache_dir, FILE), encoding="utf-8") as f:
            value = json.load(f)
        return {**value, "age_s": max(0, round(time.time() - value["ts"]))}
    except (OSError, ValueError, TypeError, KeyError):
        return None
