// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Calculator/LazyCalculator.jsx
// T1448: the registry is imported EAGERLY (InterfaceCanvas -> getWidget), so a
// static import here put this widget in the main chunk for every reader, on every
// page, including LIVE where it is still gated as beta. Nine widgets together were
// 146 kB raw (~40 kB gz) of the index chunk.
//
// It also fixes a warning the build printed five times: viewRenderers.js already
// imported five of these through lazyWithReload while registry.js imported them
// statically, so the bundler said the dynamic import "will not move module into
// another chunk" -- the split was written and did nothing.
//
// Suspense lives HERE rather than at the render site, the shape Chart/LazyChart
// established: the canvas renders a registry component like any other.
import { Suspense } from 'react';
import lazyWithReload from '../../utils/lazyWithReload';
import { ViewState } from '../../components/WidgetStates';   // T1491: one empty/loading box, not twenty-two copies

const Inner = lazyWithReload(() => import('./index.jsx'), 'calculator');

export default function LazyCalculator(props) {
  return (
    <Suspense fallback={<ViewState>Loading the calculator…</ViewState>}>
      <Inner {...props} />
    </Suspense>
  );
}
