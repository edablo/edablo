// SPDX-License-Identifier: AGPL-3.0-or-later
import { CB_ICONS, CB_COLORS, CB_DEFAULT_STYLE, CB_FILLED_IDS } from './checkboxStyles';

// Generic icon-grid picker (icons × 10 colours).
// Use with defaults for checkboxes, or pass icons=RATING_ICONS / defaultStyle=RATING_DEFAULT_STYLE for rating.
// Rendered INLINE by its host, not in a portal: the only caller is
// fieldEditor/optionsPanels.jsx (BooleanOptions / RatingOptions), which sits in
// the body of FieldEditorModal. So it owns no dismissal of its own -- Escape and
// click-outside belong to that host modal.
export default function CheckboxStylePicker({ value, onChange, icons = CB_ICONS, defaultStyle = CB_DEFAULT_STYLE, title = 'Checkbox style' }) {
  const cur = value ?? defaultStyle;
  return (
    <div style={{ padding: '8px 10px' }} onMouseDown={e => e.stopPropagation()}>
      <div className="text-2xs" style={{ color: 'var(--fg-faint)', marginBottom: 6, fontWeight: 500,
                    letterSpacing: '0.03em', textTransform: 'uppercase' }}>
        {title}
      </div>
      {/* T2478: one row per colour, the columns SHARE the width. Fixed 22px cells
          stopped fitting the 460px editor once the pool reached 20 glyphs. */}
      <div style={{ display: 'grid',
                    gridTemplateColumns: `repeat(${icons.length}, minmax(0, 1fr))`,
                    gap: 1 }}>
        {CB_COLORS.map(col =>
          icons.map(ico => {
            const sel = cur.icon === ico.id && cur.color === col.id;
            const fill = CB_FILLED_IDS.has(ico.id);
            return (
              <button
                key={`${ico.id}-${col.id}`}
                onClick={() => onChange({ icon: ico.id, color: col.id })}
                title={`${ico.id} / ${col.id}`}
                style={{
                  minWidth: 0, height: 22,
                  display: 'flex', alignItems: 'center', justifyContent: 'center',
                  borderRadius: 'calc(8px * var(--radius-factor, 1))',
                  border: sel ? '2px solid var(--accent)' : '2px solid transparent',
                  background: sel ? 'rgba(249,115,22,0.07)' : 'none',
                  cursor: 'pointer', padding: 0, boxSizing: 'border-box',
                }}
              >
                <ico.Component size={14} color={col.active}
                  fill={fill ? col.active : 'none'} strokeWidth={2.5} />
              </button>
            );
          })
        )}
      </div>
    </div>
  );
}
