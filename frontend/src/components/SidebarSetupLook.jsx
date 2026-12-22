// SPDX-License-Identifier: AGPL-3.0-or-later
// components/SidebarSetupLook.jsx -- the tenant's LOOK rows of Sidebar setup:
// accent colour (T938, moved here verbatim from SidebarSetupModal), corner
// roundness and UI font (T1923).
//
// T1923 (the maintainer, 2026-10-19): corners and font used to be each reader's choice in
// the Appearance menu. They are now one value per tenant, set here by the
// designer and applied for every user (state/tenantLook.js). Stored in the same
// full_config.json as the accent, so they travel with Publish like the rest of
// the nav. A tenant that never chose gets the defaults: corners 50 (half of the
// stock rounding) and Inter.
//
// Every change updates the draft AND fires the live preview, the same contract
// as the accent: the app re-renders around the dialog at once, and only the save
// on close makes it the tenant's value.
//
// The accent row lives here, not in the modal, because SidebarSetupModal sits on
// its function-size cap and the three rows are one subject -- how the tenant's
// interface looks.
import { SIDEBAR_COLOR_MAP, SIDEBAR_COLOR_ROW, ACCENT_COLOR_IDS } from './sidebarColors';
import { DEFAULT_RADIUS, normRadius, normFont, previewTenantLook } from '../state/tenantLook';
import FontField from './FontField';

export default function SidebarSetupLook({ draft, setDraft }) {
  const radius = draft.radius == null ? DEFAULT_RADIUS : normRadius(draft.radius);
  const font = normFont(draft.font);
  const setLook = (patch) => { setDraft(prev => ({ ...prev, ...patch })); previewTenantLook(patch); };
  return (
    <>
      {/* T938: OPTIONAL accent override -- a curated, well-readable subset
          (ACCENT_COLOR_IDS). Swatches render the row's `.dark` shade because
          that IS the light-mode accent (T761). Inherit is a FIRST-CLASS
          OPTION inside the choice row: a labeled cell spanning 4 grid
          columns ("Same as sidebar", ringed while active) sits before the
          12 swatches -- picking inheritance is the same gesture as picking
          a colour. v2 stacked the colour label over a reset button and it
          read as one caption ("Pink / Same as sidebar" -- owner feedback);
          the right-hand echo therefore shows the colour label ONLY when a
          custom accent is picked. Clicks update the draft AND fire the
          live-preview event -- the Sidebar effect re-derives --accent*
          instantly while the sidebar chrome itself stays on globalColor. */}
      <div className="flex items-start gap-3 mt-2 pt-2 border-t border-line">
        <span className="text-xs font-medium text-fg-muted flex-shrink-0 pt-1">Accent color:</span>
        <div className="grid gap-1.5 flex-1 min-w-0"
          style={{ gridTemplateColumns: `repeat(${SIDEBAR_COLOR_ROW}, minmax(0, 1fr))` }}>
          <button key="__same" title="Accent follows the sidebar colour"
            onClick={() => { setDraft(prev => ({ ...prev, accentColor: null })); window.dispatchEvent(new CustomEvent('edablo:accent-changed', { detail: null })); }}
            className={'col-span-4 rounded-lg border px-1 text-2xs font-medium leading-tight ' + (!draft.accentColor ? 'ring-2 ring-accent border-transparent text-accent' : 'border-line text-fg-muted hover:bg-canvas')}>
            Same as sidebar
          </button>
          {ACCENT_COLOR_IDS.map(id => {
            const c = SIDEBAR_COLOR_MAP[id];
            if (!c) return null;
            return (
              <button key={id} title={c.label}
                onClick={() => { setDraft(prev => ({ ...prev, accentColor: id })); window.dispatchEvent(new CustomEvent('edablo:accent-changed', { detail: id })); }}
                className={'w-full aspect-square rounded-lg border ' + (draft.accentColor === id ? 'ring-2 ring-accent border-transparent' : 'border-line')}
                style={{ background: c.dark }} />
            );
          })}
        </div>
        <span className="text-2xs text-fg-faint flex-shrink-0 pt-1 w-16 text-right">{draft.accentColor ? SIDEBAR_COLOR_MAP[draft.accentColor]?.label : ''}</span>
      </div>
      {/* T1923: corner roundness, 0 sharp .. 100 stock. Every corner in the app
          multiplies by --radius-factor, so dragging re-rounds the app behind
          this dialog live. The swatch shows one 8px corner at the value. */}
      <div className="flex items-center gap-3 mt-2 pt-2 border-t border-line">
        <span className="text-xs font-medium text-fg-muted flex-shrink-0">Corners:</span>
        <span
          aria-hidden="true"
          className="w-4 h-4 border border-line-2 bg-surface-2 flex-shrink-0"
          style={{ borderRadius: 'calc(8px * var(--radius-factor, 1))' }}
        />
        <input
          type="range" min={0} max={100} step={5}
          value={radius}
          onChange={e => setLook({ radius: Number(e.target.value) })}
          aria-label="Corner roundness"
          className="edablo-range flex-1 min-w-0 cursor-pointer"
        />
        <span className="text-2xs text-fg-faint flex-shrink-0 w-16 text-right">
          {radius === DEFAULT_RADIUS ? 'Default' : radius + '%'}
        </span>
      </div>
      {/* T1923: the tenant's UI font -- same chooser the Appearance menu had. */}
      <div className="flex items-start gap-3 mt-2 pt-2 border-t border-line">
        <span className="text-xs font-medium text-fg-muted flex-shrink-0 pt-1">Font:</span>
        <FontField value={font} onChange={id => setLook({ font: id })} />
        <span className="w-16 flex-shrink-0" aria-hidden="true" />
      </div>
    </>
  );
}
