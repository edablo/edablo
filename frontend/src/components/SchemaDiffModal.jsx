// SPDX-License-Identifier: AGPL-3.0-or-later
// components/SchemaDiffModal.jsx
// T1069 + T2417: "Restore to this point" for a snapshot, PREVIEW FIRST.
//
// Before T2417 this dialog listed the structure drift and said "Rows are not
// rewound here" while the server rewound every row of every table. Now the
// server answers one question before anything moves (GET /api/recovery/
// restore-preview) and this screen says it in three plain parts:
//   What changes   -- per field: comes back, removed, type, renamed, options
//   What you lose  -- every field that disappears or converts, with the number
//                     of rows holding a value and where that value goes
//   What stays     -- rows (a structure restore no longer touches them),
//                     options added since, tables created after the point
// "Also restore data to this point" is the OWNER's (outside View-As, judged on
// the server too): it adds the per-table row counts, a red warning and the
// company name to type. Both kinds are undoable from Recent restores
// (SnapshotRestoresList) -- in a self-hosted installation as well.
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { X, Loader2, AlertTriangle, RotateCcw, Check } from 'lucide-react';
import { apiGet, apiPost } from '../api/client';
import { fmtDate } from './recoveryFormat';
import useEscapeKey from '../hooks/useEscapeKey';

const RESTORE_TIMEOUT_MS = 600_000;   // a restore snapshots live first

// Semantic hues for the status badges (the colour gate leaves these alone by
// design: they carry meaning, they are not chrome).
const STATUS_COLOR = {
  deleted: '#16a34a',
  added: '#dc2626',
  type_changed: '#b45309',
  renamed: '#7c3aed',
  options_changed: '#0891b2',
  settings_changed: '#0891b2',
  same: 'var(--fg-faint)',
};

function Badge({ children, color, title }) {
  return (
    <span title={title}
      className="text-2xs uppercase font-semibold px-1.5 py-px rounded-lg shrink-0 whitespace-nowrap"
      style={{ color, border: `1px solid ${color}` }}>{children}</span>
  );
}

function Section({ title, children }) {
  return (
    <div className="mb-3">
      <div className="text-2xs uppercase tracking-wide font-semibold mb-1 text-fg-muted">{title}</div>
      <ul className="space-y-1 text-xs text-fg leading-snug list-disc pl-4">{children}</ul>
    </div>
  );
}

function Note({ tone, children }) {
  const cls = tone === 'danger' ? 'text-danger bg-danger-bg border-danger'
    : tone === 'ok' ? 'text-success bg-success-bg border-success'
      : 'text-warn bg-warn-bg border-warn-line';
  return (
    <div className={`flex gap-2 mb-3 px-2.5 py-2 rounded-lg text-2xs leading-snug border ${cls}`}>
      <AlertTriangle size={14} className="shrink-0 mt-px" />
      <span>{children}</span>
    </div>
  );
}

export default function SchemaDiffModal({ snapshot, onClose, onRestored }) {
  const { t } = useTranslation('restore');
  useEscapeKey(onClose, true);
  const [base, setBase] = useState(null);        // preview, structure only
  const [withRows, setWithRows] = useState(null); // preview with per-table rows
  const [withData, setWithData] = useState(false);
  const [typed, setTyped] = useState('');
  const [err, setErr] = useState('');
  const [loading, setLoading] = useState(true);
  const [counting, setCounting] = useState(false);
  const [showSame, setShowSame] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState(null);
  const [same, setSame] = useState(null);

  const url = (d) => `/api/recovery/restore-preview?schema=${encodeURIComponent(snapshot.schema_name)}&with_data=${d ? 1 : 0}`;

  async function load(keepResult = false) {
    setLoading(true); setErr(''); setConfirming(false); setWithRows(null);
    if (!keepResult) setResult(null);
    try {
      const p = await apiGet(url(false));
      setBase(p);
      if (withData) setWithRows(await apiGet(url(true)));
    } catch (e) { setErr(e?.message || t('loading')); }
    finally { setLoading(false); }
  }
  // Reload when the point changes; `load` is stable enough for this modal.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { load(); }, [snapshot.schema_name]);

  async function toggleData(on) {
    setWithData(on); setConfirming(false); setTyped('');
    if (on && !withRows) {
      setCounting(true);
      try { setWithRows(await apiGet(url(true))); }
      catch (e) { setErr(e?.message || t('data.counting')); setWithData(false); }
      finally { setCounting(false); }
    }
  }

  async function loadSame() {
    if (same) return;
    try {
      const d = await apiGet(`/api/recovery/schema-diff?schema=${encodeURIComponent(snapshot.schema_name)}`);
      setSame((d?.fields || []).filter(f => f.status === 'same'));
    } catch { setSame([]); }
  }

  const p = (withData && withRows) || base;
  const at = p?.point?.at || snapshot.created_at;
  const when = at ? fmtDate(at) : '';
  const fields = p?.fields || [];
  const tableNames = {};
  [...(p?.tables || []), ...(p?.tables_only_live || [])].forEach(x => { tableNames[x.id] = x.name; });
  const tname = (id) => tableNames[id] || `#${id}`;
  const blocked = fields.filter(f => f.reversibility === 'blocked');
  const removed = fields.filter(f => f.status === 'added');
  const typed_ok = !withData || (typed.trim().toLocaleLowerCase() === (p?.confirm_name || '').toLocaleLowerCase() && !!p?.confirm_name);
  const canRestore = !loading && !counting && p && !p.partial && !blocked.length
    && (fields.length > 0 || withData) && typed_ok;

  // Rows for the change list, grouped by table.
  const shownRows = showSame ? [...fields, ...(same || [])] : fields;
  const groups = [];
  shownRows.forEach(f => {
    const g = groups.find(x => x.id === f.table_id);
    (g || groups[groups.push({ id: f.table_id, rows: [] }) - 1]).rows.push(f);
  });

  // What you lose: one sentence per field, then rows (data rewind).
  const lost = [];
  fields.forEach(f => {
    const name = f.point_name || f.live_name;
    if (f.status === 'added') {
      lost.push(<li key={`a${f.field_id}`}>{t('lost.addedField', { name, table: tname(f.table_id) })}{' '}
        {f.live_values == null ? t('lost.computed')
          : f.live_values === 0 ? t('lost.noValues')
            : t('lost.valuesKept', { count: f.live_values, hours: p.trash_hours })}</li>);
    } else if (f.status === 'type_changed') {
      lost.push(<li key={`t${f.field_id}`}>{t('lost.typeField', { name, table: tname(f.table_id), from: f.live_type, to: f.point_type })}{' '}
        {f.live_values == null ? t('lost.computed')
          : f.live_values === 0 ? t('lost.noValues')
            : t('lost.typeValues', { count: f.live_values })}</li>);
    } else if (f.status === 'deleted' && f.links_lost) {
      lost.push(<li key={`l${f.field_id}`}>{t('lost.linksLost', { name })}</li>);
    } else if (f.status === 'deleted' && f.reversibility === 'new_id') {
      lost.push(<li key={`n${f.field_id}`}>{t('lost.newId', { name })}</li>);
    }
  });
  if (withData && p?.data) {
    if (p.data.remove) lost.push(<li key="dr" className="text-danger font-semibold">{t('lost.dataRemove', { count: p.data.remove, at: when })}</li>);
    if (p.data.revert) lost.push(<li key="dv">{t('lost.dataRevert', { count: p.data.revert })}</li>);
  }

  const stays = [];
  if (!withData) stays.push(<li key="rows">{t('stays.rows', { at: when })}</li>);
  if (withData && p?.data?.back) stays.push(<li key="back">{t('stays.dataBack', { count: p.data.back })}</li>);
  if (!withData) fields.forEach(f => {
    if (f.options_kept?.length) stays.push(<li key={`k${f.field_id}`}>{t('stays.optionsKept', { name: f.point_name || f.live_name, options: f.options_kept.join(', ') })}</li>);
  });
  if (p?.tables_only_live?.length) stays.push(<li key="tl">{t('stays.tablesLive', { names: p.tables_only_live.map(x => x.name).join(', ') })}</li>);
  if (p?.tables_only_in_point?.length) stays.push(<li key="tp">{t('stays.tablesPoint', { names: p.tables_only_in_point.map(x => x.name).join(', ') })}</li>);
  if (withData) stays.push(<li key="files">{t('stays.files')}</li>);
  stays.push(<li key="undo">{t('stays.undo')}</li>);

  async function onRestore() {
    setBusy(true); setErr('');
    try {
      const r = await apiPost('/api/recovery/restore-schema', {
        snap_schema: snapshot.schema_name,
        ack_deletes: p.ack_deletes || [],
        with_data: withData,
        confirm_name: withData ? typed : '',
      }, { timeoutMs: RESTORE_TIMEOUT_MS, noOfflineReport: true });
      setResult(r); setWithData(false); setTyped('');
      onRestored?.();
      await load(true);
    } catch (e) { setErr(e?.message || t('undo.failed')); setConfirming(false); }
    finally { setBusy(false); }
  }

  const label = snapshot.label ? t('point', { label: snapshot.label, at: when }) : t('pointNoLabel', { at: when });

  return (
    <div className="fixed inset-0 z-[95] flex items-center justify-center p-2">
      <div className="absolute inset-0 bg-backdrop" onClick={onClose} />
      <div className="relative bg-surface border border-line rounded-2xl shadow-modal
                      w-[640px] max-w-overlay max-h-[88vh] flex flex-col">
        <div className="flex items-center gap-2 px-3.5 py-2.5 border-b border-line shrink-0 min-w-0">
          <div className="min-w-0">
            <div className="text-sm font-semibold text-fg truncate">{t('title')}</div>
            <div className="text-2xs text-fg-faint truncate">{label}</div>
          </div>
          <button onClick={onClose} aria-label={t('close')} className="ml-auto text-fg-faint hover:text-fg"><X size={14} /></button>
        </div>

        <div className="flex-1 min-h-0 overflow-y-auto px-3.5 py-3">
          {loading ? (
            <div className="flex items-center justify-center gap-2 py-10 text-xs text-fg-muted">
              <Loader2 size={14} className="animate-spin" /> {t('loading')}
            </div>
          ) : (
            <>
              {p?.partial && <Note>{t('partial')}</Note>}
              {result && (
                <div className="flex gap-2 mb-3 px-2.5 py-2 rounded-lg text-2xs leading-snug border text-success bg-success-bg border-success">
                  <Check size={14} className="shrink-0 mt-px" />
                  <span>
                    {t('result.fields', { back: result.restored_fields, recreated: result.recreated_fields, changed: result.changed_fields, deleted: result.deleted_fields })}
                    {result.with_data && <> {t('result.rows', { ins: result.inserted, upd: result.updated, del: result.deleted })}</>}
                    {result.failed?.length > 0 && (
                      <b> {t('result.failed', { list: result.failed.map(f => `${f.name} (${f.error})`).join('; ') })}</b>
                    )}
                  </span>
                </div>
              )}
              {err && <Note tone="danger">{err}</Note>}

              <div className="flex items-center gap-2 mb-2">
                <span className="text-2xs text-fg-muted">
                  {fields.length === 0 ? t('noChanges') : t('fieldsDiffer', { count: fields.length })}
                </span>
                <label className="ml-auto flex items-center gap-1 text-2xs text-fg-faint cursor-pointer">
                  <input type="checkbox" checked={showSame}
                         onChange={e => { setShowSame(e.target.checked); if (e.target.checked) loadSame(); }} />
                  {t('showSame')}
                </label>
              </div>

              {groups.length > 0 && (
                <div className="mb-3">
                  <div className="text-2xs uppercase tracking-wide font-semibold mb-1 text-fg-muted">{t('sections.changes')}</div>
                  {groups.map(g => (
                    <div key={g.id} className="mb-2">
                      <div className="text-2xs font-semibold mb-1 text-fg-faint">{tname(g.id)}</div>
                      <div className="space-y-1">
                        {g.rows.map(f => (
                          <div key={`${f.field_id}-${f.status}`}
                               className="flex items-center gap-2 px-2.5 py-1.5 rounded-lg border border-line min-w-0">
                            <Badge color={STATUS_COLOR[f.status]}>{t(`status.${f.status}`)}</Badge>
                            <div className="min-w-0 flex-1">
                              <div className="text-xs text-fg truncate">
                                {f.point_name || f.live_name || f.name}
                                {f.status === 'renamed' && <span className="text-fg-faint"> · {t('renamedTo', { name: f.live_name })}</span>}
                              </div>
                              <div className="text-2xs text-fg-faint truncate">
                                {f.status === 'type_changed' ? `${f.live_type} → ${f.point_type}` : (f.point_type || f.live_type)}
                                {f.status === 'deleted' && f.trash_state === 'restorable' && ` · ${t('inTrash')}`}
                                {f.options_back?.length > 0 && ` · ${t('optionsBack', { options: f.options_back.join(', ') })}`}
                              </div>
                            </div>
                            {f.reversibility && f.reversibility !== 'full' && (
                              <Badge color={f.reversibility === 'blocked' ? '#dc2626' : '#b45309'}
                                     title={f.blocked_reason || t(f.reversibility === 'new_id' ? 'rev.newIdNote' : f.reversibility === 'lossy' ? 'rev.lossyNote' : 'rev.blockedNote')}>
                                {t(`rev.${f.reversibility}`)}
                              </Badge>
                            )}
                          </div>
                        ))}
                      </div>
                    </div>
                  ))}
                </div>
              )}

              <Section title={t('sections.lost')}>
                {lost.length ? lost : <li>{t('lost.none')}</li>}
              </Section>
              <Section title={t('sections.stays')}>{stays}</Section>

              {blocked.length > 0 && (
                <Note tone="danger">{t('blocked', { list: blocked.map(f => `${f.name}: ${f.blocked_reason}`).join('; ') })}</Note>
              )}

              {/* Owner option: rewind the rows too. Shown to every owner; off with
                  the reason when the server says this caller may not. */}
              {p && !p.partial && (
                <div className={`mt-2 px-2.5 py-2 rounded-lg border ${withData ? 'border-danger bg-danger-bg' : 'border-line'}`}>
                  <label className={`flex items-start gap-2 text-xs ${p.may_rewind_data ? 'cursor-pointer text-fg' : 'text-fg-faint'}`}>
                    <input type="checkbox" className="mt-0.5" checked={withData}
                           disabled={!p.may_rewind_data || busy}
                           onChange={e => toggleData(e.target.checked)} />
                    <span>
                      <b>{t('data.option')}</b>
                      <span className="block text-2xs text-fg-muted">
                        {p.may_rewind_data ? t('data.hint', { at: when }) : t(`data.denied_${p.rewind_denied || 'owner_only'}`)}
                      </span>
                    </span>
                  </label>
                  {withData && (
                    <div className="mt-2">
                      {counting ? (
                        <div className="flex items-center gap-2 text-2xs text-fg-muted">
                          <Loader2 size={12} className="animate-spin" /> {t('data.counting')}
                        </div>
                      ) : (
                        <>
                          <div className="text-xs font-semibold text-danger mb-1.5">{t('data.warning', { at: when })}</div>
                          {(p.data?.tables || []).filter(x => x.back || x.revert || x.remove).map(x => (
                            <div key={x.id} className="text-2xs text-fg-muted">
                              {t('data.table', { name: x.name, back: x.back, revert: x.revert, remove: x.remove })}
                            </div>
                          ))}
                          <label className="block text-2xs text-fg-muted mt-2 mb-1">{t('data.typeName', { name: p.confirm_name })}</label>
                          <input value={typed} onChange={e => setTyped(e.target.value)} disabled={busy}
                                 className="w-full px-2 py-1.5 text-xs rounded-lg border border-line bg-surface text-fg" />
                        </>
                      )}
                    </div>
                  )}
                </div>
              )}
            </>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2 px-3.5 py-2.5 border-t border-line shrink-0">
          {confirming ? (
            <>
              <div className="text-2xs leading-snug flex-1 min-w-[12rem] text-warn">
                {withData ? t('data.warning', { at: when })
                  : removed.length > 0 ? t('confirm.deletes', { names: removed.map(f => f.live_name || f.point_name).join(', ') })
                    : t('stays.rows', { at: when })}
              </div>
              <button onClick={() => setConfirming(false)} disabled={busy}
                className="px-2.5 py-1.5 text-xs font-semibold rounded-lg shrink-0 border border-line text-fg-muted disabled:opacity-60">
                {t('cancel')}
              </button>
              <button onClick={onRestore} disabled={busy || !canRestore}
                className="flex items-center gap-1 px-2.5 py-1.5 text-xs font-semibold rounded-lg shrink-0 disabled:opacity-60"
                style={{ background: '#dc2626', color: '#fff' /* edablo-lint-allow-literal (white on danger) */ }}>
                {busy ? <Loader2 size={14} className="animate-spin" /> : <RotateCcw size={14} />}
                {busy ? t('confirm.busy') : withData ? t('confirm.restoreData') : t('confirm.restore')}
              </button>
            </>
          ) : (
            <>
              <span className="flex-1" />
              <button onClick={onClose}
                className="px-2.5 py-1.5 text-xs font-semibold rounded-lg shrink-0 border border-line text-fg-muted">
                {t('close')}
              </button>
              <button onClick={() => setConfirming(true)} disabled={!canRestore}
                className="flex items-center gap-1 px-2.5 py-1.5 text-xs font-semibold rounded-lg shrink-0 text-accent-fg disabled:opacity-40"
                style={{ background: 'var(--accent)' }}>
                <RotateCcw size={14} /> {withData ? t('confirm.restoreData') : t('confirm.restore')}
              </button>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
