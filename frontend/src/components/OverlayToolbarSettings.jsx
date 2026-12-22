// SPDX-License-Identifier: AGPL-3.0-or-later
// components/OverlayToolbarSettings.jsx
// Designer-only settings popover for a right-docked overlay toolbar — shared by
// the record-detail modal (RecordLayoutModal) and the StatTile/chart drill panel
// (ListPanel), the two surfaces built on useOverlayWidth. Opened by right-clicking
// the toolbar; toggles which utility icons show + whether non-designers may resize
// the width. "Users can resize width" drives useOverlayWidth.toggleUsersResize;
// the restore-width icon on the bar tracks that same flag, so there is no separate
// restore toggle and no lock icon on the bar. Each row renders only when its
// onChange handler is supplied, so a host shows just its own icons (record detail:
// copy-link + print + PDF; drill panel: print). Persistence lives on the host; this
// component is purely presentational. Escape (useEscapeKey) + click-away (SmartPortal).
//
// T755 S2: the PDF rows are no longer written here. The export settings are the
// SAME block a page view and a section header show (components/PdfSettingsBlock),
// in its dense variant -- which is the whole point of the unification: an option
// added once appears on all three surfaces instead of being copied into three
// inspectors and drifting.
import { Settings2 } from 'lucide-react';
import SmartPortal from './SmartPortal';
import useEscapeKey from '../hooks/useEscapeKey';
import { Toggle } from './widgetConfig/PanelPrimitives';
import PdfSettingsBlock from './PdfSettingsBlock';

function Row({ label, checked, onChange }) {
  return (
    <div className="flex items-center justify-between gap-4 px-3 py-1.5">
      <span className="text-xs text-fg-2">{label}</span>
      <Toggle checked={checked} onChange={onChange} />
    </div>
  );
}

export default function OverlayToolbarSettings({
  anchor, onClose,
  usersCanResize, onUsersResizeChange,
  showLink, onLinkChange,
  // T782: `showPrint` / `onPrintChange` are gone. The printer icon was a second
  // renderer of the same view; the export button now covers both actions, so a
  // toggle for it would gate nothing.
  // Resolved PDF settings (utils/pdfConfig) + a patch handler. Absent on hosts
  // that have no record to export, e.g. the drill panel.
  pdf, onPdfChange,
  pdfTableId = null, pdfRowId = null, pdfNames = null,   // T763: token menu + preview
}) {
  useEscapeKey(onClose, true);
  return (
    <SmartPortal anchor={anchor} placement="bottom-start" onClose={onClose} zIndex={9999}>
      {/* T763: a name template needs room; three toggles used to be all this held */}
      <div style={{ background: 'var(--surface)', border: '1px solid var(--line)', borderRadius: 'calc(8px * var(--radius-factor, 1))', boxShadow: 'var(--shadow-menu)', minWidth: 340, overflow: 'hidden', padding: '4px 0' }}>
        <div className="flex items-center gap-2 px-3 py-1.5 border-b border-line">
          <Settings2 size={14} className="text-fg-muted" />
          <span className="text-xs font-medium text-fg-2">Toolbar</span>
        </div>
        <div className="py-1">
          {onUsersResizeChange && <Row label="Users can resize width" checked={usersCanResize} onChange={onUsersResizeChange} />}
          {onLinkChange  && <Row label="Show copy-link button" checked={showLink}  onChange={onLinkChange} />}
          {onPdfChange && (
            <PdfSettingsBlock value={pdf} scope="record" dense onChange={onPdfChange}
              tableId={pdfTableId} rowId={pdfRowId} names={pdfNames} />
          )}
        </div>
      </div>
    </SmartPortal>
  );
}
