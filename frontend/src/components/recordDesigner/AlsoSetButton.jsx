// SPDX-License-Identifier: AGPL-3.0-or-later
// components/recordDesigner/AlsoSetButton.jsx -- T2602: the form footer's entry to
// "Also set in linked records". The number says that a submit changes more than the
// new record, so the setting is never a hidden one.
import { useRef, useState } from 'react';
import { Link2 } from 'lucide-react';
import SmartPortal from '../SmartPortal';
import AlsoSetFields from '../widgetConfig/AlsoSetFields';
import { alsoSetCount } from '../../utils/alsoSet';

export default function AlsoSetButton({ value, onChange, tableId }) {
  const [open, setOpen] = useState(false);
  const ref = useRef(null);
  const count = alsoSetCount(value);
  return (
    <div className="relative shrink-0" ref={ref}>
      <button type="button" onClick={() => setOpen((o) => !o)}
        title="On submit, also set fields in the records this form links to"
        className={'inline-flex items-center gap-1.5 px-3 py-1.5 text-xs rounded-lg hover:bg-surface-2 ' + (count ? 'text-accent' : 'text-fg-muted')}>
        <Link2 size={14} /> Linked records{count ? ` (${count})` : ''}
      </button>
      {open && (
        <SmartPortal anchor={ref} onClose={() => setOpen(false)}>
          <div className="bg-popover rounded-xl shadow-menu border border-line p-3 w-96 max-h-96 overflow-y-auto">
            <AlsoSetFields value={value} onChange={onChange} tableId={tableId} />
          </div>
        </SmartPortal>
      )}
    </div>
  );
}
