// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/CadViewer/LazyCadViewer.jsx
// T116-S0: standalone entry point for the CAD viewer. three.js + the CAD stack are
// several MB, so this defers them into their own async chunk (manualChunks 'vendor-cad'
// in vite.config.js — mirrors the LazyChart pattern for recharts). Nothing here lands
// in the main bundle: the chunk is only fetched when a user actually opens a CAD
// attachment in FilePreviewModal.
// T116-S2: dispatch by extension — DXF (2D) → DxfView, STEP (3D) → StepView. StepView
// additionally pulls the occt-import-js WASM worker, but only once a .step/.stp is
// opened, so DXF-only sessions never fetch it.

import { Suspense } from 'react';
import lazyWithReload from '../../utils/lazyWithReload';

// T1138: lazyWithReload rather than React.lazy -- a deploy deletes these chunks out
// from under a tab that is still holding the previous build's filenames.
const DxfViewInner = lazyWithReload(() => import('./DxfView.jsx'), 'cad-dxf');
const StepViewInner = lazyWithReload(() => import('./StepView.jsx'), 'cad-step');

// T116-S12/S13: STL/OBJ/PLY/FBX/3MF/DAE/GLTF/GLB route here too (StepView handles all
// plain mesh formats via three's own loaders, no occt needed) — DXF stays the only
// thing DxfView renders.
const uses3DViewer = (name) => {
  const ext = (name || '').split('.').pop().toLowerCase();
  return ['step', 'stp', 'stl', 'obj', 'ply', 'fbx', '3mf', 'dae', 'gltf', 'glb'].includes(ext);
};

export default function LazyCadViewer(props) {
  const Inner = uses3DViewer(props.name) ? StepViewInner : DxfViewInner;
  return (
    <Suspense fallback={
      <div style={{
        width: '100%', height: '100%', display: 'flex', alignItems: 'center',
        justifyContent: 'center', background: '#0d1117', borderRadius: 'calc(8px * var(--radius-factor, 1))',
        fontSize: 13, color: '#9ca3af',
      }}>
        Loading CAD viewer…
      </div>
    }>
      <Inner {...props} />
    </Suspense>
  );
}
