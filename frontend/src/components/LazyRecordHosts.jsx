// SPDX-License-Identifier: AGPL-3.0-or-later
// components/LazyRecordHosts.jsx -- T2647: the record windows and the form window, which
// stand on every page and are empty until somebody opens something. The same props as the
// components themselves, plus `wait` (see lazyHost).
import { lazyHost } from './lazyPart';

export const RecordHostStack = lazyHost(() => import('./RecordHostStack'), 'recordhost',
  ['edablo:open-record', 'edablo:stat-click', 'edablo:chart-drill']);
export const RecordFormHost = lazyHost(() => import('./RecordFormHost'), 'formhost',
  ['edablo:open-record-form']);
