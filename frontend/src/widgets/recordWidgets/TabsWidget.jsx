// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/recordWidgets/TabsWidget.jsx
// Record-bound "Tabs" widget for the Record-detail layout engine (E1, S5).
//
// A multi-source container: ONE linked field per tab. Each tab renders that
// field's linked records as a list or table by REUSING LinkedWidget (S4)
// unchanged -- the tab is essentially a hosted LinkedWidget. A tab may also
// show an attachments panel on the left or right: it gathers an attachment
// field of the *linked* records and renders each linked record's files through
// AttachmentCell (S4 precedent) + /api/thumbnail. Thumbnail/list size is
// derived from the measured panel height (no size enum, spec pt.10) -- a taller
// widget yields larger thumbnails / more list lines.
//
// Field refs are live field ids (schemaMap keys, D3 rename-safe) -- never a
// title is stored in config. Props (engine-supplied): config, record,
// schemaMap, tableId, rowId.
//   config.tabs[]: { tabId, fieldId, label, display:'list'|'table',
//                    visibleFields:[id,...],
//                    attachment?: { fieldId, mode:'list'|'thumbnails',
//                                   position:'left'|'right' } }

import { useEffect, useMemo, useRef, useState } from 'react';
import { Folders } from 'lucide-react';
import LinkedWidget from './LinkedWidget';
import AttachmentCell from '../../components/AttachmentCell';
import AttachmentModal from '../../components/AttachmentModal';
import { getBrFields, getBrRowsByIds } from '../../api/baserow';
import Spinner from '../../components/Spinner';
import { useTranslation } from 'react-i18next';   // T1447
import { EMPTY_OBJECT } from '../../utils/stableEmpty';   // T1557 / KL-698: a literal default mints a new value per render

// Measured panel height -> AttachmentCell rowPx. "Higher = larger" (spec pt.10),
// no separate size enum. List uses AttachmentCell's discrete line buckets
// (40/64/100/136); thumbnails scale continuously off the panel height.
function rowPxFor(mode, h) {
  if (mode === 'thumbnails') {
    const thumbH = Math.max(48, Math.min(160, Math.round((h || 0) * 0.42)));
    return thumbH + 8; // AttachmentCell renders the thumb at rowPx-8
  }
  if (h >= 320) return 136;
  if (h >= 220) return 100;
  if (h >= 130) return 64;
  return 40;
}

function TabAttachmentPanel({ record, schemaMap, linkFieldId, attachment }) {
  const { t } = useTranslation('common');   // T1447
  const linkField = schemaMap?.[linkFieldId] ?? null;
  const relatedTableId = linkField?.link_row_table_id ?? null;
  const attFieldId = attachment?.fieldId ?? null;
  const mode = attachment?.mode === 'thumbnails' ? 'thumbnails' : 'list';

  // Link value (and per-record label) lives on the host record, keyed by the
  // live link-field title (D3).
  const links = useMemo(
    () => (linkField && Array.isArray(record?.[linkField.title]) ? record[linkField.title].filter(Boolean) : []),
    [linkField, record]
  );
  const ids = useMemo(() => links.map((l) => l?.id).filter((v) => v != null), [links]);
  const labelById = useMemo(() => {
    const m = {};
    links.forEach((l) => { if (l?.id != null) m[l.id] = l.value; });
    return m;
  }, [links]);

  const [attTitle, setAttTitle] = useState(null);
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(false);
  const [modalFiles, setModalFiles] = useState(null);

  // Panel height -> attachment size (spec pt.10).
  const wrapRef = useRef(null);
  const [panelH, setPanelH] = useState(0);
  useEffect(() => {
    const el = wrapRef.current;
    if (!el || typeof ResizeObserver === 'undefined') return;
    const ro = new ResizeObserver((entries) => {
      const cr = entries[0]?.contentRect;
      if (cr) setPanelH(cr.height);
    });
    ro.observe(el);
    setPanelH(el.clientHeight);
    return () => ro.disconnect();
  }, []);

  const idsKey = ids.join(',');
  useEffect(() => {
    if (!relatedTableId || !attFieldId || !ids.length) { setAttTitle(null); setRows([]); setLoading(false); return; }
    let alive = true;
    setLoading(true);
    Promise.all([getBrFields(relatedTableId), getBrRowsByIds(relatedTableId, ids, `field_${attFieldId}`)])
      .then(([fl, data]) => {
        if (!alive) return;
        const af = (fl?.fields ?? []).find((f) => f.id === attFieldId);
        setAttTitle(af?.title ?? null);
        setRows(Array.isArray(data?.list) ? data.list : []);
      })
      .catch(() => { if (alive) { setAttTitle(null); setRows([]); } })
      .finally(() => { if (alive) setLoading(false); });
    return () => { alive = false; };
  }, [relatedTableId, attFieldId, idsKey]);

  const blocks = useMemo(() => {
    if (!attTitle) return [];
    return rows
      .map((r) => ({ id: r.id, label: labelById[r.id] ?? ('record ' + r.id), files: Array.isArray(r?.[attTitle]) ? r[attTitle] : [] }))
      .filter((b) => b.files.length);
  }, [rows, attTitle, labelById]);

  const rowPx = rowPxFor(mode, panelH);

  return (
    <div ref={wrapRef} className="h-full min-w-0 flex flex-col overflow-hidden rounded-lg border border-line bg-canvas">
      <p className="text-2xs font-semibold text-fg-faint uppercase tracking-wide px-2 pt-1.5 pb-1 shrink-0">{t('recordTabs.attachments')}</p>
      <div className="min-h-0 flex-1 overflow-auto px-2 pb-2 space-y-2">
        {loading ? (
          <div className="h-full flex items-center justify-center"><Spinner /></div>
        ) : !blocks.length ? (
          <p className="text-2xs text-fg-faint italic">{t('recordTabs.noAttachments')}</p>
        ) : blocks.map((b) => (
          <div key={b.id}>
            <p className="text-2xs text-fg-muted truncate mb-0.5">{b.label}</p>
            <div style={{ height: rowPx }} className="rounded-lg border border-line bg-surface overflow-hidden">
              <AttachmentCell files={b.files} rowPx={rowPx} displayMode={mode} onOpen={() => setModalFiles(b.files)} readOnly />
            </div>
          </div>
        ))}
      </div>
      {modalFiles && (
        <AttachmentModal files={modalFiles} readOnly title={t('recordTabs.attachments')} onClose={() => setModalFiles(null)} />
      )}
    </div>
  );
}

export default function TabsWidget({ config = EMPTY_OBJECT, record, schemaMap = {}, tableId, rowId }) {
  const { t } = useTranslation('common');   // T1447
  const tabs = useMemo(() => (Array.isArray(config?.tabs) ? config.tabs : []), [config]);
  const tabKey = (t, i) => (t?.tabId || ('tab' + i));

  const [activeKey, setActiveKey] = useState(() => (tabs.length ? tabKey(tabs[0], 0) : null));
  useEffect(() => {
    const keys = tabs.map(tabKey);
    if (!keys.length) { setActiveKey(null); return; }
    setActiveKey((cur) => (keys.includes(cur) ? cur : keys[0]));
  }, [tabs]);

  if (!tabs.length) {
    return (
      <div className="h-full flex items-center px-2 text-xs text-fg-faint italic">{t('recordTabs.noTabs')}</div>
    );
  }

  const activeIdx = Math.max(0, tabs.findIndex((t, i) => tabKey(t, i) === activeKey));
  const active = tabs[activeIdx] ?? tabs[0];
  const linkField = schemaMap?.[active?.fieldId] ?? null;
  const hasAtt = !!active?.attachment?.fieldId && !!linkField && !!record && rowId != null;
  const attLeft = hasAtt && active.attachment.position === 'left';
  const attRight = hasAtt && active.attachment.position !== 'left';

  const linkedNode = (
    <div className="min-w-0 flex-1 h-full">
      <LinkedWidget
        config={{ fieldId: active?.fieldId, display: active?.display, visibleFields: active?.visibleFields }}
        record={record}
        schemaMap={schemaMap}
        tableId={tableId}
        rowId={rowId}
      />
    </div>
  );
  const attNode = hasAtt ? (
    <div style={{ flex: '0 0 38%', minWidth: 120, maxWidth: 300 }} className="h-full">
      <TabAttachmentPanel record={record} schemaMap={schemaMap} linkFieldId={active.fieldId} attachment={active.attachment} />
    </div>
  ) : null;

  return (
    <div className="h-full flex flex-col px-1.5 py-1 overflow-hidden">
      <div className="flex items-center gap-1 shrink-0 border-b border-line mb-1 overflow-x-auto">
        {tabs.map((t, i) => {
          const k = tabKey(t, i);
          const f = schemaMap?.[t?.fieldId] ?? null;
          const label = t?.label || f?.title || ('Tab ' + (i + 1));
          const on = k === activeKey;
          return (
            <button key={k} onClick={() => setActiveKey(k)}
              className={'flex items-center gap-1 px-1.5 py-1 text-xs whitespace-nowrap border-b-2 -mb-px transition-colors ' +
                (on ? 'border-accent text-accent font-medium' : 'border-transparent text-fg-muted hover:text-fg')}>
              <Folders size={12} className="shrink-0" />
              <span className="truncate max-w-[140px]">{label}</span>
            </button>
          );
        })}
      </div>
      <div className="min-h-0 flex-1 flex gap-2 overflow-hidden">
        {attLeft && attNode}
        {linkedNode}
        {attRight && attNode}
      </div>
    </div>
  );
}
