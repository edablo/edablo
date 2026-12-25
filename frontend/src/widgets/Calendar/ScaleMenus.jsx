// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Calendar/ScaleMenus.jsx -- the two toolbar dropdowns of the calendar: the time
// scale (T278) and the weekend mode (T284). Carved out of index.jsx by T2608, unchanged,
// to pay for the hour grid under the file-size ratchet: both are render-only, read nothing
// the grid owns, and take their state from useToolbarPopovers / useCalendarScale.
import { Check } from 'lucide-react';
import portal from '../../utils/portal';
import { CUSTOMW_MAX, CUSTOMW_MIN, CUSTOM_MAX, CUSTOM_MIN, SCALE_ORDER, WKND_MODES } from './constants';

export default function ScaleMenus({ t, pop, scale, setScale, customDays, customWeeks, weekendMode, setWeekend }) {
  const { scaleMenu, setScaleMenu, customDraft, setCustomDraft, customWDraft, setCustomWDraft,
    applyCustom, applyCustomWeeks, wkndMenu, setWkndMenu } = pop;
  return (
    <>
    {/* T278 scale menu -- portalled for the same clipping reason as the day
        popover; a real backdrop element so outside-click cannot race the
        button. Sits BELOW the day popover / context menu z-wise: picking a
        scale repaints the grid, which closes those anyway. */}
    {scaleMenu && portal(
      <div className="fixed inset-0 z-[70]" onMouseDown={() => setScaleMenu(null)}>
        <div className="absolute bg-surface border border-line rounded-lg shadow-menu py-1"
          style={{ left: scaleMenu.x, top: scaleMenu.y, width: 208 }}
          onMouseDown={(e) => e.stopPropagation()}>
          {SCALE_ORDER.map((s) => (
            <button key={s} type="button" onClick={() => { setScale(s); setScaleMenu(null); }}
              className="w-full flex items-center justify-between gap-2 px-3 py-1.5 text-xs text-fg-2 hover:bg-surface-2 text-left">
              <span>{t('calendar.scaleMenu.' + s)}</span>
              {scale === s && <Check size={14} className="text-accent" />}
            </button>
          ))}
          {/* T278b/T278c: the number alone said neither the unit nor which
              unit was meant, so Custom is two rows now -- each with its own
              inline count and a translatable unit after it. A row reads as
              one sentence ("Custom [4] days") and matches the toolbar label.
              Days cap at 6 and weeks at 12: past six columns a day strip is
              unreadable and what you actually want is the week scale. */}
          <div className={'flex items-center justify-between gap-2 px-3 py-1.5 text-xs ' + (scale === 'custom' ? 'text-accent' : 'text-fg-2')}>
            <button type="button" className="flex-1 text-left hover:text-accent"
              onClick={() => applyCustom(null, true)}>
              {t('calendar.scaleMenu.custom')}
            </button>
            <input type="number" min={CUSTOM_MIN} max={CUSTOM_MAX}
              value={customDraft ?? String(customDays)}
              onChange={(e) => setCustomDraft(e.target.value)}
              onBlur={() => { if (customDraft != null) applyCustom(customDraft, false); }}
              onKeyDown={(e) => { if (e.key === 'Enter') applyCustom(customDraft, true); }}
              className="w-12 px-1 py-0.5 text-xs border border-line rounded-lg bg-surface text-fg-2 text-center"
              aria-label={t('calendar.scaleMenu.customDays')} />
            <span className="text-fg-faint shrink-0">{t('calendar.scaleMenu.customUnit')}</span>
          </div>
          <div className={'flex items-center justify-between gap-2 px-3 py-1.5 text-xs ' + (scale === 'customWeeks' ? 'text-accent' : 'text-fg-2')}>
            <button type="button" className="flex-1 text-left hover:text-accent"
              onClick={() => applyCustomWeeks(null, true)}>
              {t('calendar.scaleMenu.customWeeks')}
            </button>
            <input type="number" min={CUSTOMW_MIN} max={CUSTOMW_MAX}
              value={customWDraft ?? String(customWeeks)}
              onChange={(e) => setCustomWDraft(e.target.value)}
              onBlur={() => { if (customWDraft != null) applyCustomWeeks(customWDraft, false); }}
              onKeyDown={(e) => { if (e.key === 'Enter') applyCustomWeeks(customWDraft, true); }}
              className="w-12 px-1 py-0.5 text-xs border border-line rounded-lg bg-surface text-fg-2 text-center"
              aria-label={t('calendar.scaleMenu.customWeeksCount')} />
            <span className="text-fg-faint shrink-0">{t('calendar.scaleMenu.customWeeksUnit')}</span>
          </div>
        </div>
      </div>, document.body)}

    {/* T284 weekend menu -- the weekend modes' own dropdown (they lived in
        the scale menu until the designer locks made the axes independent).
        Same portal + backdrop mechanics as the scale menu above. */}
    {wkndMenu && portal(
      <div className="fixed inset-0 z-[70]" onMouseDown={() => setWkndMenu(null)}>
        <div className="absolute bg-surface border border-line rounded-lg shadow-menu py-1"
          style={{ left: wkndMenu.x, top: wkndMenu.y, width: 190 }}
          onMouseDown={(e) => e.stopPropagation()}>
          {WKND_MODES.map((m) => (
            <button key={m} type="button" onClick={() => { setWeekend(m); setWkndMenu(null); }}
              className="w-full flex items-center justify-between gap-2 px-3 py-1.5 text-xs text-fg-2 hover:bg-surface-2 text-left">
              <span>{t('calendar.weekend.' + m)}</span>
              {weekendMode === m && <Check size={14} className="text-accent" />}
            </button>
          ))}
        </div>
      </div>, document.body)}
    </>
  );
}
