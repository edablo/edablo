#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_dxf_thumb_no_geometry.py
# Regression for T2325 (glitchtip:359): a DXF with nothing to draw is a property of the
# ATTACHMENT, so the thumbnail answers 422 (not reported to the error tracker), while
# every other renderer failure keeps answering 500.
# T2599 (glitchtip:449): a structurally broken DXF is the same kind of verdict.
#
# No DB, no network: the media fetch is replaced and the cache lives in a temp dir.

import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

_REPO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
sys.path.insert(0, _REPO)

from backend.scripts.skip_policy import skip_import  # noqa: E402

try:
    import ezdxf
    from fastapi import HTTPException
    import backend.router_thumbnail as rt
except Exception as e:
    skip_import("test_dxf_thumb_no_geometry", e)


def _dxf(build=None) -> bytes:
    doc = ezdxf.new()
    if build:
        build(doc)
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "x.dxf")
        doc.saveas(path)
        with open(path, "rb") as f:
            return f.read()


def _hidden_line(doc):
    doc.layers.add("off").off()
    doc.modelspace().add_line((0, 0), (1, 1), dxfattribs={"layer": "off"})


EMPTY = _dxf()
HIDDEN = _dxf(_hidden_line)
LINE = _dxf(lambda d: d.modelspace().add_line((0, 0), (10, 10)))
GARBAGE = b"not a dxf at all\n" * 5


def _mtext_without_subclass() -> bytes:
    """The file of glitchtip:449: an MTEXT without its AcDbMText subclass marker."""
    good = _dxf(lambda d: d.modelspace().add_mtext("x", dxfattribs={"insert": (0, 0)}))
    eol = b"\r\n" if b"\r\n" in good else b"\n"
    marker = b"100" + eol + b"AcDbMText" + eol
    assert good.count(marker) == 1, "the fixture did not break what it meant to break"
    return good.replace(marker, b"")


BROKEN = _mtext_without_subclass()


def _broken_ezdxf(tmp: str):
    """PYTHONPATH under which the renderer cannot import ezdxf: a fault of the machine."""
    pkg = os.path.join(tmp, "ezdxf")
    os.mkdir(pkg)
    with open(os.path.join(pkg, "__init__.py"), "w") as f:
        f.write("raise MemoryError('simulated renderer fault')\n")
    return mock.patch.dict(os.environ, {"PYTHONPATH": tmp})


class TestRendererExitCode(unittest.TestCase):
    def _run(self, data: bytes):
        with tempfile.TemporaryDirectory() as tmp:
            src, dest = os.path.join(tmp, "in.dxf"), os.path.join(tmp, "out.svg")
            with open(src, "wb") as f:
                f.write(data)
            proc = subprocess.run([sys.executable, rt._DXF_RENDERER, src, dest],
                                  capture_output=True, timeout=60)
            return proc.returncode, os.path.exists(dest)

    def test_nothing_to_draw_has_its_own_code(self):
        for label, data in (("empty", EMPTY), ("hidden layer", HIDDEN)):
            self.assertEqual(self._run(data), (3, False), label)

    def test_drawing_renders(self):
        self.assertEqual(self._run(LINE), (0, True))

    def test_broken_file_has_its_own_code(self):
        for label, data in (("mtext", BROKEN), ("not a dxf", GARBAGE)):
            self.assertEqual(self._run(data), (4, False), label)

    def test_renderer_fault_keeps_the_generic_code(self):
        with tempfile.TemporaryDirectory() as tmp, _broken_ezdxf(tmp):
            self.assertEqual(self._run(LINE), (1, False))


class TestEndpointStatus(unittest.TestCase):
    def _ensure(self, data: bytes):
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(rt, "_CACHE", tmp), \
                mock.patch.object(rt, "_fetch_media", lambda name, cap: data):
            rt._FAILED.clear()        # T2672: one name here, another drawing each time
            res = rt.ensure_thumbnail("t2325.dxf", "image/vnd.dxf")
            with open(res[0], "rb") as f:
                return res[1], f.read()

    def _status(self, data: bytes) -> int:
        with self.assertRaises(HTTPException) as ctx:
            self._ensure(data)
        return ctx.exception.status_code

    def test_empty_drawing_is_422(self):
        self.assertEqual(self._status(EMPTY), 422)
        self.assertEqual(self._status(HIDDEN), 422)

    def test_broken_file_is_422(self):
        self.assertEqual(self._status(BROKEN), 422)
        self.assertEqual(self._status(GARBAGE), 422)

    def test_renderer_fault_stays_500(self):
        with tempfile.TemporaryDirectory() as tmp, _broken_ezdxf(tmp):
            self.assertEqual(self._status(LINE), 500)

    def test_prewarm_names_the_same_verdict(self):
        import backend.thumbnail_prewarm as pw
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(RuntimeError, "damaged"):
                pw.render_dxf(BROKEN, os.path.join(tmp, "out.svg"))

    def test_drawing_is_served_as_svg(self):
        media, body = self._ensure(LINE)
        self.assertEqual(media, "image/svg+xml")
        self.assertIn(b"<svg", body)


if __name__ == "__main__":
    unittest.main(verbosity=2)
