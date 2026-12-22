// SPDX-License-Identifier: AGPL-3.0-or-later
// components/DefaultValuesPanel.jsx — T11: read-only overview of what a new row
// starts with, for EVERY editable field of the table (T722) — native Baserow
// defaults (text/number/boolean/date/single_select/multiple_select) merged with
// the panel-side ones (T52-S3: rating / specific date / duration / long_text /
// link_row read from field_meta.defaultValue). Opens from RawDataPage
// "Defaults" button.
// Escape + click-outside (project rule). Delegates edits to FieldEditorModal
// via onEditField(fieldId) — no inline edit here.

import { useEffect, useState } from 'react';
import { HelpTip } from '../help/HelpText';   // T1112: shared help registry
import { ACCENT } from '../constants';
import portal from '../utils/portal';
import useEscapeKey from '../hooks/useEscapeKey';
import { FieldTypeIcon } from '../utils/fieldTypeIcon';
import { modelTypeToUidt, modelTypeToBrType } from '../utils/fieldTypeIcon';
import { DEFAULT_VALUE_TYPES, EDITABLE_TYPES, defaultScope,
  DEFAULT_SCOPE_LABEL, DEFAULT_SCOPE_HINT } from './fieldEditor/catalog';
import { getFieldMeta } from '../api/builder';
import { fmtDuration } from './table/columnHelpers';
import { Pencil, X, Check, Star } from 'lucide-react';

// Human-readable default_value for display in the panel rows.
function DefaultLabel({ dv, field }) {
  if (!dv) return <span className="text-xs text-fg-faint">—</span>;
  const { kind, value } = dv;
  if (kind === 'text') {
    return value
      ? <span className="text-xs text-fg">{value}</span>
      : <span className="text-xs text-fg-faint">—</span>;
  }
  if (kind === 'number') {
    return value != null
      ? <span className="text-xs text-fg">{value}</span>
      : <span className="text-xs text-fg-faint">—</span>;
  }
  if (kind === 'boolean') {
    return value
      ? <span className="text-xs font-semibold" style={{ color: '#16a34a', display: 'inline-flex', alignItems: 'center', gap: 3 }}><Check size={14} strokeWidth={2.5} /> Checked</span>
      : <span className="text-xs text-fg-faint">—</span>;
  }
  if (kind === 'date_now') {
    return value
      ? <span className="text-xs font-medium text-fg">Current date</span>
      : <span className="text-xs text-fg-faint">—</span>;
  }
  if (kind === 'single_select') {
    if (value == null) return <span className="text-xs text-fg-faint">—</span>;
    const opt = (field.select_options || []).find(o => o.id === value || Number(o.id) === Number(value));
    return opt
      ? <span className="text-xs font-medium" style={{ padding: '2px 8px', borderRadius: 'calc(12px * var(--radius-factor, 1))',
          background: 'rgb(var(--accent-tint-rgb) / 0.1)', color: ACCENT }}>{opt.value}</span>
      : <span className="text-xs text-fg-faint">id:{value}</span>;
  }
  if (kind === 'multi_select') {
    if (!value || !value.length) return <span className="text-xs text-fg-faint">—</span>;
    const labels = value.map(id => {
      const opt = (field.select_options || []).find(o => Number(o.id) === Number(id));
      return opt ? opt.value : `id:${id}`;
    });
    return (
      <span style={{ display: 'flex', flexWrap: 'wrap', gap: 4 }}>
        {labels.map((l, i) => (
          <span key={i} className="text-2xs font-medium" style={{ padding: '2px 7px', borderRadius: 'calc(12px * var(--radius-factor, 1))',
            background: 'rgb(var(--accent-tint-rgb) / 0.1)', color: ACCENT }}>{l}</span>
        ))}
      </span>
    );
  }
  return <span className="text-xs text-fg-faint">—</span>;
}

// T52-S3: human-readable label for a panel-side default (field_meta.defaultValue
// {kind,value}). `labels` maps link_row row ids to display labels (resolved
// best-effort by the host; unresolved ids render as "#id", never blank).
function PanelDefaultLabel({ dv, labels }) {
  const faint = <span className="text-xs text-fg-faint">&mdash;</span>;
  if (!dv || typeof dv !== 'object') return faint;
  const { kind, value } = dv;
  if (kind === 'rating') {
    return Number.isFinite(value) && value > 0
      ? <span className="text-xs text-fg" style={{ display: 'inline-flex', alignItems: 'center', gap: 3 }}>
          {value} <Star size={12} style={{ color: '#f59e0b' }} fill="#f59e0b" />
        </span>
      : faint;
  }
  if (kind === 'date') {
    const v = String(value || '').trim();
    if (!v) return faint;
    return v.toLowerCase() === 'today'
      ? <span className="text-xs font-medium text-fg">Current date</span>
      : <span className="text-xs text-fg">{v}</span>;
  }
  if (kind === 'duration') {
    return Number.isFinite(value)
      ? <span className="text-xs text-fg">{fmtDuration(value, 'h:mm')}</span>
      : faint;
  }
  if (kind === 'long_text' || kind === 'rich_text') {
    const v = String(value || '');
    return v
      ? <span className="text-xs text-fg" style={{ display: 'inline-block', maxWidth: 240,
          overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', verticalAlign: 'bottom' }}>{v}</span>
      : faint;
  }
  if (kind === 'link_row') {
    if (!Array.isArray(value) || !value.length) return faint;
    return (
      <span style={{ display: 'flex', flexWrap: 'wrap', gap: 4 }}>
        {value.map(id => (
          <span key={id} className="text-2xs font-medium" style={{ padding: '2px 7px', borderRadius: 'calc(12px * var(--radius-factor, 1))',
            background: 'rgb(var(--accent-tint-rgb) / 0.1)', color: ACCENT }}>
            {(labels && labels[id]) || ('#' + id)}
          </span>
        ))}
      </span>
    );
  }
  return faint;
}

export default function DefaultValuesPanel({ tableId, fields, onEditField, onClose }) {
  useEscapeKey(onClose, true);

  // T52-S3: panel-side defaults overlay (field_meta.defaultValue per field)
  // merged next to the native Baserow defaults from /schema. Fail-open: when
  // the meta fetch fails the panel still renders the native rows.
  const [fieldMeta, setFieldMeta] = useState(null);
  useEffect(() => {
    if (!tableId) return;
    let alive = true;
    getFieldMeta(tableId)
      .then(fm => { if (alive) setFieldMeta(fm?.fields || {}); })
      .catch(() => { if (alive) setFieldMeta({}); });
    return () => { alive = false; };
  }, [tableId]);

  // T52-S3: resolve link_row default ids to display labels via the same
  // options endpoint the picker uses (one fetch per link field with a default).
  const [linkLabels, setLinkLabels] = useState({});
  useEffect(() => {
    if (!tableId || !fieldMeta || !fields) return;
    let alive = true;
    (fields || []).forEach(f => {
      const dv = fieldMeta[f.field_key]?.defaultValue;
      if (!dv || dv.kind !== 'link_row' || !Array.isArray(dv.value) || !dv.value.length) return;
      fetch(`/api/baserow/tables/${tableId}/links/${f.id}/options`, { credentials: 'include' })
        .then(r => (r.ok ? r.json() : []))
        .then(opts => {
          if (!alive) return;
          const m = {};
          (Array.isArray(opts) ? opts : []).forEach(o => { m[o.id] = o.label; });
          setLinkLabels(prev => ({ ...prev, [f.field_key]: m }));
        })
        .catch(() => {});
    });
    return () => { alive = false; };
  }, [tableId, fieldMeta, fields]);

  // T722: EVERY editable field of the table, in schema order. The overview is a
  // complete map of what a new row starts with, so a field that simply has no
  // default set has to show as "—" rather than vanish from the list. Only
  // read-only / computed types are dropped (formula, rollup, lookup, count,
  // autonumber, uuid, created_*/last_modified*) — a row create can never seed
  // those. `f.type` is the Django model name from the schema endpoint
  // ('linkrowfield'); the catalogs are keyed on the REST string ('link_row'),
  // so normalise BEFORE comparing — comparing the two shapes directly is what
  // silently hid every link / rating / duration / long text row until T722.
  const rows = (fields || [])
    .map(f => {
      const brType = modelTypeToBrType(f.type);
      return { f, brType, canDefault: DEFAULT_VALUE_TYPES.has(brType) };
    })
    .filter(r => EDITABLE_TYPES.has(r.brType));

  return portal(
    <div
      style={{ position: 'fixed', inset: 0, zIndex: 1200,
        background: 'rgba(0,0,0,0.35)', display: 'flex', alignItems: 'center', justifyContent: 'center' }}
      onMouseDown={e => { if (e.target === e.currentTarget) onClose(); }}
    >
      <div style={{ background: 'var(--surface)', borderRadius: 'calc(12px * var(--radius-factor, 1))', boxShadow: 'var(--shadow-menu)',
        width: 560, maxWidth: 'var(--overlay-max-w)', maxHeight: '80vh', display: 'flex', flexDirection: 'column' }}>
        {/* Header */}
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between',
          padding: '14px 18px 10px', borderBottom: '1px solid var(--line)', flexShrink: 0 }}>
          <span className="text-sm font-semibold text-fg">Default values</span>
          <button onClick={onClose} style={{ background: 'none', border: 'none', cursor: 'pointer',
            color: 'var(--fg-faint)', padding: 4, borderRadius: 'calc(8px * var(--radius-factor, 1))', display: 'flex' }}>
            <X size={16} />
          </button>
        </div>

        {/* Body */}
        <div style={{ overflowY: 'auto', flex: 1, padding: '10px 18px 18px' }}>
          {/* T722: the maintainer read the list as "defaults for this view", which is the
              one axis that does NOT matter here — the panel never creates rows
              through a Baserow view. What decides is WHERE the row comes from,
              so say that up front rather than leaving it to the per-row chip. */}
          <div style={{
            marginBottom: 12, padding: '8px 10px',
            border: '1px solid var(--line)', background: 'var(--surface-2)',
            borderRadius: 'calc(8px * var(--radius-factor, 1))',
          }}>
            <p className="text-2xs text-fg-muted" style={{ margin: 0, lineHeight: 1.5 }}>
              Fills in a field when a new record is created and that field was left out.
              <HelpTip id="field.defaultValueWhatItIs" />
            </p>
            <p className="text-2xs text-fg-faint" style={{ margin: '6px 0 0', lineHeight: 1.5 }}>
              <span className="text-fg-muted">All sources</span> — Baserow fills it on every
              insert.<HelpTip id="field.defaultValueAllSources" />{' '}
              <span className="text-fg-muted">edablo only</span> — the panel fills it, so n8n and
              the API leave the field empty.<HelpTip id="field.defaultValue" />
            </p>
          </div>
          {!fields ? (
            <span className="text-xs text-fg-faint">Loading…</span>
          ) : rows.length === 0 ? (
            <span className="text-xs text-fg-faint">
              This table has no editable fields — every field is computed or read-only.
            </span>
          ) : (
            <table className="text-xs" style={{ width: '100%', borderCollapse: 'collapse' }}>
              <thead>
                <tr style={{ borderBottom: '1px solid var(--line)' }}>
                  <th style={{ textAlign: 'left', padding: '6px 8px', fontWeight: 600,
                    width: '38%' }} className="text-2xs text-fg-faint uppercase">Field</th>
                  <th style={{ textAlign: 'left', padding: '6px 8px', fontWeight: 600,
                    }} className="text-2xs text-fg-faint uppercase">Default</th>
                  {/* T722: a default is only as strong as the paths it covers —
                      say so per row instead of letting the reader assume the
                      value lands on every insert. */}
                  <th style={{ textAlign: 'left', padding: '6px 8px', fontWeight: 600,
                    width: 108 }} className="text-2xs text-fg-faint uppercase">Applies to</th>
                  <th style={{ width: 36 }} />
                </tr>
              </thead>
              <tbody>
                {rows.map(({ f, brType, canDefault }) => (
                  <tr key={f.id} style={{ borderBottom: '1px solid var(--surface-2)' }}>
                    <td style={{ padding: '8px 8px', verticalAlign: 'middle' }}>
                      <span style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                        <FieldTypeIcon uidt={modelTypeToUidt(f.type)} size={12}
                          style={{ color: 'var(--fg-faint)', flexShrink: 0 }} />
                        <span className="text-xs text-fg">{f.name}</span>
                      </span>
                    </td>
                    <td style={{ padding: '8px 8px', verticalAlign: 'middle' }}>
                      {(() => {
                        // T722: an editable type Baserow and the panel both
                        // lack a default editor for (file, collaborators) —
                        // listed for completeness, but say WHY it is blank
                        // instead of showing a dash that reads as "not set".
                        if (!canDefault) {
                          return <span className="text-xs text-fg-faint" style={{ fontStyle: 'italic' }}>
                            No default for this type
                          </span>;
                        }
                        // T52-S3: a panel-side default wins the display for its
                        // kinds (for `date` the panel value covers both the
                        // "today" sentinel and a specific date).
                        const pdv = fieldMeta ? fieldMeta[f.field_key]?.defaultValue : null;
                        return (pdv && typeof pdv === 'object')
                          ? <PanelDefaultLabel dv={pdv} labels={linkLabels[f.field_key]} />
                          : <DefaultLabel dv={f.default_value} field={f} />;
                      })()}
                    </td>
                    <td style={{ padding: '8px 8px', verticalAlign: 'middle' }}>
                      {canDefault && (
                        <span title={DEFAULT_SCOPE_HINT[defaultScope(brType)]}
                          className="text-2xs"
                          style={{
                            display: 'inline-block', padding: '2px 6px', whiteSpace: 'nowrap',
                            borderRadius: 'calc(8px * var(--radius-factor, 1))',
                            border: '1px solid var(--line)',
                            color: defaultScope(brType) === 'native' ? 'var(--fg-muted)' : 'var(--fg-faint)',
                            background: defaultScope(brType) === 'native' ? 'var(--surface-2)' : 'transparent',
                          }}>
                          {DEFAULT_SCOPE_LABEL[defaultScope(brType)]}
                        </span>
                      )}
                    </td>
                    <td style={{ padding: '4px 4px', verticalAlign: 'middle', textAlign: 'right' }}>
                      <button onClick={() => { onEditField(f.id); onClose(); }}
                        title="Edit field"
                        style={{ background: 'none', border: 'none', cursor: 'pointer',
                          color: 'var(--fg-faint)', padding: 4, borderRadius: 'calc(8px * var(--radius-factor, 1))', display: 'flex',
                          alignItems: 'center' }}
                        onMouseEnter={e => e.currentTarget.style.color = 'var(--fg)'}
                        onMouseLeave={e => e.currentTarget.style.color = 'var(--fg-faint)'}>
                        <Pencil size={14} />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </div>
    </div>,
    document.body
  );
}
