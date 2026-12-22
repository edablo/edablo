// SPDX-License-Identifier: AGPL-3.0-or-later
// components/table/ExportMenu.jsx — T27 table export dropdown (CSV / XLSX / PDF).
// Sits in the TableToolbar right-icon group. The actual export is server-side
// for every format (see api/baserow.js::exportTableView); this component is just
// the trigger + format picker. Escape + click-outside close (useEscapeKey +
// SmartPortal onClose), matching every other toolbar popover.
import { useState, useRef } from 'react';
import { FileDown, Loader2 } from 'lucide-react';
import SmartPortal from '../SmartPortal';
import useEscapeKey from '../../hooks/useEscapeKey';
import { MenuSurface, MenuItem, MenuLabel } from '../MenuPrimitives';
import { useTranslation } from 'react-i18next';

const FORMATS = [
  { id: 'csv',  label: 'CSV',          desc: 'Comma-separated values' },
  { id: 'xlsx', label: 'Excel (XLSX)', desc: 'Formatted spreadsheet' },
];
// T839: PDF used to be a third entry here, written by a SECOND renderer
// (ReportLab) that only this menu could reach -- so the same table came out
// looking different depending on which button produced it, and every display
// feature had to be implemented twice. It is now its own toolbar action running
// the shared Chromium renderer, with a preview and its own role gate.

export default function ExportMenu({ onExport, busy = false }) {
  const { t: tc } = useTranslation('table');   // T2295: chrome labels
  const [open, setOpen] = useState(false);
  const btnRef = useRef(null);
  useEscapeKey(() => setOpen(false), open);

  const pick = (fmt) => { setOpen(false); onExport?.(fmt); };

  return (
    <div className="relative" ref={btnRef}>
      <button
        onClick={() => { if (!busy) setOpen(p => !p); }}
        disabled={busy}
        // T1819: NOT bare "Export" -- the page header has a PDF button on the same screen, and two
        // controls answering to one word sent a usability probe (T1769 D18) to the wrong one.
        title={tc('chrome.exportData')}
        aria-label={tc('chrome.exportData')}
        className={'p-1.5 rounded-lg transition-colors ' + (
          busy ? 'text-accent cursor-wait'
            : open ? 'bg-accent-bg text-accent'
            : 'text-fg-faint hover:bg-surface-2 hover:text-fg-2')}>
        {busy ? <Loader2 size={14} className="animate-spin" /> : <FileDown size={14} />}
      </button>
      {open && (
        <SmartPortal anchor={btnRef} onClose={() => setOpen(false)}>
          <MenuSurface style={{ minWidth: 168 }}>
            <MenuLabel>Export view</MenuLabel>
            {FORMATS.map(f => (
              <MenuItem key={f.id} onClick={() => pick(f.id)} description={f.desc}>
                {f.label}
              </MenuItem>
            ))}
          </MenuSurface>
        </SmartPortal>
      )}
    </div>
  );
}
