// SPDX-License-Identifier: AGPL-3.0-or-later
// components/AssetUsagesModal.jsx
// T944: "where is THIS record layout / form used?" -- the drill-in behind the
// "used in N" badge on the Forms / Layouts manager lists. Pure presentation of
// /api/raw/tables/{id}/assets/usages entries; rows reuse the Dependencies
// modal's ConfigRow verbatim (asset entries share the field-usage shape, T944
// backend). A layout usage that pins a specific section (recordSectionId
// riding on the same widget config) shows it as an extra chip, resolved to the
// section's title from the layout item the caller already holds -- no extra
// request, the panel has the full item in state.
//
// MAX REUSE: ConfigRow / Section / Empty (FieldDependenciesModal), useEscapeKey,
// useModalResize + ResizeHandle (T746/T855 corner-resize primitive; the maintainer
// 2026-08-07: breadcrumbs truncate at the default width, so the box is
// resizable like the manager itself), lucide-react. Rendered inline (not
// portaled), so SetupWindow-style click-away logic sees clicks here as inside
// its host tree.

import { X } from 'lucide-react';
import { useNavigate } from 'react-router-dom';
import useEscapeKey from '../hooks/useEscapeKey';
import useModalResize, { ResizeHandle } from '../hooks/useModalResize';
import { ConfigRow, Section, Empty, navigateToUsage } from './FieldDependenciesModal';

export default function AssetUsagesModal({ assetName, kindLabel, usages, shared = null, unattributed = 0, sectionTitles = null, onClose }) {
  useEscapeKey(onClose, true);
  const navigate = useNavigate();
  // Session-only size (hook default): until the user drags, sizeStyle is null
  // and the CSS default width / max caps below win.
  const { boxRef, sizeStyle, startResize } = useModalResize({ minW: 380, minH: 220 });
  const list = Array.isArray(usages) ? usages : [];
  const rows = list.map((u, i) => {
    const secs = Array.isArray(u.pinned_sections) ? u.pinned_sections : [];
    // Chips = pin kind (+ pinned section) ONLY. rendered_on goes to a muted
    // note line instead: a popular layout renders on a dozen pages and a wall
    // of "on:" chips drowned the one chip that matters (the maintainer 2026-08-07).
    const kinds = [
      ...(u.kinds || []),
      ...secs.map(s => `section: ${(sectionTitles && sectionTitles[s]) || s}`),
    ];
    const pages = Array.isArray(u.rendered_on) ? u.rendered_on.filter(Boolean) : [];
    let note = null, note_full = null;
    if (pages.length) {
      const shown = pages.slice(0, 4).join(', ');
      note = `Renders on ${pages.length} page${pages.length === 1 ? '' : 's'}: ${shown}`
        + (pages.length > 4 ? ` +${pages.length - 4} more` : '');
      note_full = `Renders on: ${pages.join(', ')}`;
    }
    return { ...u, kinds, note, note_full, _k: i };
  });
  // Row click = go there: a page navigates, a layout/form opens its Designer
  // (item_id -> initialDesignId; the manager host is mounted on both surfaces
  // this modal lives on).
  const go = (u) => { if (navigateToUsage(u, navigate)) onClose(); };
  return (
    <div className='fixed inset-0 z-[90] flex items-center justify-center'>
      <div className='absolute inset-0 bg-backdrop' onClick={onClose} />
      <div ref={boxRef} style={sizeStyle}
        className='relative bg-surface border border-line rounded-xl shadow-modal w-[440px] max-w-overlay max-h-[80vh] flex flex-col'>
        <div className='flex items-center gap-2 px-3 py-2 border-b border-line shrink-0'>
          <span className='text-sm font-semibold text-fg truncate'>{assetName}</span>
          <span className='text-xs text-fg-faint shrink-0'>{kindLabel}</span>
          <button onClick={onClose} className='ml-auto text-fg-faint hover:text-fg'><X size={14} /></button>
        </div>
        <div className='flex-1 min-h-0 overflow-y-auto p-1.5'>
          {shared?.tables?.length > 1 && (
            // Sentinel id (seeded rl_default class): the list below IS this
            // table's — each row's widget shows this table, which is what the
            // runtime resolves the pin against. The note explains why the id
            // looks shared if anyone inspects it.
            <div className='mx-1 mb-1 px-2 py-1.5 rounded-lg bg-surface-2 text-2xs leading-snug text-fg-faint'>
              Default {kindLabel} of this table. Its id (<code>{shared.id}</code>) is the same
              string in {shared.tables.length} tables, so these are the places whose widget
              shows <em>this</em> table.
              {unattributed > 0 && (
                <> {unattributed} further pin{unattributed === 1 ? '' : 's'} could not be
                matched to any table and {unattributed === 1 ? 'is' : 'are'} not counted.</>
              )}
            </div>
          )}
          <Section title='Used in' count={rows.length}>
            {rows.length === 0
              ? <Empty>Not pinned anywhere in the panel.</Empty>
              : rows.map(u => <ConfigRow key={u._k} item={u} onClick={go} />)}
          </Section>
        </div>
        <ResizeHandle onPointerDown={startResize} />
      </div>
    </div>
  );
}
