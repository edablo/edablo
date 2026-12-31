# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/cad_result_file.py -- T2734: sending a file the CAD converter made. The converter is
# another service with its own folder (cad_derivative.CAD_DIR); cad_derivative itself stays
# pure stdlib because the converter imports it.
import os
import stat

from fastapi.responses import FileResponse

from . import cad_derivative as cd


def open_result(path):
    """(descriptor, stat) of a finished file, opened without following a link and only when it
    really lies under CAD_DIR. Raises FileNotFoundError for anything else."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    except OSError as e:
        raise FileNotFoundError(path) from e
    st, here = os.fstat(fd), os.path.realpath("/proc/self/fd/%d" % fd)
    if not stat.S_ISREG(st.st_mode) or not here.startswith(os.path.realpath(cd.CAD_DIR) + os.sep):
        os.close(fd)
        raise FileNotFoundError(path)
    return fd, st


def read_picture(path, limit=8 * 1024 * 1024):
    """The bytes of a finished picture, or None when there is none to show."""
    try:
        fd, st = open_result(path)
    except FileNotFoundError:
        return None
    with os.fdopen(fd, "rb") as f:
        return f.read() if st.st_size <= limit else None


class ResultFile(FileResponse):
    """A finished file of the converter: what was checked is what is sent. Raises
    FileNotFoundError when there is none."""

    def __init__(self, path, **kw):
        self._fd, st = open_result(path)
        super().__init__("/proc/self/fd/%d" % self._fd, stat_result=st, **kw)

    async def __call__(self, scope, receive, send):
        try:
            await super().__call__(scope, receive, send)
        finally:
            os.close(self._fd)
