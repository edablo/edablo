// SPDX-License-Identifier: AGPL-3.0-or-later
// components/UnlinkedPagesPanel.jsx — T1084 S2b: the surface that makes
// invisible page configs visible.
//
// A page config with no sidebar entry cannot be reached, edited or deleted from
// anywhere in the panel; S1 also stopped listing it in dependencies, which was
// right (the row was unactionable) but left the file with no home at all. This
// panel is that home, at the bottom of the sidebar setup, because "which pages
// are NOT in the menu" is a question about the menu.
//
// Read-only on purpose. The 2026-08-21 survey found orphans accumulate at
// roughly one a month, in one tenant — far too slow to justify a sweeper that
// would have to guess whether a 24 kB page with 13 fields is junk or a stranded
// draft. Rows carry what a person needs to make that call, and Open uses the
// deep link that still works (_nav_page_blocked fails open by design).
//
// Silent when empty and silent on error: a tenant with a clean menu, or a
// failed/forbidden fetch, sees nothing rather than an empty box.
//
// Colours come from the CSS variables the rest of the panel uses (var(--fg-*),
// var(--surface-2)); `text-accent` / `text-accent-strong` and the text-size
// utilities are the real classes this codebase ships — there is no
// text-faint/border-default in it.

import { useEffect, useState } from 'react';
import { FileWarning, ExternalLink, ChevronDown, ChevronRight, Trash2, Loader2 } from 'lucide-react';
import { getUnlinkedPages, deleteUnlinkedPage } from '../api/system';
import { showToast } from '../utils/toast';
import { safeHref } from '../utils/safeUrl';

function ago(ts) {
  if (!ts) return '';
  const days = Math.floor((Date.now() / 1000 - ts) / 86400);
  if (days <= 0) return 'today';
  if (days === 1) return 'yesterday';
  if (days < 31) return `${days} days ago`;
  const months = Math.round(days / 30);
  return months === 1 ? 'a month ago' : `${months} months ago`;
}

function size(bytes) {
  if (!bytes) return '';
  return bytes >= 1024 ? `${Math.round(bytes / 1024)} kB` : `${bytes} B`;
}

export default function UnlinkedPagesPanel() {
  const [rows, setRows] = useState([]);
  const [open, setOpen] = useState(false);
  const [armed, setArmed] = useState(null);    // page_id awaiting a second click
  const [busy, setBusy] = useState(null);

  useEffect(() => {
    let alive = true;
    getUnlinkedPages()
      .then(d => { if (alive) setRows(Array.isArray(d?.pages) ? d.pages : []); })
      .catch(() => { if (alive) setRows([]); });
    return () => { alive = false; };
  }, []);

  // Two-step delete, the pattern the rest of the panel uses ("Click again to
  // delete"): this removes a file, and the only undo is the .history copy the
  // server writes — not something to hand a single stray click.
  const remove = async (pageId) => {
    if (armed !== pageId) { setArmed(pageId); return; }
    setBusy(pageId); setArmed(null);
    try {
      const res = await deleteUnlinkedPage(pageId);
      setRows(prev => prev.filter(r => r.page_id !== pageId));
      const where = (res?.removed || []).join(' + ') || 'no namespace';
      showToast(`Deleted ${pageId} (${where}); a copy is in page_configs/.history`, 'success');
    } catch (err) {
      showToast('Delete failed: ' + (err?.message || 'error'), 'error');
    } finally {
      setBusy(null);
    }
  };

  if (!rows.length) return null;

  return (
    <div style={{ borderTop: '1px solid var(--surface-2)', marginTop: 16, paddingTop: 12 }}>
      <button onClick={() => setOpen(o => !o)} className="text-xs font-medium"
        style={{ display: 'flex', alignItems: 'center', gap: 6, background: 'none',
                 border: 'none', cursor: 'pointer', color: 'var(--fg-2)', padding: '6px 8px' }}>
        {open ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
        <FileWarning size={14} />
        Pages not in the menu · {rows.length}
      </button>

      {open && (
        <div style={{ padding: '0 8px 4px' }}>
          <p className="text-2xs" style={{ color: 'var(--fg-faint)', marginBottom: 8 }}>
            These page configs exist but no menu entry points at them, so they can only be
            reached by their direct link. Nothing here is deleted automatically; Delete asks
            twice and keeps a copy in page_configs/.history.
          </p>
          {rows.map((r, i) => {
            const tables = (r.tables || []).map(t => t.name || `Table ${t.table_id}`);
            const bits = [
              size(r.bytes),
              r.field_count ? `${r.field_count} fields` : null,
              tables.length ? tables.join(', ') : null,
              r.legacy_slug ? `was “${r.legacy_slug}”` : null,
              r.same_in_both === false ? 'draft ≠ live' : null,
            ].filter(Boolean);
            return (
              <div key={r.page_id}
                style={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between',
                         gap: 8, padding: '6px 0',
                         borderBottom: i === rows.length - 1 ? 'none' : '1px solid var(--surface-2)' }}>
                <div style={{ minWidth: 0 }}>
                  <div className="text-xs font-medium" style={{ overflow: 'hidden', textOverflow: 'ellipsis',
                       whiteSpace: 'nowrap' }}>{r.page_id}</div>
                  <div className="text-2xs" style={{ color: 'var(--fg-faint)' }}>
                    {bits.join(' · ')}{bits.length ? ' · ' : ''}last edited {ago(r.updated_at)}
                  </div>
                </div>
                <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexShrink: 0, paddingTop: 2 }}>
                  <a href={safeHref(r.url)} target="_blank" rel="noreferrer"
                    className="text-2xs text-accent hover:text-accent-strong"
                    style={{ display: 'flex', alignItems: 'center', gap: 4 }}>
                    <ExternalLink size={12} /> Open
                  </a>
                  <button type="button" onClick={() => remove(r.page_id)} disabled={busy === r.page_id}
                    title={armed === r.page_id ? 'Click again to delete permanently' : 'Delete permanently'}
                    className="text-2xs"
                    style={{ display: 'flex', alignItems: 'center', gap: 4, border: 'none', cursor: 'pointer',
                             borderRadius: 'calc(8px * var(--radius-factor, 1))', padding: '2px 6px',
                             background: armed === r.page_id ? 'var(--danger)' : 'none',
                             color: armed === r.page_id ? 'var(--surface)' : 'var(--fg-faint)' }}>
                    {busy === r.page_id ? <Loader2 size={12} className="animate-spin" /> : <Trash2 size={12} />}
                    {armed === r.page_id ? 'Click again' : 'Delete'}
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
