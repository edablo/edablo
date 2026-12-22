// SPDX-License-Identifier: AGPL-3.0-or-later
// components/globalSearch/PaletteResults.jsx
// T1535 S1 -- the groups above the record hits: PAGES and RECENT.
//
// ARIA: the whole palette is ONE listbox with ONE activedescendant, not a
// listbox per group. Groups are `role="group"` with their heading wired through
// aria-labelledby, which is what lets a screen reader say "Pages, 2 of 5"
// instead of restarting the count at every heading. That is the difference
// between a palette that is keyboard-operable and one that is keyboard-operable
// ALL THE WAY, which is what this ticket asked for.
//
// The rows are <div role="option">, not <button>: a button inside a listbox is
// announced as a button and steals the arrow keys back from the input, which
// still holds focus (roving activedescendant, not roving tabindex -- the user is
// typing, so focus must not leave the text field).
import { FileText, Clock, Plus, Repeat } from 'lucide-react';

// T1535 S2: an ACTION row wears a different glyph from a navigation row, because
// it is a different promise -- one takes you somewhere, the other says something
// will be created there. Same list, same keys, but the eye should not have to
// read the label to tell them apart.
// T1535 S3: a mode switch is a third promise again -- it neither takes you
// somewhere nor creates anything, it changes what the same page lets you do.
const ICON = { page: FileText, recent: Clock, action: Plus, mode: Repeat };

export default function PaletteResults({ sections, flat, active, setActive, go, listRef, t }) {
  if (!sections.length) return null;
  // The flat index is what the arrow keys walk, so each row has to know its own
  // place in it -- computed once here rather than recomputed per row.
  const indexOf = new Map(flat.map((it, i) => [it.key, i]));
  return (
    <div ref={listRef}>
      {sections.map(sec => (
        <div key={sec.key} role="group" aria-labelledby={'pal-h-' + sec.key}>
          <div id={'pal-h-' + sec.key}
            className="px-3 pt-2.5 pb-1 text-xs font-semibold text-fg-muted uppercase tracking-wide bg-canvas border-b border-line">
            {t('palette.' + sec.key)}
          </div>
          {sec.items.map(it => {
            const i = indexOf.get(it.key);
            const on = i === active;
            const Icon = ICON[it.kind] || FileText;
            return (
              <div
                key={it.key}
                id={'pal-' + it.key}
                data-pal-index={i}
                role="option"
                aria-selected={on}
                onMouseEnter={() => setActive(i)}
                onMouseDown={(e) => { e.preventDefault(); go(it); }}
                className={'w-full text-left px-3 py-2 text-sm cursor-pointer flex items-center gap-2 transition-colors '
                  + (on ? 'bg-accent-bg text-accent-strong' : 'text-fg hover:bg-accent-bg hover:text-accent-strong')}
              >
                <Icon size={12} className="text-fg-muted flex-shrink-0" />
                <span className="truncate flex-1 min-w-0">{it.label}</span>
                {it.context && <span className="text-xs text-fg-muted truncate max-w-[40%]">{it.context}</span>}
              </div>
            );
          })}
        </div>
      ))}
    </div>
  );
}
