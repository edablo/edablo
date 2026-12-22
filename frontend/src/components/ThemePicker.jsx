// SPDX-License-Identifier: AGPL-3.0-or-later
// components/ThemePicker.jsx — appearance picker (T209) + System/Dim/Soft/
// High-contrast (T219).
// Topbar icon opens a popover with:
//   - System (follows OS prefers-color-scheme live)
//   - Light group: Light, Soft (off-white)
//   - Dark group: Dark (graphite), Dim (soft dark), Black (AMOLED), Navy
//   - High contrast toggle (independent of the above — boosts line/muted-text
//     tokens for legibility; stays combinable with any appearance)
//   - Corners (T210) and Font (T211) are NOT here any more (T1923, the maintainer
//     2026-10-19): they are the tenant's look, set once by the designer in
//     Sidebar setup (components/SidebarSetupLook.jsx, state/tenantLook.js) and
//     the same for every reader. What stays is what really is personal.
//   - Display parameters (T975) are NOT here any more (T1885, the maintainer 2026-10-14):
//     they were tuning knobs for the developer, not a user preference. The
//     developer keeps the Topbar shortcut (Topbar.jsx, T979, dev/beta gate).
// State lives in ThemeContext: 'edablo_theme' (may be 'system') + 'edablo_theme_tone'
// + 'edablo_theme_light' + 'edablo_high_contrast'.
// Picking an appearance row closes the popover; High contrast keeps it open so
// the effect can be eyeballed and compared without reopening.
// Escape + click-outside per style guide.
import { useState, useCallback } from 'react';
import { Monitor, Check } from 'lucide-react';
import { useTheme } from '../context/ThemeContext';
import useEscapeKey from '../hooks/useEscapeKey';
import { MenuSurface, MenuLabel, MenuItem } from './MenuPrimitives';   // T1493: T963 -- the surface and the row have one source
import { useTranslation } from 'react-i18next';

// Swatch = a visually representative colour per appearance (preview cue, NOT
// always the literal near-black canvas hex — graphite/black/navy canvases are
// all near-luminance and read as identical tiny circles; these are lifted so
// every option stays distinguishable at a glance on any background).
const SYSTEM_OPTION = {
  id: 'system', label: 'System',
  swatch: 'linear-gradient(135deg, #f9fafb 50%, #1b1b1d 50%)', // edablo-lint-allow-literal (theme swatch data)
};
const LIGHT_OPTIONS = [
  { id: 'light', label: 'Light', swatch: '#f9fafb' }, // edablo-lint-allow-literal (theme swatch data)
  { id: 'soft',  label: 'Soft',  swatch: '#ececea' },
];
const DARK_OPTIONS = [
  { id: 'graphite', label: 'Dark',  swatch: '#52525b' }, // edablo-lint-allow-literal (theme swatch data)
  { id: 'dim',      label: 'Dim',   swatch: '#3d4048' },
  { id: 'black',    label: 'Black', swatch: '#000000' }, // edablo-lint-allow-literal (theme swatch data)
  { id: 'navy',     label: 'Navy',  swatch: '#1e3a8a' },
];

export default function ThemePicker() {
  const { t: tc } = useTranslation('common');   // T2295: chrome labels
  const {
    theme, themePref, tone, lightVariant, highContrast,
    setAppearance, setHighContrast,
  } = useTheme();
  const [open, setOpen] = useState(false);

  const close = useCallback(() => setOpen(false), []);
  useEscapeKey(close, open);

  const active = themePref === 'system'
    ? 'system'
    : (theme === 'light' ? (lightVariant === 'soft' ? 'soft' : 'light') : tone);

  const pick = (id) => {
    setAppearance(id);
    close();
  };

  // T1493: the row is MenuItem now. Two visible changes, both the app norm
  // arriving here rather than taste: the active row loses its `bg-accent-tint/10`
  // wash for the T239 left rule + accent text, and the label goes from text-sm to
  // the menu's text-xs. The radio semantics stay -- MenuItem forwards role and
  // aria-checked to its button, which is what a screen reader needs to announce
  // this as a choice rather than a list of commands.
  const Row = ({ opt }) => {
    const isActive = active === opt.id;
    return (
      <MenuItem
        key={opt.id}
        role="menuitemradio"
        aria-checked={isActive}
        active={isActive}
        onClick={() => pick(opt.id)}
        right={isActive ? <Check size={14} className="flex-shrink-0" /> : null}
        iconNode={<span aria-hidden="true" className="w-4 h-4 rounded-full border border-line-2 flex-shrink-0" style={{ background: opt.swatch }} />}
      >
        {opt.label}
      </MenuItem>
    );
  };

  // T220: the trigger is now a permanent Monitor (appearance) icon. The menu
  // does more than light/dark toggling (System, tones, contrast), so a fixed "settings"-style glyph reads better than a Sun/Moon that
  // implied a simple toggle. (Sun/Moon/System-aware icon dropped.)

  return (
    <div className="relative flex-shrink-0">
      <button
        onClick={() => (open ? close() : setOpen(true))}
        title={tc('chrome.appearance')}
        aria-label={tc('chrome.appearance')}
        aria-haspopup="menu"
        aria-expanded={open}
        className="p-1.5 rounded-lg text-fg-muted hover:bg-surface-2 transition-colors"
      >
        <Monitor size={16} />
      </button>

      {open && (
        <>
          {/* click-outside backdrop */}
          <div className="fixed inset-0 z-[9000]" onClick={close} />
          <MenuSurface
            role="menu"
            aria-label={tc('chrome.appearance')}
            className="absolute right-0 top-full mt-1.5 z-[9001] w-52 max-h-[80vh] overflow-y-auto"
          >
            <MenuLabel className="pt-1.5 select-none">{tc('chrome.appearance')}</MenuLabel>
            <Row opt={SYSTEM_OPTION} />

            <MenuLabel className="pt-1.5 select-none">Light</MenuLabel>
            {LIGHT_OPTIONS.map(opt => <Row key={opt.id} opt={opt} />)}

            <MenuLabel className="pt-1.5 select-none">Dark</MenuLabel>
            {DARK_OPTIONS.map(opt => <Row key={opt.id} opt={opt} />)}

            {/* T219: High contrast — independent of the appearance above;
                combinable with any of it. Stays open on toggle (compare live). */}
            <div className="mt-1 px-3 pt-2 pb-2 border-t border-line">
              <label className="flex items-center justify-between gap-2.5 cursor-pointer select-none">
                <span className="text-sm text-fg-2">High contrast</span>
                <input
                  type="checkbox"
                  checked={highContrast}
                  onChange={e => setHighContrast(e.target.checked)}
                  aria-label="High contrast"
                  className="edablo-checkbox w-4 h-4 flex-shrink-0 cursor-pointer"
                />
              </label>
            </div>

          </MenuSurface>
        </>
      )}
    </div>
  );
}
