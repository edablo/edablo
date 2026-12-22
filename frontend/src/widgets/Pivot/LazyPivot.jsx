// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Pivot/LazyPivot.jsx
// T1448: the last of the five INEFFECTIVE_DYNAMIC_IMPORT warnings. viewRenderers
// imported Pivot through lazyWithReload while the registry imported it statically,
// so the dynamic import could not move it out of the main chunk -- the split was
// written and did nothing. The registry's own comment said "plain table, no lazy
// chunk needed", which was true about pivot's WEIGHT and beside the point: the
// static edge is what pinned it, not its size.
import { Suspense } from 'react';
import lazyWithReload from '../../utils/lazyWithReload';
import { ViewState } from '../../components/WidgetStates';   // T1491: one empty/loading box, not twenty-two copies

const Inner = lazyWithReload(() => import('./index.jsx'), 'pivot');

export default function LazyPivot(props) {
  return (
    <Suspense fallback={<ViewState>Loading the pivot…</ViewState>}>
      <Inner {...props} />
    </Suspense>
  );
}
