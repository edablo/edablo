// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/recordWidgets/FieldInfoTip.jsx
// T2043: the small (i) button + click-popover a record field shows for its LABEL
// in tooltip mode and for its DESCRIPTION in tooltip mode. One component so the
// two cannot drift -- until T2043 the label had a hand-written copy inside
// FieldWidget and the description had no tooltip at all (the designer offered
// the mode, the runtime dropped the text without a trace).
//
// The popover goes through SmartPortal rather than `absolute` inside the field:
// the field container is overflow-hidden (it measures its own content height),
// so an in-place popover was clipped to the field box -- a two-line description
// in a one-row field showed a sliver. SmartPortal also owns click-away (capture
// phase, so a click on the OTHER (i) of the same field closes this one) and
// Escape, which keeps rule 16 (Escape AND click-away) without a local copy.
//
// z-30 on the wrapper: the button must out-rank the WidgetWrapper drag handle
// (z-20) so it stays clickable in the designer; pointer/mouse-down are stopped
// so pressing it never starts a widget drag.
import { useState, useRef } from 'react';
import { Info } from 'lucide-react';
import SmartPortal from '../../components/SmartPortal';

export default function FieldInfoTip({ label, popClassName = '', children }) {
  const [open, setOpen] = useState(false);
  const btnRef = useRef(null);
  return (
    <div className="relative shrink-0" style={{ zIndex: 30 }}>
      <button
        ref={btnRef}
        type="button"
        data-tap=""
        onPointerDown={e => e.stopPropagation()}
        onMouseDown={e => e.stopPropagation()}
        onClick={e => { e.stopPropagation(); setOpen(v => !v); }}
        className="flex items-center justify-center w-4 h-4 rounded-full text-fg-faint hover:text-accent hover:bg-accent-bg transition-colors"
        aria-label={label}
        aria-expanded={open}
      >
        <Info size={14} />
      </button>
      {open && (
        <SmartPortal anchor={btnRef} placement="bottom-start" onClose={() => setOpen(false)}>
          {/* whitespace-pre-wrap: InlineMd runs with breaks:false (T269), so this is
              the ONLY thing that keeps typed newlines -- parity with WidgetHeader. */}
          <div className={`w-max min-w-[13rem] max-w-overlay break-words whitespace-pre-wrap bg-popover border border-line shadow-menu rounded-xl p-3 text-left text-xs text-fg-2 leading-relaxed ${popClassName}`}>
            {children}
          </div>
        </SmartPortal>
      )}
    </div>
  );
}
