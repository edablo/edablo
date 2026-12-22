// SPDX-License-Identifier: AGPL-3.0-or-later
// components/ShortcutsModal.jsx
// T1535 S1 -- the "?" cheat sheet. Opened by pressing ? anywhere outside a text
// field; there was no such screen before (grep for `key === '?'` returned 0 at
// the audit), while the shortcuts themselves have existed for months.
//
// ⚠ EVERY LINE BELOW WAS READ OUT OF THE CODE THAT IMPLEMENTS IT, not collected
// from memory or from what a panel of this kind usually has. A cheat sheet is a
// promise in the most literal sense -- the reader will press the key -- and one
// wrong row is worse than a missing screen, because a missing screen sends
// people to ask and a wrong row sends them to doubt their keyboard. Each entry
// carries the file that owns it; if you add a row, add the reference with it.
//
// Deliberately NOT listed: per-cell arrow navigation (hooks/useCellSelection)
// and the CAD viewers' own keys. They are real, but they are surface-specific
// and this sheet claims to be global -- a global sheet that silently means
// "only in a table" is the same broken promise one level down.
import { useEffect, useState } from 'react';
import portal from '../utils/portal';
import { Keyboard, X } from 'lucide-react';
import useEscapeKey from '../hooks/useEscapeKey';
import { Z } from '../constants';   // T1600: the layer scale -- a name, never a number

// key = i18n suffix, keys = what to press. The mod symbol is resolved at render.
// ⚠ These ids are COMPUTED into t('shortcuts.' + id), so test_i18n_locales cannot
// see them from source (it reports such keys as "not checkable"). Every id below
// must therefore exist in ALL five locales by hand -- a missing one renders the
// raw key on screen and no gate will say so. Same for palette.<section> in
// PaletteResults. The row id `close` is the Escape ROW; the dialog's own X uses
// `shortcuts.dismiss`, because one key cannot mean both.
const ROWS = [
  { id: 'palette',   keys: ['MOD', 'K'] },              // components/GlobalSearch.jsx
  { id: 'shortcuts', keys: ['?'] },                     // this file
  { id: 'undo',      keys: ['MOD', 'Z'] },              // state/undoStore.js (global; skipped while typing)
  { id: 'redo',      keys: ['MOD', 'Shift', 'Z'] },     // state/undoStore.js
  { id: 'find',      keys: ['MOD', 'F'] },              // components/table/TableOverlays.jsx
  { id: 'close',     keys: ['Esc'] },                   // hooks/useEscapeKey.js (stacked: topmost wins)
  { id: 'move',      keys: ['↑', '↓'] },                // components/globalSearch/usePalette.js
  { id: 'open',      keys: ['Enter'] },                 // components/globalSearch/usePalette.js
];

// Opens itself on "?" so no other component has to carry the listener. Skipped
// while typing -- "?" is a character, and a cheat sheet that hijacks it inside a
// search box would take away the ability to search for one.
export function useShortcutsHotkey() {
  const [open, setOpen] = useState(false);
  useEffect(() => {
    const h = (e) => {
      if (e.key !== '?' || e.ctrlKey || e.metaKey || e.altKey) return;
      const el = document.activeElement;
      const tag = el && el.tagName;
      if (tag === 'INPUT' || tag === 'TEXTAREA' || (el && el.isContentEditable)) return;
      e.preventDefault();
      setOpen(true);
    };
    document.addEventListener('keydown', h);
    return () => document.removeEventListener('keydown', h);
  }, []);
  return [open, setOpen];
}

const Key = ({ children }) => (
  <kbd className="px-1.5 py-0.5 rounded-lg border border-line bg-canvas text-xs font-medium text-fg-2">{children}</kbd>
);

export default function ShortcutsModal({ onClose, t }) {
  useEscapeKey(onClose);
  // Mac shows the command glyph; everything else shows the LOCALE's name for the
  // key -- German keyboards say Strg, and the existing translations already do
  // ("Suchen (Strg+K)"), so hard-coding "Ctrl" would have contradicted the
  // tooltip two pixels away. The platform test is the SAME one GlobalSearch's
  // handler makes (ctrlKey || metaKey), so the sheet cannot name a key the
  // handler does not accept.
  const isMac = typeof navigator !== 'undefined' && /Mac|iPhone|iPad/.test(navigator.platform || '');
  const mod = isMac ? '⌘' : t('shortcuts.mod');
  return portal(
    // Z.dialog, not a hand-picked number: this sheet may be opened from ON TOP
    // of another dialog (? works anywhere), so its layer has to be the named one
    // that already answers "what can be on screen at the same time".
    <div className="fixed inset-0 flex items-center justify-center bg-backdrop" style={{ zIndex: Z.dialog }} onMouseDown={onClose}>
      <div className="w-[420px] max-w-overlay rounded-2xl bg-surface shadow-modal overflow-hidden"
           role="dialog" aria-modal="true" aria-label={t('shortcuts.title')}
           onMouseDown={e => e.stopPropagation()}>
        <div className="flex items-center justify-between px-5 py-4 border-b border-line">
          <div className="flex items-center gap-2">
            <Keyboard size={16} className="text-accent" />
            <span className="text-sm font-semibold text-fg">{t('shortcuts.title')}</span>
          </div>
          <button onClick={onClose} aria-label={t('shortcuts.dismiss')} className="p-1 rounded-lg text-fg-faint hover:text-fg hover:bg-surface-2">
            <X size={16} />
          </button>
        </div>
        <div className="px-5 py-3">
          {ROWS.map(r => (
            <div key={r.id} className="flex items-center justify-between gap-3 py-1.5">
              <span className="text-sm text-fg-2 min-w-0 truncate">{t('shortcuts.' + r.id)}</span>
              <span className="flex items-center gap-1 flex-shrink-0">
                {r.keys.map((k, i) => <Key key={i}>{k === 'MOD' ? mod : k}</Key>)}
              </span>
            </div>
          ))}
        </div>
        <div className="px-5 py-2.5 text-xs text-fg-muted border-t border-line bg-canvas">
          {t('shortcuts.note')}
        </div>
      </div>
    </div>
  );
}
