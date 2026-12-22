#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/dxf_thumb_render.py
# DXF -> SVG thumbnail, as a SUBPROCESS. [T1294]
#
# WHY A SUBPROCESS. ezdxf is pure Python, so until now this parse ran INSIDE whoever
# asked for the thumbnail -- on demand that is uvicorn itself. Two consequences the
# other kinds did not have:
#   * NO TIMEOUT WAS POSSIBLE. pdftoppm (30s) and unoconvert (90s) are subprocesses, so
#     subprocess.run(timeout=) covers them. In-process work cannot be interrupted that
#     way (signal.alarm only fires on the main thread, and the endpoint runs in a
#     threadpool), so a pathological drawing could hold one of the two render slots for
#     as long as it liked. Measured on the largest live drawing under the cap: 43.1MB
#     takes 37.4s, which is already longer than the PDF timeout.
#   * ITS MEMORY WAS THE PANEL'S MEMORY. That same drawing peaks at ~420MB; two at once
#     is ~840MB inside the process serving requests.
# Both go away once the parse has its own PID: the caller gets a timeout it can enforce
# and a kill it can survive.
#
# ONE implementation, two callers (router_thumbnail on demand, thumbnail_prewarm in the
# background) -- they used to hold a copy each, which is exactly the drift the parity
# test exists to catch.
#
# Usage: dxf_thumb_render.py <in.dxf> <out.svg>
# Exit: 0 = out.svg written, 3 = the drawing has nothing to draw, 1 = anything else.
import sys

# T2325: a verdict on the FILE (empty modelspace, only hidden layers, empty/cut-off
# upload), not a renderer fault -- the endpoint answers it 422 instead of 500.
EXIT_NO_GEOMETRY = 3


class NoGeometry(Exception):
    pass


def render(src: str, dest: str):
    from ezdxf import recover
    from ezdxf.addons.drawing import RenderContext, Frontend
    from ezdxf.addons.drawing import svg, layout
    doc, _auditor = recover.readfile(src)
    backend = svg.SVGBackend()
    Frontend(RenderContext(doc), backend).draw_layout(doc.modelspace(), finalize=True)
    # Asked before get_string, which dies on this case with a bare ValueError.
    if not backend.player().bbox().has_data:
        raise NoGeometry("DXF has no drawable geometry")
    svg_str = backend.get_string(layout.Page(0, 0))
    if not svg_str or "<svg" not in svg_str:
        raise RuntimeError("DXF produced no drawable output")
    # Same atomic publish both callers used: a reader never sees a partial file, and a
    # killed render leaves no half-written thumbnail behind.
    tmp_out = dest + f".{__import__('os').getpid()}.tmp"
    with open(tmp_out, "w", encoding="utf-8") as f:
        f.write(svg_str)
    __import__('os').replace(tmp_out, dest)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.stderr.write("usage: dxf_thumb_render.py <in.dxf> <out.svg>\n")
        sys.exit(2)
    try:
        render(sys.argv[1], sys.argv[2])
    except NoGeometry as e:
        sys.stderr.write(f"{e}\n")
        sys.exit(EXIT_NO_GEOMETRY)
    except Exception as e:                      # stderr is what the caller reports
        sys.stderr.write(f"{type(e).__name__}: {e}\n")
        sys.exit(1)
