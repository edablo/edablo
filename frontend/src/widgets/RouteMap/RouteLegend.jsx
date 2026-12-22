// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/RouteMap/RouteLegend.jsx
// T2123: what the pin colours mean. The fill and the outline each come from a select field's
// option colours (colorRules.backgroundField / leftBorderField); this lists those options so a
// pin is readable without opening it. Absent when neither channel is a field.
import { useTranslation } from 'react-i18next';
import { brHex } from '../../components/table/columnHelpers';
import { pinFill } from './pinColors';   // T2127: the dot shows the colour the pin wears

function entries(fieldId, schemaMap) {
  const f = fieldId ? schemaMap?.[fieldId] : null;
  if (!f?.title) return null;
  const opts = (f.options ?? []).filter(o => o.title && brHex(o.color));
  return opts.length ? { title: f.title, opts } : null;
}

// T2151: the legend as data, so the printed map says the same as the screen.
export function routeLegendGroups(colorRules, schemaMap) {
  return [['fill', entries(colorRules?.backgroundField, schemaMap)], ['ring', entries(colorRules?.leftBorderField, schemaMap)]]
    .filter(([, g]) => g)
    .map(([kind, g]) => ({ kind, title: g.title, opts: g.opts.map(o => ({ title: o.title, color: pinFill(brHex(o.color)) })) }));
}

export default function RouteLegend({ colorRules, schemaMap }) {
  const { t } = useTranslation('table');
  const fill = entries(colorRules?.backgroundField, schemaMap);
  const ring = entries(colorRules?.leftBorderField, schemaMap);
  if (!fill && !ring) return null;
  const both = !!(fill && ring);
  const group = (g, kind) => g && (
    <div key={kind} className="px-2 py-1.5 border-b border-line">
      <div className="text-2xs text-fg-muted mb-1">{both ? (kind === 'fill' ? t('routeLegend.pinColour') : t('routeLegend.pinOutline')) : t('routeLegend.pinColour')}: {g.title}</div>
      <div className="flex flex-wrap gap-x-3 gap-y-1">
        {g.opts.map(o => (
          <span key={o.title} className="inline-flex items-center gap-1 text-xs text-fg-2">
            <span className="inline-block w-3 h-3 rounded-full shrink-0"
              style={kind === 'fill' || !both
                ? { background: pinFill(brHex(o.color)) }
                : { border: '2px solid ' + pinFill(brHex(o.color)) }} />
            {o.title}
          </span>
        ))}
      </div>
    </div>
  );
  return <>{group(fill, 'fill')}{group(ring, 'ring')}</>;
}
