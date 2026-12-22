// SPDX-License-Identifier: AGPL-3.0-or-later
// components/ActionButton.jsx
// E2 (action buttons), slice 1. Renders a single widget-level action button and
// runs it through useActions. Concerns kept here: style variant, lucide icon
// (reuses IconDisplay), client-side role hide (cosmetic only -- the server
// re-checks the role on every run), optional confirm dialog (Escape + click-
// outside -- components/ConfirmDialog), and the pending/disabled state.
//
// The button definition is the same object the server reads from the page
// config: { buttonId, label, icon, style, roles, confirm:{required,message},
// action:{kind,...} }.

import { useState, useRef } from 'react';
import { ACCENT } from '../constants';
import { useAuth } from '../context/AuthContext';
import { canPressButton } from '../utils/roles';
import IconDisplay from './IconDisplay';
import { BUTTON_FILLS } from '../utils/buttonColors';   // T1935: one table for renderer + designer swatches
import ConfirmDialog from './ConfirmDialog';   // T1927 dialog, shared since T1963

// Color palette (synced with ButtonsTab BTN_COLORS).
// Keys are color IDs; each entry has the inline-style values used for the button.
const COLOR_STYLES = {
  gray:   { background: 'var(--surface-2)', color: 'var(--fg-2)', border: '1px solid var(--line-2)', '--hover-bg': 'var(--line)' },
  orange: { background: ACCENT, color: 'var(--accent-fg)', border: '1px solid transparent', '--hover-bg': '#e06d12' }, // edablo-lint-allow-literal (button colour variants: data)
  // T1935: blue/green/red/purple come from utils/buttonColors (darker, AA-legible).
  ...Object.fromEntries(Object.entries(BUTTON_FILLS).map(([id, f]) => [id,
    { background: f.bg, color: '#ffffff', border: '1px solid transparent', '--hover-bg': f.hover }])), // edablo-lint-allow-literal (button colour variants: data)
  dark:   { background: '#1e293b', color: '#ffffff', border: '1px solid transparent', '--hover-bg': '#0f172a' }, // edablo-lint-allow-literal (button colour variants: data)
};
// Compat: old style values -> color id
const STYLE_TO_COLOR_ID = { primary: 'orange', secondary: 'gray', danger: 'red' };
function resolveColorStyle(button) {
  const id = button.color || STYLE_TO_COLOR_ID[button.style] || 'gray';
  return COLOR_STYLES[id] || COLOR_STYLES.gray;
}

export default function ActionButton({ button, onRun, pending = false, context = {} }) {
  const { user } = useAuth();
  const [confirming, setConfirming] = useState(false);
  const btnRef = useRef(null);

  if (!button) return null;
  // Client-side role hide (cosmetic; the server enforces on run). T917: the same
  // {visibleTo, ownerOnly} predicate every widget/section gate uses -- a button's
  // `roles` IS its visibleTo, empty => everyone, owner always sees (and View-As
  // narrows, because rolesOf reads the previewed slot).
  if (!canPressButton(button, user)) return null;

  const colorStyle = resolveColorStyle(button);
  const needsConfirm = !!(button.confirm && button.confirm.required);

  const fire = () => { onRun?.(button, context); };
  const onClick = () => {
    if (pending) return;
    if (needsConfirm) setConfirming(true);
    else fire();
  };

  return (
    <>
      <button
        ref={btnRef}
        onClick={onClick}
        disabled={pending}
        title={button.label || ''}
        // T1935: the fill rides on CSS variables so the class can swap it on hover.
        // `--hover-bg` sat in COLOR_STYLES from the start, but an inline
        // `background` outranks any :hover rule, so it was never visible.
        style={{ '--btn-bg': colorStyle.background, '--hover-bg': colorStyle['--hover-bg'], color: colorStyle.color, border: colorStyle.border }}
        className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-xs font-medium transition-colors whitespace-nowrap bg-[var(--btn-bg)] enabled:hover:bg-[var(--hover-bg)] disabled:opacity-50 disabled:cursor-not-allowed"
      >
        {button.icon && <IconDisplay iconName={button.icon} size={14} className="shrink-0" />}
        {button.label && <span>{button.label}</span>}
      </button>
      {confirming && (
        <ConfirmDialog
          message={button.confirm?.message}
          onCancel={() => setConfirming(false)}
          onConfirm={() => { setConfirming(false); fire(); }}
        />
      )}
    </>
  );
}
