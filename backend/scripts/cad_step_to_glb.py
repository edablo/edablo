#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/cad_step_to_glb.py -- STEP -> GLB with OpenCascade (OCP). [T2321]
#
#   cad_step_to_glb.py <in.step> <out.glb> <linear_deflection_mm> <angular_deflection_rad>
#
# The first half of the server-side 3D derivative: the panel's viewer tessellates a STEP
# in the browser (occt wasm) and refuses anything over 20 MB, because a 148 MB assembly
# took ~20 min and 2.3 GB of tab heap. Here the same kernel runs natively, in parallel,
# under a memory ceiling the caller sets (see cad_convert_worker.py and its systemd unit).
# The second half is `gltfpack -cc -kn -noq`, run by the caller on this script's output.
#
# NOT IMPORTED BY THE PANEL. OCP lives outside the shared site-packages
# (backend/scripts/edablo-cad-setup); the caller runs this file as a subprocess with
# PYTHONPATH pointed at that directory. An import error here is therefore a clear exit
# code of this process, never a panel that fails to boot.
#
# OUTPUT: one JSON object per line on stdout, flushed -- {"stage": ..., "t": seconds}.
# The caller copies the stage into the job state, which is what the viewer shows while a
# user waits ("Preparing 3D preview -- meshing"). The last line is {"ok": true, ...}.
#
# COLOURS ARE DROPPED ON PURPOSE (SetColorMode(False)): the viewer applies its own
# material to every mesh format, and reading colours costs time on a large assembly.
# NAMES ARE KEPT (node = product or instance name), the hierarchy stays as written.
import json
import os
import sys
import time


MAX_CORES = 4


def say(**kw):
    sys.stdout.write(json.dumps(kw) + "\n")
    sys.stdout.flush()


def main():
    if len(sys.argv) != 5:
        sys.stderr.write(__doc__ or "usage: cad_step_to_glb.py in.step out.glb lin_mm ang_rad\n")
        return 2
    src, dest = sys.argv[1], sys.argv[2]
    lin, ang = float(sys.argv[3]), float(sys.argv[4])
    # T2404: a deflection near zero asks the mesher for a triangle per atom; NaN and a
    # negative value are not deflections at all. The real values (cad_derivative) are
    # 0.05-1 mm and ~0.2-0.5 rad, so these bounds are 10-50x wider than anything used.
    if not (0.005 <= lin <= 50.0) or not (0.01 <= ang <= 1.5):
        sys.stderr.write("deflection out of range: linear %r mm (0.005-50), angular %r rad (0.01-1.5)\n" % (lin, ang))
        return 2
    # T2404: the mesher starts one thread per core it can see (parallel=True below).
    # Pinning this process to at most 4 cores BEFORE OCP loads keeps one conversion from
    # taking the whole machine away from the panel. Not available everywhere: then no cap.
    try:
        os.sched_setaffinity(0, set(sorted(os.sched_getaffinity(0))[:MAX_CORES]))
    except (AttributeError, OSError):
        pass   # silent-ok: no affinity on this platform; the mesher then uses what the OS gives

    from OCP.STEPCAFControl import STEPCAFControl_Reader
    from OCP.TDocStd import TDocStd_Document
    from OCP.TCollection import TCollection_ExtendedString, TCollection_AsciiString
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.RWGltf import RWGltf_CafWriter
    from OCP.RWMesh import RWMesh_NameFormat, RWMesh_CoordinateSystem
    from OCP.Message import Message_ProgressRange
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.TColStd import TColStd_IndexedDataMapOfStringString

    t0 = time.time()
    el = lambda: round(time.time() - t0, 1)   # noqa: E731

    say(stage="reading", t=0)
    doc = TDocStd_Document(TCollection_ExtendedString("BinXCAF"))
    reader = STEPCAFControl_Reader()
    reader.SetNameMode(True)
    reader.SetColorMode(False)
    reader.SetLayerMode(False)
    reader.SetPropsMode(False)
    if reader.ReadFile(src) != IFSelect_RetDone:
        sys.stderr.write("OpenCascade could not read this STEP file\n")
        return 3
    say(stage="transferring", t=el())
    if not reader.Transfer(doc):
        sys.stderr.write("OpenCascade could not transfer the STEP entities\n")
        return 3

    # Mesh the SHARED shapes once: OneShape() holds the same TShape objects the XCAF
    # document references, so an instance used 400 times (a bolt) is tessellated once.
    say(stage="meshing", t=el())
    shape = reader.Reader().OneShape()
    if shape.IsNull():
        sys.stderr.write("This STEP file contains no shapes\n")
        return 4
    BRepMesh_IncrementalMesh(shape, lin, False, ang, True)   # relative=False, parallel=True

    say(stage="writing", t=el())
    writer = RWGltf_CafWriter(TCollection_AsciiString(dest), True)   # True = binary (.glb)
    writer.SetNodeNameFormat(RWMesh_NameFormat.RWMesh_NameFormat_ProductOrInstance)
    writer.SetMeshNameFormat(RWMesh_NameFormat.RWMesh_NameFormat_Product)
    # KEEP MILLIMETRES AND Z-UP. Left alone, the writer follows the glTF convention and
    # rescales to METRES and rotates to Y-up -- and the viewer would then report a
    # 1200 mm frame as "1.2 mm" and put Top where Front is, because it labels whatever
    # numbers it is given as mm, in the orientation the occt path gives for small STEPs.
    # Found by comparing mesh vertices with the B-rep (2026-12-04): not one vertex matched
    # until both conversions were switched off. Same unit in and out = no scaling.
    conv = writer.ChangeCoordinateSystemConverter()
    conv.SetInputLengthUnit(0.001)
    conv.SetOutputLengthUnit(0.001)
    conv.SetInputCoordinateSystem(RWMesh_CoordinateSystem.RWMesh_CoordinateSystem_Zup)
    conv.SetOutputCoordinateSystem(RWMesh_CoordinateSystem.RWMesh_CoordinateSystem_Zup)
    if not writer.Perform(doc, TColStd_IndexedDataMapOfStringString(), Message_ProgressRange()):
        sys.stderr.write("OpenCascade could not write the GLB\n")
        return 5
    say(ok=True, t=el(), deflection=lin, angle=ang)
    return 0


if __name__ == "__main__":
    sys.exit(main())
