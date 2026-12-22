# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/baserow_wait.py
"""T2517: asking Baserow again while it still applies an earlier change.

Right after a restart it can refuse a call that way (BaserowBusy). Nothing was written
by a refused call, so asking again cannot make anything twice; every other error may
have written something and is passed on at once. Used where a new company is built:
one refusal there used to roll the whole company back."""
import time

from fastapi import HTTPException

from .baserow_admin import BaserowBusy

PAUSES = (2, 5)   # seconds before the second and the third attempt


def waiting(call):
    def ask(*args, **kw):
        for pause in PAUSES:
            try:
                return call(*args, **kw)
            except BaserowBusy:
                time.sleep(pause)
        try:
            return call(*args, **kw)
        except BaserowBusy:
            raise HTTPException(409, "The database is still finishing an earlier change, so nothing "
                                     "was saved. Wait a minute, then try again.")
    return ask
