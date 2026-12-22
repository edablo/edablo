// SPDX-License-Identifier: AGPL-3.0-or-later
// components/EmptyStates.jsx — T1752 S5: the places the panel is empty on
// purpose, said in a way the reader can act on.
//
// The three below were already handled -- with a full stop. "No layout
// configured for this record yet." is accurate and leaves the reader nowhere:
// it names a thing they have never heard of and does not say who can create one
// or where. An empty state is the one screen where the product has the reader's
// full attention and nothing to distract them, so it is the cheapest place to
// teach the next step -- and the most expensive place to say nothing.
//
// EVERY MESSAGE HERE HAS AN ADDRESSEE. The same emptiness means different things
// to different people: a designer can fix it, an end user cannot and should be
// told who can. So each component takes the capability rather than guessing, and
// a reader who cannot act gets a sentence aimed at the person who can. Promising
// an action to someone who will then find the button missing is worse than the
// full stop this file replaces.
import { Link } from 'react-router-dom';
import { LayoutGrid, LayoutTemplate, PanelLeft } from 'lucide-react';

const WRAP = 'flex flex-col items-center justify-center gap-3 p-6 text-center text-fg-faint';
const CTA = 'text-xs font-medium text-accent-strong hover:underline';

/** A record opened with no layout for its table. Owners/designers get the route
 *  that fixes it; everyone else gets the sentence that explains the blank. */
export function EmptyRecordLayout({ canFix, className = '' }) {
  return (
    <div className={className + ' ' + WRAP} data-empty="record-layout">
      <LayoutGrid size={48} strokeWidth={1} className="opacity-40" />
      <p className="text-sm">No layout configured for this record yet.</p>
      {canFix
        ? <Link to="/workspace/databases" className={CTA}>Set one up in Record layouts</Link>
        : <p className="text-xs">Ask whoever set up this panel to add one.</p>}
    </div>
  );
}

/** A page whose view carries no section at all. In Designer this is a normal
 *  starting point, so it reads as an invitation; in Live it is a page somebody
 *  published empty, and the reader needs to know it is not their mistake.
 *  T1809: `missing` = the page exists in NO namespace -- a menu entry whose page
 *  is gone. Outside Designer that must not read as "not built yet" (the maintainer
 *  2026-09-25). In Designer it stays an invitation: a page the designer just
 *  added to the menu has no file yet either, and it is theirs to build. */
export function EmptyPage({ editMode, missing = false }) {
  if (missing && !editMode) {
    return (
      <div className={WRAP} data-empty="page-missing">
        <LayoutTemplate size={48} strokeWidth={1} className="opacity-40" />
        <p className="text-sm">This page no longer exists.</p>
        <p className="text-xs">The menu still points to it. Ask whoever set up this panel to restore it or remove the entry.</p>
      </div>
    );
  }
  return (
    <div className={WRAP} data-empty="page">
      <LayoutTemplate size={48} strokeWidth={1} className="opacity-40" />
      {editMode ? (
        <>
          <p className="text-sm">This page is empty.</p>
          <p className="text-xs">Add a section, then drop a table, chart or counter into it.</p>
        </>
      ) : (
        <p className="text-sm">This page is still empty — nothing has been added to it yet.</p>
      )}
    </div>
  );
}

/** The nav with no client section, seen from Designer. The owner arrives here
 *  through the Start screen's Designer button, so this is the second thing they
 *  see and the first that looks broken if it says nothing. */
export function EmptySidebarNav({ onOpenSetup }) {
  return (
    <div className="px-3 py-4 text-center" data-empty="sidebar">
      <PanelLeft size={20} strokeWidth={1.5} className="mx-auto opacity-40" />
      <p className="text-2xs mt-2 opacity-70">No pages yet.</p>
      <button onClick={onOpenSetup} className="mt-1 text-2xs font-medium underline opacity-90 hover:opacity-100">
        Add the first one
      </button>
    </div>
  );
}
