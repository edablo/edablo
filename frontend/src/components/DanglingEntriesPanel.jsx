// SPDX-License-Identifier: AGPL-3.0-or-later
// components/DanglingEntriesPanel.jsx — T1809: the surface that makes a menu
// entry with no page visible.
//
// The mirror of UnlinkedPagesPanel, and the sharper half of the pair. An
// unlinked page is invisible and costs a file nobody can reach. A dangling
// entry is the opposite: it sits in the menu, anyone can click it, and the
// click lands on "This page is still empty — nothing has been added to it yet".
// That sentence is true of a page someone published empty and false here, and
// the reader cannot tell the two apart — so nobody reports it. It does not look
// broken; it looks like work the owner has not got round to.
//
// Why the server answers a missing file at all: router_pageconfig serves
// default_v3_page for a config that does not exist (T44 S8, a page is born on
// first open and saved on first edit). That is right for a page being created
// and indistinguishable for a page that was deleted — which is exactly why the
// nav is the only place that can tell.
//
// Read-only, and with no Delete on purpose. Removing an entry means editing
// full_config.json, which the nav editor above this panel already does; a
// second writer for one row would be a second way to get the menu wrong. The
// row therefore carries what you need to FIND the entry — its section and the
// label as it reads in the menu — rather than a button.
//
// Silent when empty and silent on error, like its twin: a tenant with a clean
// menu, or a failed/forbidden fetch, sees nothing rather than an empty box.
// Measured 2026-09-22 across all 17 tenants: exactly one has any.

import { useEffect, useState } from 'react';
import { Unlink, ChevronDown, ChevronRight } from 'lucide-react';
import { getDanglingEntries } from '../api/system';

export default function DanglingEntriesPanel() {
  const [rows, setRows] = useState([]);
  const [open, setOpen] = useState(false);

  useEffect(() => {
    let alive = true;
    getDanglingEntries()
      .then(d => { if (alive) setRows(Array.isArray(d?.entries) ? d.entries : []); })
      .catch(() => { if (alive) setRows([]); });
    return () => { alive = false; };
  }, []);

  if (!rows.length) return null;

  return (
    <div style={{ borderTop: '1px solid var(--surface-2)', marginTop: 16, paddingTop: 12 }}>
      <button onClick={() => setOpen(o => !o)} className="text-xs font-medium"
        style={{ display: 'flex', alignItems: 'center', gap: 6, background: 'none',
                 border: 'none', cursor: 'pointer', color: 'var(--fg-2)', padding: '6px 8px' }}>
        {open ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
        <Unlink size={14} />
        Menu entries with no page · {rows.length}
      </button>

      {open && (
        <div style={{ padding: '0 8px 4px' }}>
          <p className="text-2xs" style={{ color: 'var(--fg-faint)', marginBottom: 8 }}>
            These entries are in the menu, but the page they point at does not exist — so
            clicking one shows an empty page rather than an error, and nobody reports it.
            Remove the entry in the navigation editor above, or rebuild the page under the
            same id.
          </p>
          {rows.map((r, i) => {
            // Draft-only means publishing the interface removes it on its own —
            // a different repair from an entry that is already live.
            const ns = Array.isArray(r.namespaces) ? r.namespaces : [];
            const bits = [
              r.section ? `in “${r.section}”` : 'outside any section',
              ns.length === 1 ? `${ns[0]} only` : null,
              r.legacy_slug ? `was “${r.legacy_slug}”` : null,
            ].filter(Boolean);
            return (
              <div key={r.page_id}
                style={{ padding: '6px 0',
                         borderBottom: i === rows.length - 1 ? 'none' : '1px solid var(--surface-2)' }}>
                <div className="text-xs font-medium"
                  style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                  {r.label}
                </div>
                <div className="text-2xs" style={{ color: 'var(--fg-faint)' }}>
                  {bits.join(' · ')} · {r.page_id}
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
