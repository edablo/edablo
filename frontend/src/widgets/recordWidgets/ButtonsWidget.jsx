// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/recordWidgets/ButtonsWidget.jsx
// Record-bound action-buttons widget for the Record-detail layout engine (E1, S6).
//
// MAX REUSE: delegates the button strip to components/RecordButtonStrip (E2x),
// which runs the same useActions -> /api/actions/run pipeline the table header /
// record drawer use. The server re-reads the defs from record_layouts/{tableId}
// .json (tenant-guarded), enforces the role gate and dispatches -- the client is
// never trusted with the action internals (url / webhook).
//
// NOTE (E2x): the standalone "Action buttons" picker entry was removed; buttons
// then lived per-block on SectionHeader / Text and this renderer stayed for
// orphaned blocks. T1328 (the maintainer, 2026-09-02) offers it again as "Buttons":
// Text keeps its optional strip, and a strip on its own is a widget beside it.
//
// Props (engine-supplied): config, record, tableId, rowId, layoutId,
// recordWidgetId (the grid key of this widget within the layout).

import RecordButtonStrip from '../../components/RecordButtonStrip';
import { useGrowToContent } from './useGrowToContent';   // T2396
import { isButtonHidden } from '../../utils/buttonVisibility';
import { useTranslation } from 'react-i18next';   // T1447

// T916: reads the shared rule instead of restating it. The strip below decides
// which of these render inline and which go behind the overflow chevron.
function hasVisible(buttons) {
  return (Array.isArray(buttons) ? buttons : [])
    .some(b => b && typeof b === 'object' && !isButtonHidden(b));
}

export default function ButtonsWidget({ config = {}, record, tableId, rowId, layoutId = null, recordWidgetId = null, onAutoHeight = null, gridH = null }) {
  const { t } = useTranslation('common');   // T1447
  const growRef = useGrowToContent(onAutoHeight, gridH);
  const buttons = Array.isArray(config.buttons) ? config.buttons : [];
  if (!hasVisible(buttons)) {
    return <div className="h-full flex items-center px-2 text-xs text-fg-faint italic">{t('recordButtons.none')}</div>;
  }
  return (
    <div className="h-full overflow-auto">
     <div ref={growRef} className="flex flex-wrap items-start content-start gap-1.5 px-2 py-1">
      <RecordButtonStrip
        buttons={buttons}
        record={record}
        tableId={tableId}
        rowId={rowId}
        layoutId={layoutId}
        recordWidgetId={recordWidgetId}
        barLayout={config}
      />
     </div>
    </div>
  );
}
