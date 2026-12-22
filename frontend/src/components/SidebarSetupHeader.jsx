// SPDX-License-Identifier: AGPL-3.0-or-later
// components/SidebarSetupHeader.jsx — T1542: the Sidebar Setup modal's title bar.
//
// Extracted because SidebarSetupModal's function sat EXACTLY on its size cap
// (353/353), so the one line this ticket needed in the header could not be added
// at all. KL-594's order applies: find the seam, do not shorten comments until
// the diff fits. The header is the right seam — it reads three values and calls
// back, touching none of the draft model below it.
//
// It also leaves slack for the next person in this file rather than handing on a
// function that is still at its limit: T1534 needed a nav-entry limit counter
// here, and it landed in that slack -- the modal's own function is still exactly
// at 347, so this seam is what made the counter possible at all.
import { X, Loader2 } from 'lucide-react';
import TemplateEntryButton from './TemplateEntryButton';

export default function SidebarSetupHeader({ saving, onClose, thumbCount = 0, thumbMax = 0 }) {
  return (
    <div className="flex items-center gap-3 px-5 py-3.5 border-b border-line">
      <h2 className="text-sm font-semibold text-fg flex-1">Sidebar Setup</h2>
      {/* T1534: the thumb-bar count, stated ONCE for the whole nav rather than
          repeated on every row. It appears only after the first entry is flagged
          -- an empty "0/4" on a tenant that never wanted a bottom bar is a
          question nobody asked. It turns the colour of a refusal when full, so
          the greyed toggles further down have something to point at. */}
      {thumbCount > 0 && (
        <span title="Entries on the phone thumb bar"
          className={'text-2xs px-1.5 py-0.5 rounded-lg border '
            + (thumbCount >= thumbMax ? 'border-accent text-accent-strong' : 'border-line text-fg-muted')}>
          {thumbCount}/{thumbMax}
        </span>
      )}
      <TemplateEntryButton onBeforeOpen={onClose} />
      {saving && <Loader2 size={14} className="animate-spin text-accent" />}
      <button onClick={onClose} title="Close"
        className="flex items-center justify-center w-8 h-8 rounded-lg text-fg-faint hover:text-fg-2 hover:bg-surface-2">
        <X size={16} />
      </button>
    </div>
  );
}
