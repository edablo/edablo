// SPDX-License-Identifier: AGPL-3.0-or-later
// components/RecordSummaryBar.jsx
// Live-mode renderer for the always-visible record header canvas.
// Positioned above SectionNav in RecordLayoutModal (shrink-0, never scrolls).
//
// Uses the same FieldWidget renderers + react-grid-layout as RecordLayoutEngine
// but bound to a SEPARATE mini-grid: layout.headerGrid + layout.headerWidgets.
// Height adapts to the tallest row of widgets (ROW_HEIGHT * maxRow) as a FLOOR;
// auto-height widgets may push it further (T258 — landed as "T256" in commit
// 54a4c18d, renumbered after a parallel session claimed that id).
//
// Designer mode is handled entirely by RecordLayoutDesigner (its own header
// canvas with InsertZones above the SectionNav). This component is live only.

import { useMemo, useCallback } from 'react';
import { ROW_HEIGHT, MARGIN } from '../constants';
import InterfaceCanvas from './InterfaceCanvas';
import { RECORD_WIDGET_RENDERERS } from '../widgets/recordWidgets/registry';
import { EMPTY_LIST, EMPTY_OBJECT } from '../utils/stableEmpty';   // T1557 / KL-698: a literal default mints a new value per render

export default function RecordSummaryBar({
  headerGrid    = EMPTY_LIST,
  headerWidgets = EMPTY_OBJECT,
  record        = null,
  schemaMap     = EMPTY_OBJECT,
  tableId,
  rowId,
  layoutId,
}) {
  const flatLayout = useMemo(() =>
    (headerGrid ?? []).map(g => ({
      id:     g.i,
      type:   (headerWidgets ?? {})[g.i]?.type   ?? '',
      config: (headerWidgets ?? {})[g.i]?.config ?? {},
      x: g.x ?? 0, y: g.y ?? 0, w: g.w ?? 6, h: g.h ?? 2,
    })),
    [headerGrid, headerWidgets]
  );

  const maxRow = useMemo(() =>
    flatLayout.length
      ? Math.max(...flatLayout.map(w => w.y + w.h))
      : 0,
    [flatLayout]
  );
  // Floor for the canvas = rows * row-height + (rows+1) * vertical-margin, i.e.
  // the stored geometry plus the historical bit of breathing room. T258: this is
  // a MIN, not a fixed height — InterfaceCanvas computes its own minHeight from
  // the COMPACTED layout (grid h inflated by any auto-height report), so the bar
  // has to be free to grow past the stored rows. Pinning `height` here clipped
  // exactly that overflow, since the wrapper in RecordDetailBody is overflow-hidden.
  const canvasMinH = maxRow * ROW_HEIGHT + (maxRow + 1) * MARGIN[1];

  // T258: `ctx` (second arg from InterfaceCanvas) carries setHeightOverride —
  // the SAME auto-height channel RecordLayoutEngine (live body) and
  // RecordLayoutDesigner (header canvas in design mode) already wire up. Without
  // it, an auto-height field in the header (Attachment / long text / chip-wrap /
  // select-list, all `auto` by default) rendered at its stored grid h and got
  // clipped in live while looking correct in the designer.
  const renderWidget = useCallback((widget, ctx) => {
    const Renderer = RECORD_WIDGET_RENDERERS[widget.type];
    if (!Renderer) return null;
    return (
      <Renderer
        config={widget.config ?? {}}
        record={record}
        schemaMap={schemaMap}
        tableId={tableId}
        rowId={rowId}
        layoutId={layoutId}
        recordWidgetId={widget.id}
        editing={false}
        flashed={false}
        noScroll
        lmb={null}
        draft={{}}
        onFieldChange={() => {}}
        onHostFieldSet={() => {}}
        onCommitField={() => {}}
        onAutoHeight={ctx?.setHeightOverride}
      />
    );
  }, [record, schemaMap, tableId, rowId, layoutId]);

  // Empty header: still occupy the flex-1 area so the X button stays right-aligned.
  if (!flatLayout.length) return <div className="flex-1" />;

  return (
    <div
      className="flex-1 min-w-0 overflow-x-hidden"
      style={{ minHeight: canvasMinH }}
    >
      <InterfaceCanvas
        view={{ layout: flatLayout }}
        editMode={false}
        renderWidget={renderWidget}
        bareWidgets
        bottomPad={0}
        topPad={0}
      />
    </div>
  );
}
