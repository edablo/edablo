// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/HeightModeControl.jsx
// AXIS: the WIDGET's height (Auto fits content / Fixed = dragged cap / Fill).
// NOT the height of a row -- that ladder is RowHeightControl.jsx next door.
// T80 S5: the shared "Widget height" Auto / Fixed toggle. One source so the
// control + copy stay identical across every list-like view config: table
// (DisplayTabs), kanban (KanbanDisplayCfg), list, gallery, miniatures.
//   Auto  -> autoHeight:true  (widget fits content, capped at the viewport)
//   Fixed -> autoHeight:false (drag the bottom edge to set heightCap px)
// i18n (T34 S2): builder-tenant chrome, namespace 'wcp'.
import { F } from "./PanelPrimitives";
import { useTranslation } from "react-i18next";
import { useContext } from "react";
import { FillModeCtx } from "../../context/FillModeContext";

// T1136 S2: Fill eligibility travels by context (provided around
// WidgetConfigPanel in InterfacePage) so no display cfg has to prop-drill it.
// T1591: the context moved to context/FillModeContext so a READER's page does
// not pull this designer control in just to render the provider. Re-exported
// here because this is where every consumer has always looked for it.
export { FillModeCtx };

export default function HeightModeControl({ c = {}, ch, defaultAuto = false, fullBleed = false, fillEligible = false, fillActive = false, onFillChange = null }) {
  const { t } = useTranslation('wcp');
  const fctx = useContext(FillModeCtx);
  const _fillActive = fillActive || !!fctx?.active;
  const _fillEligible = fillEligible || !!fctx?.eligible;
  const _onFill = onFillChange || fctx?.onChange || null;
  const auto = c.autoHeight ?? (c.widgetSize === 'XL' || c.maxHeight === 'XL' || defaultAuto);
  // T959 (T44 S5 parity with the table cfg): a full-bleed widget fills the
  // page, so Auto/Fixed does not apply -- the renderer ignores heightCap and
  // the canvas offers no resize handle. An inert toggle here read as a bug
  // ("Fixed cannot be resized in full bleed"), so show the same hint the
  // full-bleed table shows instead of the control.
  if (fullBleed) {
    return (
      <F label={t('heightMode.label')}>
        <p className="text-xs text-fg-faint leading-snug">{t('heightMode.fullBleedHint')}</p>
      </F>
    );
  }
  // T1136 S1: "Fill" is a widget-level flag (config.fillPage), written through
  // onFillChange (the widget-config channel), unlike Auto/Fixed which patch the
  // active view's typeConfig via ch(). Shown only when the host says the widget
  // is eligible (sole full-width widget in the last section) or already active.
  const showFill = !!_onFill && (_fillEligible || _fillActive);
  const segs = [
    { k: 'auto', on: _fillActive ? false : auto === true, click: () => { if (_fillActive) _onFill?.(false); ch({ autoHeight: true }); }, l: t('heightMode.auto') },
    { k: 'fixed', on: _fillActive ? false : auto === false, click: () => { if (_fillActive) _onFill?.(false); ch({ autoHeight: false }); }, l: t('heightMode.fixed') },
    ...(showFill ? [{ k: 'fill', on: _fillActive, click: () => _onFill?.(true), l: t('heightMode.fill') }] : []),
  ];
  return (
    <F label={t('heightMode.label')}>
      <div className="flex gap-1.5">
        {segs.map((r) => (
          <button key={r.k} onClick={r.click}
            className={'flex-1 py-1.5 text-xs font-medium rounded-lg border transition-colors ' + (r.on ? 'bg-accent-tint/10 text-accent border-accent' : 'bg-surface text-fg-faint border-line hover:border-accent/60')}>{r.l}</button>
        ))}
      </div>
      <p className="text-xs text-fg-faint leading-snug mt-1.5">{_fillActive ? t('heightMode.fillHint') : (auto ? t('heightMode.autoHint') : t('heightMode.fixedHint'))}</p>
    </F>
  );
}
