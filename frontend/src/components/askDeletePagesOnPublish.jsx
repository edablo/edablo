// SPDX-License-Identifier: AGPL-3.0-or-later
// components/askDeletePagesOnPublish.jsx — T1859 S2.
//
// Deleting a nav section/subsection used to leave its pages behind as orphans:
// invisible, unopenable, and reported by Health as errors nobody could reach.
// This asks ONE question after the delete is already confirmed: should those
// pages go too? The maintainer's decision (2026-10-12): they go WITH THE NEXT PUBLISH,
// not now -- live still serves them until then. The server keeps the queue
// (`deletePagesOnPublish` on the sidebar save) and Publish executes it.
//
// Imperative on purpose: both nav writers (in-place SidebarNav menu, the Setup
// modal) need the same question at the moment of the gesture, and neither owns
// a place to mount a dialog. Escape and click-outside both answer "Keep pages",
// which is exactly the behaviour before this ticket -- the safe default.
import { createRoot } from 'react-dom/client';
import { Trash2 } from 'lucide-react';
import useEscapeKey from '../hooks/useEscapeKey';

function Dialog({ count, help, onAnswer }) {
  useEscapeKey(() => onAnswer(false), true);
  return (
    <div className="fixed inset-0 z-dialog flex items-center justify-center bg-backdrop"
      onMouseDown={() => onAnswer(false)} role="dialog" aria-modal="true" data-testid="ask-delete-pages">
      <div className="w-[400px] max-w-overlay rounded-2xl bg-surface shadow-modal" onMouseDown={e => e.stopPropagation()}>
        <div className="flex items-center gap-2 px-5 py-4 border-b border-line">
          <Trash2 size={18} className="text-danger" />
          <h2 className="text-sm font-semibold text-fg">
            Also delete {count} {count === 1 ? 'page' : 'pages'} when you publish?
          </h2>
        </div>
        <div className="px-5 py-4 space-y-2">
          <p className="text-sm text-fg-2">{help.short}</p>
          <p className="text-xs text-fg-faint">{help.long}</p>
        </div>
        <div className="flex justify-end gap-2 px-5 py-4 border-t border-line">
          <button type="button" data-testid="ask-delete-pages-keep" onClick={() => onAnswer(false)}
            className="px-3 py-1.5 text-sm rounded-lg text-fg-2 hover:bg-surface-2">Keep pages</button>
          <button type="button" data-testid="ask-delete-pages-yes" autoFocus onClick={() => onAnswer(true)}
            className="px-3 py-1.5 text-sm rounded-lg bg-danger text-white hover:brightness-95">Delete on publish</button>
        </div>
      </div>
    </div>
  );
}

/** Resolves true = queue the pages for deletion at Publish, false = keep them. */
export default async function askDeletePagesOnPublish(count) {
  if (!count) return false;
  // T2647: the help texts (90 kB) come with the question, not with every page. Without
  // them there is nothing to ask with, so the answer is the safe one: keep the pages.
  const help = await import('../help/registry').then(m => m.HELP['sidebar.deletePagesOnPublish'], () => null);
  if (!help) return false;
  return new Promise(resolve => {
    const host = document.createElement('div');
    document.body.appendChild(host);
    const root = createRoot(host);
    let done = false;
    const onAnswer = (yes) => {
      if (done) return;
      done = true;
      resolve(!!yes);
      // Unmount after this event finishes, not inside React's own handler.
      setTimeout(() => { root.unmount(); host.remove(); }, 0);
    };
    root.render(<Dialog count={count} help={help} onAnswer={onAnswer} />);
  });
}
