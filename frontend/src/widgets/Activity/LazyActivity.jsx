// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Activity/LazyActivity.jsx — T1537.
// Same reason as the nine widgets in T1448: registry.js is imported EAGERLY by
// InterfaceCanvas, so a static import here would put this widget in the main
// chunk for every reader on every page, including LIVE where it is still beta.
import { Suspense } from 'react';
import lazyWithReload from '../../utils/lazyWithReload';
import { ViewState } from '../../components/WidgetStates';

const Inner = lazyWithReload(() => import('./index.jsx'), 'activity');

export default function LazyActivity(props) {
  return (
    <Suspense fallback={<ViewState>Loading the activity…</ViewState>}>
      <Inner {...props} />
    </Suspense>
  );
}
