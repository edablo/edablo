// SPDX-License-Identifier: AGPL-3.0-or-later
// components/FontField.jsx -- the UI font chooser (T211/T967/T1885), as a field.
//
// Moved out of ThemePicker in T1923, when the font stopped being each reader's
// preference and became the tenant's look (state/tenantLook.js): the chooser now
// lives in Sidebar setup, where only the designer reaches it. The control itself
// is unchanged:
//   * ONE field showing the current face in its own face, with a chevron
//     (T1885, the maintainer 2026-10-14: the standing list took most of the popover);
//   * the list unfolds under it -- a search box over grouped rows (T967: at
//     thirty faces a flat list stopped being scannable), each row rendered in
//     its own face; typing hides the group headers, which are noise once you
//     are filtering;
//   * a pick applies at once and folds the list; the field above is the
//     confirmation. Escape folds the list FIRST (the escape stack runs the
//     topmost handler), so whoever opened it by mistake does not lose the
//     dialog around it.
// The list comes from the font registry, so a face added with `edablo-font add`
// shows up here without anyone editing this file.
import { useState, useCallback, useMemo } from 'react';
import { Check, ChevronDown } from 'lucide-react';
import { FONTS, FONT_GROUPS, FONT_STACKS } from '../theme/fonts';
import useEscapeKey from '../hooks/useEscapeKey';

export default function FontField({ value, onChange }) {
  const [fontQuery, setFontQuery] = useState('');
  const [fontOpen, setFontOpen] = useState(false);

  // Grouped while browsing, one flat block of hits while filtering. Empty
  // groups are dropped so a search never leaves a header over nothing.
  const fontSections = useMemo(() => {
    const q = fontQuery.trim().toLowerCase();
    if (q) {
      const hits = FONTS.filter(f => f.label.toLowerCase().includes(q));
      return hits.length ? [{ id: 'hits', label: 'Results', items: hits }] : [];
    }
    return FONT_GROUPS
      .map(g => ({ ...g, items: FONTS.filter(f => f.group === g.id) }))
      .filter(g => g.items.length);
  }, [fontQuery]);
  const foldFonts = useCallback(() => { setFontOpen(false); setFontQuery(''); }, []);
  useEscapeKey(foldFonts, fontOpen);
  const currentFont = FONTS.find(f => f.id === value);
  const pickFont = (id) => { onChange(id); foldFonts(); };

  return (
    <div className="flex-1 min-w-0">
      <button
        type="button"
        onClick={() => setFontOpen(o => !o)}
        aria-haspopup="listbox"
        aria-expanded={fontOpen}
        aria-label="Font"
        data-font-trigger="1"
        className="w-full flex items-center gap-2 px-2 py-1 text-sm text-left rounded-lg bg-surface-2 border border-line-2 text-fg-2 hover:border-accent focus:outline-none focus-visible:border-accent"
      >
        <span className="flex-1 truncate" style={{ fontFamily: FONT_STACKS[value] }}>
          {currentFont ? currentFont.label : value}
        </span>
        <ChevronDown
          size={14}
          className={`flex-shrink-0 text-fg-faint transition-transform ${fontOpen ? 'rotate-180' : ''}`}
        />
      </button>
      {fontOpen && (
        <div data-font-list="1" className="mt-1.5 rounded-lg border border-line">
          <div className="p-1.5">
            <input
              type="text"
              autoFocus
              value={fontQuery}
              onChange={e => setFontQuery(e.target.value)}
              placeholder="Search fonts"
              aria-label="Search fonts"
              className="w-full px-2 py-1 text-sm rounded-lg bg-surface-2 border border-line-2 text-fg-2 placeholder:text-fg-faint focus:outline-none focus:border-accent"
            />
          </div>
          <div className="max-h-56 overflow-y-auto" role="listbox" aria-label="Fonts">
            {fontSections.length === 0 && (
              <div className="px-3 py-2 text-sm text-fg-faint">No font by that name.</div>
            )}
            {fontSections.map(section => (
              <div key={section.id}>
                {!fontQuery.trim() && (
                  <div className="px-3 pt-1.5 pb-0.5 text-2xs font-medium uppercase tracking-wide text-fg-faint select-none">
                    {section.label}
                  </div>
                )}
                {section.items.map(f => {
                  const isActive = value === f.id;
                  // T1885: the selected row is marked by the check and the
                  // accent text ONLY. The dark frame a tester saw was the
                  // browser's focus outline left on the row after the click --
                  // suppressed here, with a wash on keyboard focus so the
                  // keyboard still has a cursor.
                  return (
                    <button
                      key={f.id}
                      type="button"
                      role="option"
                      aria-selected={isActive}
                      onClick={() => pickFont(f.id)}
                      className={`w-full flex items-center gap-2.5 px-3 py-1.5 text-sm text-left transition-colors outline-none focus:outline-none focus-visible:bg-surface-2 ${
                        isActive ? 'text-accent' : 'text-fg-2 hover:bg-surface-2'
                      }`}
                    >
                      <span
                        aria-hidden="true"
                        className="w-4 text-xs leading-none text-fg-muted flex-shrink-0 text-center"
                        style={{ fontFamily: FONT_STACKS[f.id] }}
                      >Aa</span>
                      <span className="flex-1 truncate" style={{ fontFamily: FONT_STACKS[f.id] }}>{f.label}</span>
                      {/* Three faces carry no capital sharp S. German spells
                          that word STRASSE just as correctly, so this is a
                          note rather than a warning -- but a German tenant
                          should read it here, not discover it later. */}
                      {f.noEszett && (
                        <span
                          className="text-2xs text-fg-faint flex-shrink-0"
                          title="This face has no capital form of the German letter ß"
                        >no capital ß</span>
                      )}
                      {isActive && <Check size={14} className="flex-shrink-0" />}
                    </button>
                  );
                })}
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
