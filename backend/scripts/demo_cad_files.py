#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/demo_cad_files.py -- T2350: fictional CAD files for the demo tenant.

The CAD viewer needs a real STEP and a real DXF to open, and a demo tenant must
not carry anybody's drawings. Both files are WRITTEN here, byte for byte the same
every run (no timestamps, no library): a mounting bracket as an ISO 10303-21
solid (a polygon extruded along Z, planar faces only) and its flat drawing with
dimensions as an R12 DXF. Standard library only.

  python3 backend/scripts/demo_cad_files.py <dir>     writes both, to look at
"""
import math
import os
import sys

# The bracket's side profile in mm, counter-clockwise: an L with two ribs' worth of chamfer.
PROFILE = [(0, 0), (120, 0), (120, 12), (40, 12), (12, 40), (12, 90), (0, 90)]
DEPTH = 60


class _Step:
    def __init__(self):
        self.lines = []

    def add(self, body):
        self.lines.append(body)
        return "#%d" % len(self.lines)


def _f(v):
    s = "%.6f" % float(v)
    s = s.rstrip("0")
    return "0." if s in ("-0.", "0.") else s


def bracket_step(name="BRACKET-FB-120", profile=None, depth=DEPTH):
    pts = list(profile or PROFILE)
    n = len(pts)
    st = _Step()
    a = st.add

    def point(p):
        return a("CARTESIAN_POINT('',(%s))" % ",".join(_f(c) for c in p))

    def direction(d):
        ln = math.sqrt(sum(c * c for c in d))
        return a("DIRECTION('',(%s))" % ",".join(_f(c / ln) for c in d))

    def axis2(o, z, x):
        return a("AXIS2_PLACEMENT_3D('',%s,%s,%s)" % (point(o), direction(z), direction(x)))

    low = [(x, y, 0) for x, y in pts]
    top = [(x, y, depth) for x, y in pts]
    vtx = {}
    for p in low + top:
        vtx[p] = a("VERTEX_POINT('',%s)" % point(p))
    edges = {}

    def edge(p, q):
        """The oriented edge p -> q; the underlying curve is shared by both faces."""
        if (p, q) in edges:
            return a("ORIENTED_EDGE('',*,*,%s,.T.)" % edges[(p, q)])
        if (q, p) in edges:
            return a("ORIENTED_EDGE('',*,*,%s,.F.)" % edges[(q, p)])
        d = tuple(q[i] - p[i] for i in range(3))
        vec = a("VECTOR('',%s,1.)" % direction(d))
        line = a("LINE('',%s,%s)" % (point(p), vec))
        edges[(p, q)] = a("EDGE_CURVE('',%s,%s,%s,.T.)" % (vtx[p], vtx[q], line))
        return a("ORIENTED_EDGE('',*,*,%s,.T.)" % edges[(p, q)])

    def face(loop, normal):
        oe = [edge(loop[i], loop[(i + 1) % len(loop)]) for i in range(len(loop))]
        el = a("EDGE_LOOP('',(%s))" % ",".join(oe))
        fb = a("FACE_OUTER_BOUND('',%s,.T.)" % el)
        xdir = tuple(loop[1][i] - loop[0][i] for i in range(3))
        pl = a("PLANE('',%s)" % axis2(loop[0], normal, xdir))
        return a("ADVANCED_FACE('',(%s),%s,.T.)" % (fb, pl))

    faces = [face(list(reversed(low)), (0, 0, -1)), face(top, (0, 0, 1))]
    for i in range(n):
        j = (i + 1) % n
        dx, dy = pts[j][0] - pts[i][0], pts[j][1] - pts[i][1]
        faces.append(face([low[i], low[j], top[j], top[i]], (dy, -dx, 0)))
    shell = a("CLOSED_SHELL('',(%s))" % ",".join(faces))
    solid = a("MANIFOLD_SOLID_BREP('%s',%s)" % (name, shell))
    origin = axis2((0, 0, 0), (0, 0, 1), (1, 0, 0))
    mm = a("(LENGTH_UNIT() NAMED_UNIT(*) SI_UNIT(.MILLI.,.METRE.))")
    rad = a("(NAMED_UNIT(*) PLANE_ANGLE_UNIT() SI_UNIT($,.RADIAN.))")
    sr = a("(NAMED_UNIT(*) SI_UNIT($,.STERADIAN.) SOLID_ANGLE_UNIT())")
    unc = a("UNCERTAINTY_MEASURE_WITH_UNIT(LENGTH_MEASURE(1.E-05),%s,"
            "'distance_accuracy_value','')" % mm)
    ctx = a("(GEOMETRIC_REPRESENTATION_CONTEXT(3) GLOBAL_UNCERTAINTY_ASSIGNED_CONTEXT((%s)) "
            "GLOBAL_UNIT_ASSIGNED_CONTEXT((%s,%s,%s)) REPRESENTATION_CONTEXT('',''))" % (unc, mm, rad, sr))
    rep = a("ADVANCED_BREP_SHAPE_REPRESENTATION('',(%s,%s),%s)" % (origin, solid, ctx))
    app = a("APPLICATION_CONTEXT('automotive design')")
    a("APPLICATION_PROTOCOL_DEFINITION('international standard','automotive_design',2000,%s)" % app)
    pc = a("PRODUCT_CONTEXT('',%s,'mechanical')" % app)
    prod = a("PRODUCT('%s','%s','',(%s))" % (name, name, pc))
    pdf = a("PRODUCT_DEFINITION_FORMATION('','',%s)" % prod)
    pdc = a("PRODUCT_DEFINITION_CONTEXT('part definition',%s,'design')" % app)
    pd = a("PRODUCT_DEFINITION('design','',%s,%s)" % (pdf, pdc))
    pds = a("PRODUCT_DEFINITION_SHAPE('','',%s)" % pd)
    a("SHAPE_DEFINITION_REPRESENTATION(%s,%s)" % (pds, rep))
    head = ("ISO-10303-21;\nHEADER;\nFILE_DESCRIPTION(('demo part'),'2;1');\n"
            "FILE_NAME('%s.step','2026-01-01T00:00:00',(''),(''),'','','');\n"
            "FILE_SCHEMA(('AUTOMOTIVE_DESIGN { 1 0 10303 214 1 1 1 1 }'));\nENDSEC;\nDATA;\n" % name)
    body = "".join("#%d=%s;\n" % (i + 1, ln) for i, ln in enumerate(st.lines))
    return (head + body + "ENDSEC;\nEND-ISO-10303-21;\n").encode("ascii")


def bracket_dxf(profile=None):
    """The side view with four holes in the flange view, dimension lines and a title."""
    pts = list(profile or PROFILE)
    out = []

    def g(*pairs):
        for code, val in pairs:
            out.append("%s\n%s" % (code, val))

    def line(p, q, layer="CONTOUR"):
        g((0, "LINE"), (8, layer), (10, p[0]), (20, p[1]), (30, 0),
          (11, q[0]), (21, q[1]), (31, 0))

    def text(p, h, s, layer="DIM"):
        g((0, "TEXT"), (8, layer), (10, p[0]), (20, p[1]), (30, 0), (40, h), (1, s))

    g((0, "SECTION"), (2, "HEADER"), (9, "$ACADVER"), (1, "AC1009"), (0, "ENDSEC"))
    g((0, "SECTION"), (2, "TABLES"), (0, "TABLE"), (2, "LAYER"), (70, 3))
    for name, colour in (("CONTOUR", 7), ("DIM", 4), ("TITLE", 2)):
        g((0, "LAYER"), (2, name), (70, 0), (62, colour), (6, "CONTINUOUS"))
    g((0, "ENDTAB"), (0, "ENDSEC"))
    g((0, "SECTION"), (2, "ENTITIES"))
    for i, p in enumerate(pts):
        line(p, pts[(i + 1) % len(pts)])
    ox = 170                                             # the flange, seen from above
    flange = [(ox, 0), (ox + 120, 0), (ox + 120, DEPTH), (ox, DEPTH)]
    for i, p in enumerate(flange):
        line(p, flange[(i + 1) % 4])
    line((ox + 12, 0), (ox + 12, DEPTH))
    for cx, cy in ((ox + 60, 15), (ox + 60, 45), (ox + 100, 15), (ox + 100, 45)):
        g((0, "CIRCLE"), (8, "CONTOUR"), (10, cx), (20, cy), (30, 0), (40, 5.5))
    for p, q in (((0, -14), (120, -14)), ((0, 0), (0, -18)), ((120, 0), (120, -18)),
                 ((-14, 0), (-14, 90)), ((0, 0), (-18, 0)), ((0, 90), (-18, 90)),
                 ((ox, -14), (ox + 120, -14)), ((ox, 0), (ox, -18)), ((ox + 120, 0), (ox + 120, -18))):
        line(p, q, "DIM")
    text((52, -12), 6, "120")
    text((-34, 42), 6, "90")
    text((ox + 52, -12), 6, "120")
    text((ox + 20, DEPTH + 8), 6, "4 x D11")
    text((0, -44), 8, "BRACKET FB-120   S355   t=12   1:1", "TITLE")
    g((0, "ENDSEC"), (0, "EOF"))
    return ("\n".join(out) + "\n").encode("ascii")


if __name__ == "__main__":
    where = sys.argv[1] if len(sys.argv) > 1 else "."
    for fn, data in (("bracket-fb-120.step", bracket_step()), ("bracket-fb-120.dxf", bracket_dxf())):
        with open(os.path.join(where, fn), "wb") as fh:
            fh.write(data)
        print(os.path.join(where, fn), len(data), "bytes")
