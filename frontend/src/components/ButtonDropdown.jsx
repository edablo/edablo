// SPDX-License-Identifier: AGPL-3.0-or-later
// components/ButtonDropdown.jsx
// Overflow dropdown for action buttons with visibility='dropdown'. Extracted
// from widgets/Table/index.jsx (E7 S2) so every strip that paints buttons opens
// the SAME menu: the page-widget header (WidgetActionButtons) and, since T916,
// the record surfaces too -- section headers, Text blocks and the Buttons block
// (RecordButtonStrip).
//
// T916: the panel moved from position:absolute to SmartPortal. Absolute
// positioning survived inside a widget toolbar and nowhere else -- a record
// detail tile scrolls its own content (ButtonsWidget) and a section header sits
// in a clipped row, so the menu would have opened cut in half exactly where the
// bug report came from. SmartPortal renders it fixed on document.body with
// flip/shift, carries the [data-portal] marker (a click inside must not close
// the setup panel hosting the preview) and owns the click-away listener.
// Escape stays here, and only while the menu is open, so a closed dropdown no
// longer sits on top of the global escape stack.
//
// T2057: two optional additions, both absent == the old bare-chevron menu.
//   - `label` (the strip's `dropdownLabel`): text on the trigger, left of the
//     chevron. A bare chevron next to a red "Delete" said nothing about the ten
//     date actions behind it.
//   - a button's `group`: a heading inside the menu. A new heading starts
//     whenever the group changes from the previous button (list order is the
//     designer's drag order), with a hairline between groups. Buttons without a
//     group after a grouped run are separated, not given an empty heading.
import { useState, useRef } from 'react';
import { ChevronDown } from 'lucide-react';
import IconDisplay from './IconDisplay';
import SmartPortal from './SmartPortal';
import useEscapeKey from '../hooks/useEscapeKey';
import { MenuSurface, MenuItem, MenuLabel, MenuSeparator } from './MenuPrimitives';
import { dropdownRows } from '../utils/buttonVisibility';
import { groupIconMap } from '../utils/buttonGroups';
import ConfirmDialog from './ConfirmDialog';   // T2084: same dialog ActionButton uses
import { useAuth } from '../context/AuthContext';
import { canPressButton } from '../utils/roles';   // T2265: the row gate ActionButton uses

// S2: `groups` = the dropdown's groups ([{ name, icon }]); only the icons are
// read here -- headings and order come from the buttons themselves.
// S3: `icon` on the trigger, left of the label (several dropdowns on one bar).
export default function ButtonDropdown({ buttons, onRun, pendingId, context, label = '', icon = '', groups = null }) {
  const [open, setOpen] = useState(false);
  // T2084: a menu row used to call onRun straight away, so confirm.required was
  // honoured only on visible buttons (ActionButton) -- a dropdown "Delete" or a
  // project-wide n8n run fired with no question. The row now asks first, with
  // the same dialog and message.
  const [confirmBtn, setConfirmBtn] = useState(null);
  const btnRef = useRef(null);
  useEscapeKey(() => setOpen(false), open);
  // T2265: a row is subject to the SAME role gate as a button on the bar
  // (roles / ownerOnly per button). Before this a menu listed rows the reader
  // could not press (the server answered 403), and a menu whose every row was
  // role-blocked still painted its trigger. No pressable row -> no menu.
  const { user } = useAuth();
  const rows = (Array.isArray(buttons) ? buttons : []).filter(b => canPressButton(b, user));
  const text = typeof label === 'string' ? label.trim() : '';
  if (!rows.length) return null;
  return (
    <>
      <button
        ref={btnRef}
        onClick={() => setOpen(o => !o)}
        title={text || 'More actions'}
        className={['inline-flex items-center gap-1 px-2 py-1 rounded-lg text-xs font-medium border transition-colors',
          open ? 'border-accent bg-accent-bg text-accent-strong' : 'border-line-2 bg-surface text-fg-2 hover:bg-canvas'].join(' ')}
      >
        {icon && <IconDisplay iconName={icon} size={14} className="shrink-0" />}
        {text && <span>{text}</span>}
        <ChevronDown size={14} />
      </button>
      {open && (
        <SmartPortal anchor={btnRef} placement="bottom-end" onClose={() => setOpen(false)}>
          <MenuSurface style={{ minWidth: 160 }}>
            {dropdownRows(rows, groupIconMap(groups)).map((r, i) => {
              if (r.kind === 'sep') return <MenuSeparator key={'sep' + i} />;
              if (r.kind === 'heading') return (
                <MenuLabel key={'h' + i} className="flex items-center gap-1.5">
                  {r.icon && <IconDisplay iconName={r.icon} size={12} className="shrink-0" />}
                  <span>{r.text}</span>
                </MenuLabel>
              );
              const b = r.button;
              const pending = pendingId === (b.buttonId || b.id);
              return (
                <MenuItem key={b.buttonId || b.id}
                  disabled={pending}
                  onClick={() => {
                    setOpen(false);
                    if (b.confirm && b.confirm.required) setConfirmBtn(b);
                    else onRun?.(b, context);
                  }}
                  iconNode={b.icon ? <IconDisplay iconName={b.icon} size={14} className="shrink-0 text-fg-muted" /> : null}>
                  {b.label || '(no label)'}
                </MenuItem>
              );
            })}
          </MenuSurface>
        </SmartPortal>
      )}
      {confirmBtn && (
        <ConfirmDialog
          message={confirmBtn.confirm?.message}
          onCancel={() => setConfirmBtn(null)}
          onConfirm={() => { const b = confirmBtn; setConfirmBtn(null); onRun?.(b, context); }}
        />
      )}
    </>
  );
}
