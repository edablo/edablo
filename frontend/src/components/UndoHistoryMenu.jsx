// SPDX-License-Identifier: AGPL-3.0-or-later
// components/UndoHistoryMenu.jsx
// T78: clickable mini-history for the ACTIVE undo context. The context is whatever
// undoStore currently fronts -- the global data stack, or a page-editor / record-
// layout designer override stacked on top of it (an EMPTY override falls through to
// the data stack, so routine data edits still show up here).
//
// undoStore.history() returns entries oldest -> newest with the undo/redo boundary as
// the cursor. We render the cursor ("Current state") at the top, applied steps below
// it newest-first, then the undone (redo) steps greyed under a divider. EVERY step is
// clickable: clicking an applied step reverts to BEFORE it (undo back to that point --
// "restore"); clicking an undone step re-applies forward THROUGH it.
import { useState, useRef } from 'react';
import portal from '../utils/portal';
import {
  ChevronDown, Columns3, Filter, ArrowUpDown, Group, MoveVertical, MousePointerClick,
  Palette, ShieldCheck, Database, Type, Paintbrush, Printer, Sigma, BarChart3, ListTree,
  LayoutTemplate, AlignLeft, Layers, Sparkles, SlidersHorizontal, Move, Maximize2,
  PlusSquare, Trash2, Copy, ClipboardPaste, Rows3, Pencil, PanelsTopLeft, Table2,
} from 'lucide-react';
import { undoStore, useUndoState } from '../state/undoStore';
import { getPagePath } from '../state/pageActions';
import { relTime } from './automations/AutomationRow';
import useEscapeKey from '../hooks/useEscapeKey';
import { MenuItem, MenuLabel, MenuNote, MenuSeparator } from './MenuPrimitives';
import { useTranslation } from 'react-i18next';

const ACCENT = 'var(--accent)';

// T1279: a step's glyph. Keyed by the `op` the recorder stamped -- the same key
// space undoLabels.AREA_OP emits, so "Columns — Zlecenia" gets the columns glyph
// and "Filter — Zlecenia" the funnel, and a series of settings edits stops
// reading as one repeated row.
const OP_ICON = {
  columns: Columns3, filter: Filter, sort: ArrowUpDown, group: Group, height: MoveVertical,
  buttons: MousePointerClick, colors: Palette, permissions: ShieldCheck, data: Database,
  title: Type, appearance: Paintbrush, print: Printer, interactions: MousePointerClick,
  value: Sigma, chart: BarChart3, levels: ListTree, layout: LayoutTemplate,
  description: AlignLeft, view: Layers, ai: Sparkles, settings: SlidersHorizontal,
  move: Move, resize: Maximize2, add: PlusSquare, remove: Trash2, duplicate: Copy,
  paste: ClipboardPaste, section: Rows3, rows: Rows3, 'row-add': PlusSquare, 'row-delete': Trash2,
  cell: Pencil, field: Table2, sidebar: PanelsTopLeft,
};
// Editors that keep their own history (the record-layout designer) never learned
// to stamp `op`, and there is no reason to make every future one remember: their
// labels already start with the verb, so read it. A step with neither is a plain
// edit.
const VERB_ICON = [
  [/^(added|add)\b/i, PlusSquare], [/^(deleted|delete|removed|remove)\b/i, Trash2],
  [/^(moved|move)\b/i, Move], [/^(resized|resize)\b/i, Maximize2],
  [/^(duplicated|duplicate)\b/i, Copy], [/^(pasted|paste)\b/i, ClipboardPaste],
  [/section/i, Rows3], [/field/i, Table2], [/sidebar/i, PanelsTopLeft],
  [/(settings|display|edit)/i, SlidersHorizontal],
];
const iconFor = (e) => OP_ICON[e?.op]
  || (VERB_ICON.find(([re]) => re.test(e?.label || ''))?.[1])
  || Pencil;

export default function UndoHistoryMenu() {
  const { t: tc } = useTranslation('common');   // T2295: chrome labels
  const [open, setOpen] = useState(false);
  const { canUndo, canRedo } = useUndoState();      // re-render when the stacks change
  useEscapeKey(() => setOpen(false), open);
  // T136 fix: the dropdown rendered inside the Topbar's stacking context (z-50)
  // and disappeared under record modals (zIndex 60+). Portal it to document.body,
  // fixed-positioned off the caret button, above every modal layer.
  const btnRef = useRef(null);
  const [pos, setPos] = useState({ top: 0, right: 0 });

  const hasHistory = canUndo || canRedo;
  const toggle = () => {
    if (!hasHistory) return;
    if (!open) {
      const r = btnRef.current?.getBoundingClientRect();
      if (r) setPos({ top: r.bottom + 6, right: Math.max(8, window.innerWidth - r.right) });
    }
    setOpen(o => !o);
  };
  const hist = open ? undoStore.history() : [];     // [{label,op,sub,full,kind,ts,dir}] oldest -> newest
  // Where a step happened. Data steps carry their own breadcrumb (stamped when
  // they were recorded); page-editor steps do not need one -- that stack is reset
  // per pageId, so every entry in it belongs to the page open right now.
  const where = (e) => e.sub || (e.kind === 'page' ? getPagePath() : '');
  // U = leading run of applied (undo) entries; the cursor sits just after entry U-1.
  let U = 0;
  while (U < hist.length && hist[U].dir === 'undo') U++;

  const jump = (idx) => { undoStore.jumpTo(idx); setOpen(false); };

  // Applied steps newest-first (clickable: revert to before), then undone steps (redo).
  const undoRows = [];
  for (let ci = U - 1; ci >= 0; ci--) undoRows.push({ ci, e: hist[ci] });
  const redoRows = [];
  for (let ci = U; ci < hist.length; ci++) redoRows.push({ ci, e: hist[ci] });

  return (
    <div className="relative flex items-center">
      <button type="button" ref={btnRef}
        onClick={toggle}
        disabled={!hasHistory}
        title={tc('chrome.undoHistory')}
        className={'p-1 rounded-lg transition-colors ' + (hasHistory ? 'text-fg hover:bg-surface-2' : 'text-fg-faint opacity-40 cursor-default')}>
        <ChevronDown size={14} />
      </button>

      {open && portal(
        <>
          <div className="fixed inset-0" style={{ zIndex: 199 }} onClick={() => setOpen(false)} />
          <div className="fixed w-80 max-h-80 overflow-auto bg-popover border border-line rounded-xl shadow-menu py-1"
               style={{ top: pos.top, right: pos.right, zIndex: 200 }}>
            <MenuLabel>History</MenuLabel>
            {hist.length === 0 && (
              <MenuNote>Nothing to undo yet.</MenuNote>
            )}
            {hist.length > 0 && (
              // T239: sidebar-style norm -- 2px left rule, no accent/10 fill
              // (was: tinted block). Text/dot stay accent (that's not the tint
              // the norm bans -- only the row BACKGROUND is). T960: the rule is
              // now drawn by MenuItem for every row, so this header lines up
              // with the entries below it without repeating the borderLeft.
              <div className="flex items-center gap-2 px-3 py-1.5 text-xs font-medium"
                   style={{ borderLeft: '2px solid ' + ACCENT, color: ACCENT }}>
                <span className="flex-shrink-0" style={{ width: 6, height: 6, borderRadius: '50%', background: ACCENT }} />
                <span className="flex-1 truncate">Current state</span>
              </div>
            )}
            {undoRows.map(({ ci, e }) => (
              <MenuItem key={'u' + ci}
                onClick={() => jump(ci)}
                title={(e.full || e.label) + '\n' + tc('chrome.undoBackTo')}
                icon={iconFor(e)}
                description={where(e) || null}
                right={relTime(e.ts) || null}
                className="!text-fg">
                {e.label}
              </MenuItem>
            ))}
            {redoRows.length > 0 && <MenuSeparator />}
            {redoRows.map(({ ci, e }) => (
              <MenuItem key={'r' + ci}
                onClick={() => jump(ci)}
                title={(e.full || e.label) + '\n' + tc('chrome.redoThrough')}
                icon={iconFor(e)}
                description={where(e) || null}
                right={relTime(e.ts) || null}
                className="!text-fg-faint">
                {e.label}
              </MenuItem>
            ))}
          </div>
        </>, document.body
      )}
    </div>
  );
}
