// SPDX-License-Identifier: AGPL-3.0-or-later
// components/ProposalCardBeforeAfter.jsx -- T2260: the RECORD CARD a proposal
// writes (record_layout.save), AFTER and BEFORE, on one sample record.
//
// Same frame as the page preview (ProposalBeforeAfter's DiffFrame: tabs, legend,
// outlines from the server's `marks`), and the same engine a real record card
// uses: RecordLayoutEngine with `editing` off, so the card reads the record
// through the ordinary routes and shows what a person would see.
//
// ⚠ A PICTURE, NOT A CARD. The maintainer: "even a static picture, not necessarily
// clickable" -- and a live card is NOT read-only by itself (buttons, link /
// unlink, a signature pad write without the Edit mode). The card sits under
// `inert`, so nothing in it can be clicked, typed or focused: looking writes
// nothing. The layout lives in memory only; no designer is mounted.
//
// A section the proposal touches is drawn OPEN (sectionsCollapsed), the rest as
// the card has them.
//
// Which layout: a table keeps several cards. Shown is the first one the
// proposal touches (a marked section in it), with a picker when it has more.
import { useEffect, useMemo, useState } from 'react';
import { apiGet } from '../api/client';
import { getBrRowOptions } from '../api/baserow';
import RecordLayoutEngine from '../widgets/recordWidgets/RecordLayoutEngine';
import { DiffFrame } from './ProposalBeforeAfter';
import { selectCls } from './fieldDensity';

const layoutsOf = (env) => (Array.isArray(env?.layouts) ? env.layouts.filter(l => l && typeof l === 'object') : []);

function touched(layout, marks) {
  const ids = new Set(['added', 'changed', 'removed'].flatMap(k => marks?.[k] || []).map(String));
  return (layout?.sections || []).some(s => ids.has(String(s?.id)));
}

export default function ProposalCardBeforeAfter({ tableId, config, marks = null, compare = false }) {
  const [before, setBefore] = useState(undefined);   // undefined = not asked, null = no card stored yet
  const [rows, setRows] = useState(null);            // [{id,label}] | [] | null (loading)
  const [rowId, setRowId] = useState(null);
  const after = useMemo(() => layoutsOf(config), [config]);
  const beforeLayouts = useMemo(() => layoutsOf(before), [before]);
  const [layoutId, setLayoutId] = useState(null);

  useEffect(() => {
    if (!compare || !tableId) { setBefore(undefined); return undefined; }
    let off = false;
    apiGet(`/api/record-layouts/${encodeURIComponent(tableId)}?draft=1`)
      .then(env => { if (!off) setBefore(layoutsOf(env).some(l => (l.sections || []).length) ? env : null); })
      .catch(() => { if (!off) setBefore(null); });
    return () => { off = true; };
  }, [compare, tableId]);

  useEffect(() => {
    if (!tableId) return undefined;
    let off = false;
    getBrRowOptions(tableId)
      .then(r => { if (off) return; const list = Array.isArray(r) ? r : []; setRows(list); setRowId(list[0]?.id ?? null); })
      .catch(() => { if (!off) setRows([]); });
    return () => { off = true; };
  }, [tableId]);

  // Every layout either side knows, the touched ones first.
  const choices = useMemo(() => {
    const seen = new Map();
    [...after, ...beforeLayouts].forEach(l => { if (l.layoutId && !seen.has(l.layoutId)) seen.set(l.layoutId, l.name || l.layoutId); });
    const all = [...seen.entries()].map(([id, name]) => ({ id, name,
      hit: touched(after.find(l => l.layoutId === id), marks) || touched(beforeLayouts.find(l => l.layoutId === id), marks) }));
    return [...all.filter(c => c.hit), ...all.filter(c => !c.hit)];
  }, [after, beforeLayouts, marks]);
  const shownId = choices.some(c => c.id === layoutId) ? layoutId : choices[0]?.id ?? null;

  const draw = (envLayouts, tab) => {
    const layout = envLayouts.find(l => l.layoutId === shownId);
    if (!layout) {
      return <p className="p-4 text-xs text-fg-muted">{tab === 'before' ? 'This card does not exist yet.' : 'The proposal removes this card.'}</p>;
    }
    if (rows === null) return <p className="p-4 text-xs text-fg-muted">Loading a sample record…</p>;
    if (rowId == null) return <p className="p-4 text-xs text-fg-muted">This table has no records to show the card on.</p>;
    // the maintainer 2026-11-22: a section the proposal changes is OPEN on both tabs, or
    // the change is invisible; the others keep the card's own collapse state
    // (undefined in the map = the header's defaultCollapsed).
    const openIds = new Set(['added', 'changed', 'removed'].flatMap(k => marks?.[k] || []).map(String));
    const open = Object.fromEntries((layout.sections || []).filter(sc => openIds.has(String(sc?.id))).map(sc => [sc.id, false]));
    return (
      <div inert data-proposal-card={tab} className="p-4 max-h-[640px] overflow-auto" style={{ pointerEvents: 'none' }}>
        <RecordLayoutEngine key={`${tab}:${shownId}:${rowId}`} tableId={tableId} rowId={rowId} layout={layout} hideSectionNav
          sectionsCollapsed={open} onSectionToggle={() => {}} />
      </div>
    );
  };

  return (
    <div className="min-w-0">
      {(choices.length > 1 || (rows && rows.length > 1)) && (
        <div className="flex items-center gap-3 flex-wrap mb-2 text-2xs text-fg-muted">
          {choices.length > 1 && (
            <label className="inline-flex items-center gap-1">Card
              <select className={selectCls('inline')} value={shownId ?? ''}
                onChange={e => setLayoutId(e.target.value)}>
                {choices.map(c => <option key={c.id} value={c.id}>{c.name}{c.hit ? ' (changed)' : ''}</option>)}
              </select>
            </label>
          )}
          {rows && rows.length > 1 && (
            <label className="inline-flex items-center gap-1">Sample record
              <select className={selectCls('inline')} value={rowId ?? ''}
                onChange={e => setRowId(Number(e.target.value))} data-proposal-card-row>
                {rows.map(r => <option key={r.id} value={r.id}>{r.label}</option>)}
              </select>
            </label>
          )}
        </div>
      )}
      <DiffFrame scope={`card-${tableId}`} marks={marks} compare={compare} before={before}
        missingText="This table has no record card yet — everything on it is new."
        render={(shown, tab) => draw(tab === 'before' ? layoutsOf(shown) : after, tab)} />
    </div>
  );
}
