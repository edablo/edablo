#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_thumbnail_sniff_and_cap.py
# Regression for T228: the two ways a thumbnail render could fail on a perfectly good
# source file.
#
# 1) SNIFFING -- an attachment named `.pdf` with mime application/pdf can actually be a
#    DOCX (ZIP container). Routing on the filename sent it to pdftoppm, which died with
#    "Couldn't read xref table" on every run. Two such files are live in the panel.
# 2) SIZE CAP -- `resp.read(cap)` silently truncated oversized sources instead of
#    refusing them. A 44MB DXF read under a 30MB cap parsed to ZERO entities and raised
#    ezdxf's "empty bounding box", which reads like a corrupt drawing but was a corrupt
#    fetch (the drawing itself has 45603 entities).
#
# T799 widened the parity half: the warm job and the endpoint are two implementations of
# one artifact, so TestThumbSpecParity compares the whole kind mapping -- source caps,
# cache extensions, the on-disk path and kind detection -- and trips when the endpoint
# grows a kind prewarm cannot warm. Before that only the DXF cap was compared.
#
# Pure stdlib + pure functions: no DB, no network, no Baserow. Runs anywhere, including
# CI with zero secrets.

import os
import sys
import unittest

_BACKEND = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
_REPO = os.path.join(_BACKEND, "..")
sys.path.insert(0, _BACKEND)
sys.path.insert(0, _REPO)

from backend.scripts.skip_policy import strict  # noqa: E402  (needs _REPO on the path)


def _load_router():
    """router_thumbnail uses package-relative imports, so it only loads as
    `backend.router_thumbnail` and only where FastAPI is installed. Returns None when
    that isn't available (bare CI box) so the shared-behaviour checks self-skip rather
    than failing -- the prewarm-side assertions stay hard everywhere."""
    try:
        import backend.router_thumbnail as rt
        return rt
    except Exception as e:
        # T1343: this is item 4 of the ticket wearing item 6's clothes. The audit
        # filed it as "a test file in the silent-except baseline", i.e. a scope
        # quibble; it is in fact the same defect the rest of this ticket closes --
        # an import failure turned into a value that makes half the checks
        # self-skip. Under a complete environment that can only mean the module is
        # broken, so say so instead of quietly measuring less.
        if strict():
            print("FAIL test_thumbnail_sniff_and_cap: backend.router_thumbnail "
                  "will not import (%s) -- EDABLO_STRICT_IMPORTS=1" % e)
            sys.exit(1)
        return None

PDF_MAGIC = b"%PDF-1.7\n%\xc7\xec\x8f\xa2\n"
ZIP_MAGIC = b"PK\x03\x04\x14\x00\x06\x00\x08\x00"     # OOXML/ODF container
DXF_HEAD = b"  0\r\nSECTION\r\n  2\r\nHEADER\r\n"


class TestSniffKind(unittest.TestCase):
    """thumbnail_prewarm.sniff_kind and router_thumbnail._sniff_kind must agree."""

    def _impls(self):
        import backend.thumbnail_prewarm as thumbnail_prewarm   # KL-184: via the package
        impls = [("prewarm", thumbnail_prewarm.sniff_kind)]
        rt = _load_router()
        if rt is not None:
            impls.append(("router", rt._sniff_kind))
        return impls

    def test_docx_declared_as_pdf_routes_to_office(self):
        """The live bug: .pdf name + application/pdf mime, DOCX bytes inside."""
        for label, fn in self._impls():
            self.assertEqual(fn(ZIP_MAGIC, "pdf"), "office", f"{label}: ZIP declared pdf")

    def test_real_pdf_stays_pdf(self):
        for label, fn in self._impls():
            self.assertEqual(fn(PDF_MAGIC, "pdf"), "pdf", f"{label}: real pdf")

    def test_pdf_declared_as_office_routes_to_pdf(self):
        """Symmetric case: a .docx that is really a PDF."""
        for label, fn in self._impls():
            self.assertEqual(fn(PDF_MAGIC, "office"), "pdf", f"{label}: pdf declared office")

    def test_unrecognised_bytes_keep_declared_kind(self):
        for label, fn in self._impls():
            self.assertEqual(fn(DXF_HEAD, "pdf"), "pdf", f"{label}: unknown keeps declared")
            self.assertEqual(fn(b"", "office"), "office", f"{label}: empty keeps declared")

    def test_other_kinds_are_never_rewritten(self):
        """dxf/image/step must pass through untouched even with confusing magic bytes:
        a DXF is never a ZIP, and rewriting it would break the svg cache extension."""
        for label, fn in self._impls():
            for kind in ("dxf", "image", "step"):
                self.assertEqual(fn(ZIP_MAGIC, kind), kind, f"{label}: {kind} untouched")
                self.assertEqual(fn(PDF_MAGIC, kind), kind, f"{label}: {kind} untouched")


class TestFetchMediaCap(unittest.TestCase):
    """fetch_media must REFUSE oversized sources, never truncate them."""

    def setUp(self):
        import thumbnail_prewarm
        self.mod = thumbnail_prewarm

    def test_disk_leg_refuses_oversized_file(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            name = "big.dxf"
            with open(os.path.join(tmp, name), "wb") as f:
                f.write(b"x" * 5000)
            old = self.mod.MEDIA_DIR
            self.mod.MEDIA_DIR = tmp
            try:
                with self.assertRaises(RuntimeError) as ctx:
                    self.mod.fetch_media(name, max_bytes=1000)
                self.assertIn("too large", str(ctx.exception))
                # under the cap it still returns the bytes
                self.assertEqual(len(self.mod.fetch_media(name, max_bytes=9000)), 5000)
            finally:
                self.mod.MEDIA_DIR = old

    def test_dxf_cap_is_large_enough_for_real_drawings(self):
        """The live 44MB drawing must fit; regression against dropping back to 30MB."""
        self.assertGreaterEqual(self.mod._DXF_MAX_BYTES, 45 * 1024 * 1024)

    def test_dxf_cap_matches_router(self):
        rt = _load_router()
        if rt is None:
            self.skipTest("router_thumbnail not importable (FastAPI absent)")
        self.assertEqual(self.mod._DXF_MAX_BYTES, rt._DXF_MAX_BYTES)

    def test_both_impls_were_exercised_on_vps(self):
        """Guard against the parity checks silently degrading to prewarm-only: where
        FastAPI IS installed (server, dev box) both implementations must have been compared.
        Skips only where the import genuinely can't work."""
        rt = _load_router()
        if rt is None:
            self.skipTest("router_thumbnail not importable (FastAPI absent)")
        self.assertTrue(hasattr(rt, "_sniff_kind"), "router lost _sniff_kind")
        self.assertTrue(hasattr(rt, "_fetch_media"), "router lost _fetch_media")


class TestThumbSpecParity(unittest.TestCase):
    """The warm job and the endpoint must produce the SAME artifact for the same file.

    prewarm is a deliberate SECOND implementation -- it may never boot the app / auth /
    tenant stack -- so parity cannot be had by importing; it has to be asserted. Until
    T799 only the DXF cap was compared, which left the extensions, the other two caps and
    the cache path unguarded. Both sides now keep the mapping as data (SOURCE_CAPS here,
    _THUMB_SPEC there), so the whole thing is checkable. [T799]
    """

    # What prewarm walks. `image` is a cheap on-demand downscale not worth a warm pass
    # and is absent from SOURCE_CAPS on purpose. `step` joined the list in T1294: the
    # "GPU-less server cannot render STEP" premise this test used to enshrine was measured
    # false (Chromium here rasterises through SwiftShader).
    WARMED = ("pdf", "dxf", "office", "step")

    def setUp(self):
        import thumbnail_prewarm
        self.pw = thumbnail_prewarm
        self.rt = _load_router()
        if self.rt is None:
            self.skipTest("router_thumbnail not importable (FastAPI absent)")

    def test_source_caps_match(self):
        """A cap that drifts low truncates a good file into an unparseable fragment --
        the exact T228 failure, just moved into the warm job."""
        for kind in self.WARMED:
            self.assertEqual(self.pw.SOURCE_CAPS[kind], self.rt._THUMB_SPEC[kind][2],
                             f"{kind}: source cap drifted")

    def test_cache_destination_matches(self):
        """Same file -> same path on disk, or the warm job fills a cache the endpoint
        never reads (and every view renders again, silently)."""
        name = "AbCd1234efGh5678_" + "9" * 64 + ".pdf"
        for kind in self.WARMED:
            ext = self.rt._THUMB_SPEC[kind][0]
            self.assertEqual(os.path.basename(self.pw.cache_dest(name, kind)),
                             os.path.basename(self.rt.thumbnail_cache_path(name, ext)),
                             f"{kind}: cache destination drifted")

    def test_no_renderable_kind_is_left_unwarmed(self):
        """Tripwire for the next kind added to the endpoint: without a warm path it
        renders on first view, which is exactly the CPU burst prewarm exists to avoid."""
        expected = set(self.rt._THUMB_SPEC) - {"image"}
        self.assertEqual(expected, set(self.WARMED),
                         "endpoint kinds changed -- teach prewarm about it, or document "
                         "the exclusion here")
        self.assertEqual(set(self.pw.SOURCE_CAPS), set(self.WARMED))

    def test_dxf_timeout_and_renderer_match(self):
        """DXF is now a subprocess on BOTH sides so it can be time-limited (T1294); if
        the two sides disagree on the limit, the same drawing succeeds in the warm job
        and 504s on demand, or the other way round."""
        self.assertEqual(self.pw._DXF_TIMEOUT, self.rt._DXF_TIMEOUT, "DXF timeout drifted")
        self.assertEqual(os.path.basename(self.pw._DXF_RENDERER),
                         os.path.basename(self.rt._DXF_RENDERER),
                         "the two sides render DXF with different scripts")
        self.assertTrue(os.path.exists(self.pw._DXF_RENDERER),
                        f"missing {self.pw._DXF_RENDERER}")

    def test_every_render_path_is_time_limited(self):
        """The reason DXF got a subprocess: an in-process parse cannot be interrupted
        from a threadpool thread, so it was the one path with no time limit at all."""
        import inspect
        src = inspect.getsource(self.rt)
        for kind, needle in (("pdf", "timeout=30"), ("office", "timeout=_OFFICE_TIMEOUT"),
                             ("dxf", "timeout=_DXF_TIMEOUT")):
            self.assertIn(needle, src, f"{kind}: render path lost its timeout")

    def test_step_cap_matches_the_viewer_block(self):
        """The cap is not free-floating: StepView refuses to OPEN a STEP over 20MB
        (BLOCK_BYTES, T116-S11), so warming above that would put a thumbnail on a file
        that cannot be viewed by clicking it. JS cannot be imported here, so the number
        is asserted against the literal the frontend uses -- change one, this fails."""
        viewer_block_bytes = 20 * 1024 * 1024      # StepView.jsx BLOCK_BYTES
        self.assertEqual(self.pw.SOURCE_CAPS["step"], viewer_block_bytes)
        self.assertEqual(self.rt._THUMB_SPEC["step"][2], viewer_block_bytes)

    def test_step_is_never_rendered_inside_a_request(self):
        """The endpoint serves a warmed/captured STEP from cache and returns None when
        it is cold -- a 6-15s occt parse must never happen inside an HTTP request."""
        import inspect
        src = inspect.getsource(self.rt.ensure_thumbnail)
        self.assertIn('kind == "step"', src,
                      "ensure_thumbnail lost its step short-circuit -- a cold STEP would "
                      "now be parsed inside the request")

    def test_kind_detection_agrees_where_both_detect(self):
        """prewarm.thumb_kind knows pdf/dxf/step -- office is enumerated from
        visible_name in its own SQL scan -- but where it answers, it answers the same."""
        for mime, label, want in (("application/pdf", "x.pdf", "pdf"),
                                  ("", "oferta.pdf", "pdf"),
                                  ("image/vnd.dxf", "x", "dxf"),
                                  ("", "rysunek.dxf", "dxf"),
                                  ("application/step", "x", "step"),
                                  ("", "tablica.STEP", "step"),
                                  ("", "korpus.stp", "step")):
            self.assertEqual(self.pw.thumb_kind(mime, label), want, (mime, label))
            self.assertEqual(self.rt._thumb_kind(mime, label), want, (mime, label))


if __name__ == "__main__":
    unittest.main(verbosity=2)
