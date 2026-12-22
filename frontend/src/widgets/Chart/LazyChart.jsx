// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Chart/LazyChart.jsx
// T80 S2: standalone Chart widget entry point.
// The widget registry is imported EAGERLY (InterfaceCanvas -> getWidget), so
// importing the recharts-heavy Chart directly here would pull recharts (the
// app's single heaviest dependency) into the initial bundle. Keep it in its own
// async chunk by lazy-loading, wrapped in a local <Suspense> so the canvas can
// render the registry component like any other widget -- no Suspense boundary
// at the render site (mirrors the old ViewRouter wrap when Chart was a view).
import { Suspense } from 'react';
import lazyWithReload from '../../utils/lazyWithReload';
import { ViewState } from '../../components/WidgetStates';   // T1491: one empty/loading box, not twenty-two copies

// T1138: lazyWithReload rather than React.lazy -- see that file. A deploy removes the
// hashed chunk this import resolves to, so an already-open tab must be recovered
// rather than left on a crash with no application frames in its stack.
const ChartInner = lazyWithReload(() => import('./index.jsx'), 'chart');

export default function LazyChart(props) {
  return (
    <Suspense fallback={<ViewState>Loading chart…</ViewState>}>
      <ChartInner {...props} />
    </Suspense>
  );
}
