// SPDX-License-Identifier: AGPL-3.0-or-later
// components/UndoPreviewNote.jsx
// T2417 follow-up (review of 12935db9a): what an Undo will write and keep, said
// BEFORE the second click -- cells and fields for a structure Undo, rows for a
// data or table Undo. Read from GET /api/recovery/undo-preview; the same answer
// the server then acts on. Used by "Recent restores" on Snapshots and Recovery.
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { apiGet } from '../api/client';

const MAX_NAMES = 6;

function names(list) {
  const n = list.map(f => f.name);
  return n.length > MAX_NAMES ? `${n.slice(0, MAX_NAMES).join(', ')} +${n.length - MAX_NAMES}` : n.join(', ');
}

function fieldLines(p, t) {
  const fields = p.fields || [];
  const out = [];
  const back = fields.filter(f => f.put_back > 0);
  const kept = fields.filter(f => f.kept_edited > 0 && !f.kept_reason);
  if (p.mode === 'schema') {
    if (back.length) out.push(t('undo.cellsBack', { count: p.cells_put_back, fields: names(back) }));
    if (kept.length) out.push(t('undo.cellsKept', { count: kept.reduce((s, f) => s + f.kept_edited, 0), fields: names(kept) }));
    if (!back.length) out.push(t('undo.noCells'));
  }
  for (const f of fields) {
    if (f.type_back) out.push(t('undo.typeBack', { field: f.name, type: f.type_back.to }));
    if (f.options_kept?.length) out.push(t('undo.optionsKept', { field: f.name, options: f.options_kept.join(', ') }));
    if (f.to_trash) out.push(t('undo.toTrash', { field: f.name, count: f.to_trash }));
    if (f.kept_reason) out.push(t(`undo.keepReason.${f.kept_reason}`, { field: f.name, defaultValue: t('undo.keepReason.unknown', { field: f.name }) }));
  }
  return out;
}

export default function UndoPreviewNote({ restoreId, className = '' }) {
  const { t } = useTranslation('restore');
  const [p, setP] = useState(null);
  const [err, setErr] = useState('');
  useEffect(() => {
    let live = true;
    setP(null); setErr('');
    apiGet(`/api/recovery/undo-preview?restore_id=${encodeURIComponent(restoreId)}`)
      .then(r => { if (live) setP(r); })
      .catch(e => { if (live) setErr(e?.message || ''); });
    return () => { live = false; };
  }, [restoreId]);

  if (err) return <div className={`text-2xs text-danger ${className}`}>{t('undo.previewFailed', { msg: err })}</div>;
  if (!p) return <div className={`text-2xs text-fg-muted ${className}`}>{t('undo.previewLoading')}</div>;
  const lines = fieldLines(p, t);
  if (p.continues) lines.unshift(t(p.mode === 'schema' ? 'undo.continues' : 'undo.continuesData'));   // T2459
  if (p.data) lines.push(t('undo.dataRows', { back: p.data.back, revert: p.data.revert, remove: p.data.remove }));
  if (p.rows) {
    lines.push(t('undo.tableRows', { revert: p.rows.reverted, remove: p.rows.removed, back: p.rows.reinserted }));
    lines.push(p.rows.kept_edited == null ? t('undo.tableRowsUnknown')
      : t('undo.tableRowsKept', { count: p.rows.kept_edited }));
  }
  lines.push(t('undo.snapshotFirst', { id: p.restore_id }));
  return (
    <ul className={`text-2xs leading-snug list-disc pl-4 space-y-0.5 ${className}`} data-testid="undo-preview">
      {lines.map((l, i) => <li key={i}>{l}</li>)}
    </ul>
  );
}
