// SPDX-License-Identifier: AGPL-3.0-or-later
// components/AiFillOverlay.jsx -- everything an AI fill shows ON a value (T1963).
//
// One component for the grid cell and the record field, for the reason
// AiComputedMark gives (T1175): two places, one truth. It owns four cues, in
// this order of precedence:
//   1. RUNNING  -- a job is computing this cell (state/aiFillJobs): the value is
//      covered by an "AI…" pill, because the old value is about to be replaced
//      and an empty one is about to be filled; showing either would read as the
//      answer.
//   2. FAILED   -- the last job for this cell failed: a warning glyph, reason in
//      the tooltip. Never silent (the maintainer 2026-10-21: values "popped in later, or
//      never if it failed").
//   3. AI MARK  -- the value came from an AI (T1175, unchanged).
//   4. RECOMPUTE -- on an ai_fill field the user may edit, on hover: re-run the
//      fill for this ROW (POST /api/ai/fill-row). A value a person typed is
//      overwritten only after a confirm; the server decides which ones those are.
// The hosts (EditableCell, FieldWidget) are on the function-size ratchet, so
// they render ONE element here instead of four.
import { useEffect, useState } from 'react';
import { Loader2, AlertTriangle, RefreshCw } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { friendlyError } from '../utils/friendlyError';
import AiComputedMark, { useAiComputed } from './AiComputedMark';
import { ensureFresh as ensureAiMarks } from '../state/aiProvenance';
import ConfirmDialog from './ConfirmDialog';   // the app's dialog, not window.confirm (the maintainer 2026-10-21)
import { aiFillRow } from '../api/aiFillJobs';
import {
  aiFillCellState, ensureLoaded, subscribe, markRunning, markFailed, clearRunning,
} from '../state/aiFillJobs';

function useAiFillCell(tableId, rowId, colId, aiFill) {
  const [, bump] = useState(0);
  useEffect(() => { if (aiFill && tableId) ensureLoaded(tableId); }, [aiFill, tableId]);
  // T2194: only a cell that can SHOW a fill state listens for one. Every cell
  // used to subscribe, so each poll / SSE frame of a running fill re-rendered
  // every mounted cell of every grid on the page, AI column or not.
  useEffect(() => (aiFill ? subscribe(() => bump((n) => n + 1)) : undefined), [aiFill]);
  return aiFill ? aiFillCellState(tableId, rowId, colId) : null;
}

/** Re-run the AI fill for the ROW this cell is on (every ai_fill field the user
 *  may edit, one model call per source); asks before overwriting a hand-typed
 *  value. The clicked cell turns busy at once, the rest when the server says so.
 *  `ask(fields)` -> Promise<boolean> is the confirm (the overlay's own dialog). */
async function recomputeAiCell(tableId, rowId, colId, ask, force = false) {
  markRunning(tableId, rowId, [colId]);
  try {
    const r = await aiFillRow(tableId, rowId, null, force);
    if (r?.status === 'confirm') {
      clearRunning(tableId, rowId, [colId]);
      if (await ask(r.fields || [])) await recomputeAiCell(tableId, rowId, colId, ask, true);
    } else if (r?.fields?.length) {
      markRunning(tableId, rowId, r.fields);   // no SSE on this page for the table? still shown
    }
  } catch (e) {
    markFailed(tableId, rowId, [colId], e?.message || '');
  }
}

// T2523: where the sign stands. A grid cell keeps 10 px free on each side
// (tableHelpers CELL_PAD) and the drawn part of the 12 px icon is 10 px wide, so
// one pixel past the edge puts it wholly inside that free strip: it never lies on
// the value, however narrow the column. At right: 2 it covered the last digit.
const CORNER = { cell: { top: 2, right: -1 }, field: { top: 4, right: 4 } };

// T2194: the light half. A grid renders one of these in EVERY cell, and almost
// no column is an ai_fill field -- for those the only possible output is the AI
// mark (T1175), so they skip the translation hook, the dialog state and the
// fill-job subscription (1.1 s of 3 s scrolling a 7 700-row table went here).
export default function AiFillOverlay(props) {
  const { tableId, rowId, colId, aiFill = false, showMark = true, variant = 'cell', markTitle } = props;
  const isField = variant === 'field';
  // The record view has no grid to load the AI marks for it, so the FIELD asks
  // (T1963). Never per grid cell: a virtualised grid mounts cells on every scroll.
  useEffect(() => { if (isField && tableId) ensureAiMarks(tableId); }, [isField, tableId]);
  const isAi = useAiComputed(tableId, rowId, colId);
  if (aiFill) return <AiFillOverlayActive {...props} isAi={isAi} />;
  if (!(isAi && showMark)) return null;
  return (
    <div className="absolute z-20" style={{ ...CORNER[variant], pointerEvents: 'none' }} title={markTitle || 'AI computed'}>
      <AiComputedMark />
    </div>
  );
}

function AiFillOverlayActive({
  tableId, rowId, colId, aiFill = false, canEdit = false, showMark = true,
  hover = false, variant = 'cell', markTitle, revealOnGroupHover = false, isAi,
}) {
  const { t } = useTranslation('table');
  const [asking, setAsking] = useState(null);   // {fields, resolve} while the overwrite dialog is open
  const ask = (fields) => new Promise((resolve) => setAsking({ fields, resolve }));
  const answer = (yes) => { asking?.resolve(yes); setAsking(null); };
  // React events bubble through a portal to the React parent -- here a grid <td>
  // with its own mouse handlers -- so the dialog's clicks stop at this wrapper.
  const stop = (e) => e.stopPropagation();
  const dialog = asking && (
    <span onMouseDown={stop} onPointerDown={stop} onClick={stop} onDoubleClick={stop}><ConfirmDialog
      message={`**${t('aiFillCell.confirmTitle')}**\n\n${t('aiFillCell.confirmBody', { fields: asking.fields.map((f) => `**${f}**`).join(', ') })}`}
      confirmLabel={t('aiFillCell.confirmButton')}
      onConfirm={() => answer(true)} onCancel={() => answer(false)} /></span>
  );
  const st = useAiFillCell(tableId, rowId, colId, aiFill);
  const corner = CORNER[variant];

  if (st?.running) {
    return (
      <div data-ai-fill-running="1" title={t('aiFillCell.runningTitle')}
           className="absolute inset-0 z-20 flex items-center px-2 bg-surface"
           style={{ pointerEvents: 'none' }}>
        <span className="inline-flex items-center gap-1 text-xs text-accent">
          <Loader2 size={12} className="animate-spin" />{t('aiFillCell.running')}
        </span>
        {dialog}
      </div>
    );
  }
  // revealOnGroupHover: the record field reveals it with its own copy button
  // (CSS group-hover/copy), so it renders always and hides by class.
  const showBtn = aiFill && canEdit && !!tableId && rowId != null && (hover || revealOnGroupHover);
  return (
    <>
      {dialog}
      {st?.error != null ? (
        <div data-ai-fill-failed="1" className="absolute z-20" style={corner}
             title={st.error ? t('aiFillCell.failed', { reason: friendlyError(st.error, { fallback: '' }) }) : t('aiFillCell.failedNoReason')}>
          <AlertTriangle size={12} className="text-warn" />
        </div>
      ) : (isAi && showMark && (
        <div className="absolute z-20" style={{ ...corner, pointerEvents: 'none' }} title={markTitle || 'AI computed'}>
          <AiComputedMark />
        </div>
      ))}
      {showBtn && (
        <button type="button" data-ai-fill-recompute="1" title={t('aiFillCell.recompute')}
                onPointerDown={(e) => e.stopPropagation()} onMouseDown={(e) => e.stopPropagation()}
                onDoubleClick={(e) => e.stopPropagation()}
                onClick={(e) => { e.stopPropagation(); recomputeAiCell(tableId, rowId, colId, ask); }}
                className={'absolute z-20 p-0.5 rounded-lg text-fg-faint hover:text-accent bg-surface'
                  + (revealOnGroupHover ? ' opacity-0 pointer-events-none group-hover/copy:opacity-100 group-hover/copy:pointer-events-auto [@media(hover:none)]:opacity-100 [@media(hover:none)]:pointer-events-auto' : '')}
                style={{ top: corner.top, right: corner.right + 16 }}>
          <RefreshCw size={12} />
        </button>
      )}
    </>
  );
}
