// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Scanner/ScanHitCard.jsx -- the card a scan result is shown in. Out of
// ScannerWidget for the function-size cap (T2308 added the no-layout match list
// and the "code is not a number" line, and the widget was already at its cap).
// Pure presentation: every action is a callback the widget owns.
import { useTranslation } from 'react-i18next';
import { ScanLine, Plus, ExternalLink, X } from 'lucide-react';
import { FieldValue } from '../../components/FieldDisplay';
import { withProgress } from '../../components/MiniatureCard';
import { btnCls } from '../../components/fieldDensity';

// T2311: the fields the designer picked, drawn by the same FieldValue a card and
// a record use -- so a price carries its currency and a status its chip.
function HitFields({ cells, row }) {
  return (
    <div className="mt-1.5 flex flex-wrap gap-x-4 gap-y-1.5" data-scan-fields="1">
      {cells.map(({ cell, field, label }) => (
        <div key={cell.fieldId} className="min-w-0 max-w-full" data-scan-field={String(cell.fieldId)}>
          <div className="text-2xs text-fg-faint truncate">{label}</div>
          <div className="min-w-[4rem] text-sm font-medium text-fg break-words">
            <FieldValue field={withProgress(field, cell)} value={row[field.title]} textCls="text-sm" emptyDash buttonDisabled />
          </div>
        </div>
      ))}
    </div>
  );
}

export default function ScanHitCard({ hit, cells = [], codeField, canOpen, roleOverridesOpen, openRecord, allowAppend, append, busy, onDismiss }) {
  const { t } = useTranslation('common');
  const withFields = cells.length > 0 && hit.rows.some(r => r.row);   // an appended row was never read, so it has none
  const listed = withFields && hit.rows.length > 1;                   // several matches: each one a block with its own values
  return (
    <div className="m-2 rounded-lg border border-line bg-surface-2 p-2" data-scan-hit="1">
      <div className="flex items-start gap-2">
        <ScanLine size={14} className="mt-0.5 shrink-0 text-accent" />
        <div className="min-w-0 flex-1">
          <div className="font-mono text-xs text-fg break-all">{hit.code}</div>
          {hit.rows.length === 0 && <div className="text-2xs text-fg-faint mt-0.5" data-scan-miss="1">{hit.notNumber ? t('scanner.notANumber', { field: codeField?.title ?? '' }) : t('scanner.noRecord')}</div>}
          {hit.rows.length === 1 && <div className="text-2xs text-fg-muted mt-0.5">{hit.added ? t('scanner.added') : hit.opened ? t('scanner.opened') : t('scanner.found')}<span className="font-medium text-fg">{hit.rows[0].label}</span></div>}
          {hit.rows.length > 1 && <div className="text-2xs text-fg-muted mt-0.5">{t(canOpen ? 'scanner.manyRecords' : 'scanner.manyRecordsList', { count: hit.rows.length })}</div>}
          {roleOverridesOpen && hit.rows.length >= 1 && <div className="text-2xs text-fg-faint mt-0.5">{t('scanner.roleCannotOpen')}</div>}
        </div>
        <button type="button" onClick={onDismiss} title={t('scanner.dismiss')} className="rounded-lg p-1 text-fg-faint hover:bg-surface hover:text-fg-2"><X size={14} /></button>
      </div>
      {withFields && !listed && <HitFields cells={cells} row={hit.rows[0].row} />}
      {listed && hit.rows.map(r => (
        <div key={r.id} data-scan-record="1" className="mt-1.5 rounded-lg border border-line bg-surface p-2">
          <div className="flex items-center gap-2">
            <span data-scan-match="1" className="min-w-0 flex-1 truncate font-medium text-fg">{r.label}</span>
            {canOpen && <button type="button" data-tap onClick={() => openRecord(r.id)} className={btnCls('inline', 'shrink-0')}><ExternalLink size={12} />{t('scanner.openRecord')}</button>}
          </div>
          <HitFields cells={cells} row={r.row} />
        </div>
      ))}
      <div className="mt-1.5 flex flex-wrap gap-1">
        {canOpen && !listed && hit.rows.map(r => (
          <button key={r.id} type="button" onClick={() => openRecord(r.id)}
            className="inline-flex items-center gap-1 rounded-lg bg-accent px-2 h-7 text-accent-fg font-medium hover:bg-accent-strong">
            <ExternalLink size={12} />{hit.rows.length > 1 ? r.label : t('scanner.openRecord')}
          </button>
        ))}
        {/* T2308: without a record layout there is nothing to OPEN, but the matches still
            have names -- the list used to be empty under "pick one:" (tester #52). */}
        {!canOpen && !listed && hit.rows.length > 1 && hit.rows.map(r => (
          <span key={r.id} data-scan-match="1" className="inline-flex items-center rounded-lg border border-line bg-surface px-2 h-7 text-fg-2">{r.label}</span>
        ))}
        {hit.rows.length === 0 && allowAppend && !hit.added && !hit.notNumber && (
          <button type="button" onClick={append} disabled={busy}
            className={btnCls('inline', 'disabled:opacity-50')}>
            <Plus size={12} />{t('scanner.addRowWithCode')}
          </button>
        )}
      </div>
    </div>
  );
}
