// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/viewDisplayCfgs/ProgressDisplayCfg.jsx -- the Display
// chapter of the "Progress bar" (T2169): ONLY what a progress bar has.
//
// It writes the chart's own keys, not a parallel set, because the engine is the
// chart's (widgets/presets.js): the STATUS field is the series when there is one
// bar per something, and the category when there is a single bar --
//   one bar          x = status,  group = null
//   one bar per P    x = P,       group = status
// so the aggregate, the drill and the PDF need no progress-specific request. What
// is genuinely new lives under `progress`: roles, label, bar order.
//
// Deliberately absent: axes, label angle, stacking, orientation, chart size, Top N,
// date grouping, second axis. Thickness is absent too, and that is the maintainer's call
// (2026-11-10): the bar takes the widget's height on the grid.
import { F, FS, FI, Seg, Toggle } from "../PanelPrimitives";
import { PROGRESS_UIDTS } from "../NumberProgressCfg";
import SearchableSelect from "../../SearchableSelect";
import StaleFieldNote from "../StaleFieldNote";
import { FieldTypeIcon } from "../../../utils/fieldTypeIcon";
import { BR_HEX } from "../../../utils/chipColors";
import { SERIES_COLORS } from "../../../utils/categoricalColors";
import { HelpTip } from "../../../help/HelpText";
import { ColorRow } from "./ChartColorsCfg";
import { DONE_VALUE_DEFAULT, PROGRESS_SORTS, PROGRESS_THICKNESS, PROGRESS_THICKNESS_DEFAULT, progressLegendLayout, roleOf, barTone } from "../../../widgets/Chart/progressModel";

const ROLE_OPTS = [{ value: 'done', label: 'Done' }, { value: 'total', label: 'In total' }, { value: 'skip', label: 'Skip' }];
const LABEL_OPTS = [{ value: 'count', label: 'A of B' }, { value: 'percent', label: 'Percent' }, { value: 'none', label: 'None' }];
const THICK_OPTS = [{ value: 'thin', label: 'Thin' }, { value: 'medium', label: 'Medium' }, { value: 'thick', label: 'Thick' }];
const EMPTY_OPTS = [{ value: 'show', label: 'Show' }, { value: 'hide', label: 'Hide' }];
const LEGEND_OPTS = [{ value: 'top', label: 'Above' }, { value: 'bottom', label: 'Below' }, { value: 'hidden', label: 'Hidden' }];
const LEGEND_LAYOUT_OPTS = [{ value: 'row', label: 'Row' }, { value: 'column', label: 'Column' }, { value: 'grid', label: '2 columns' }];   // T2211
const SORT_OPTS = [
  { value: 'options', label: 'As the options of the field' },
  { value: 'alpha_asc', label: 'Alphabetical, A to Z' },
  { value: 'alpha_desc', label: 'Alphabetical, Z to A' },
  { value: 'remaining', label: 'Most left to do first' },
  { value: 'value', label: 'Largest total first' },
];

const isSelect = (f) => !!(f && f.uidt === 'SingleSelect');

export default function ProgressDisplayCfg({ c, ch, fields, head = null }) {
  const x = c.x || {}; const grp = c.group || {};
  const p = c.progress || {};
  const statusId = grp.fieldId ? String(grp.fieldId) : (x.fieldId ? String(x.fieldId) : '');
  const perId = grp.fieldId ? String(x.fieldId || '') : '';
  const byId = (id) => fields.find((f) => String(f.id) === String(id));
  const statusField = byId(statusId);
  const perField = byId(perId);
  const titleOf = (id) => byId(id)?.title ?? null;
  const isDead = (v) => v != null && v !== '' && fields.length > 0 && !byId(v);
  const fieldOpts = [{ value: '', label: '(select field)' }, ...fields.map((f) => ({ value: String(f.id), label: f.title, icon: <FieldTypeIcon uidt={f.uidt} baseUidt={f.base_uidt} size={12} /> }))];
  const perOpts = [{ value: '', label: '(one bar)' }, ...fieldOpts.slice(1)];

  // The bar order a fresh "one bar per" gets: a select keeps its own option
  // order, anything else (a link to projects) puts the most unfinished first.
  const defaultSort = (pf) => (isSelect(pf) ? 'options' : 'remaining');
  const sortKey = p.sort || (perId ? defaultSort(perField) : 'options');
  const xOrder = (key) => (PROGRESS_SORTS[key] || PROGRESS_SORTS.options).x;
  const setP = (pp) => ch({ progress: { ...p, ...pp } });

  // Re-derive x / group from (status, per) so the two can never disagree.
  // T2196 #1: "Include empty" lives on x and has to survive a re-derive.
  const keepEmpty = x.includeEmpty ? { includeEmpty: true } : {};
  const write = (sId, pId, sortSel) => {
    const sTitle = titleOf(sId);
    if (!pId) {
      ch({ x: sId ? { fieldId: sId, fieldLabel: sTitle, ...xOrder('options'), ...keepEmpty } : null, group: null, progress: { ...p, sort: undefined } });
      return;
    }
    const key = sortSel || defaultSort(byId(pId));
    ch({
      x: { fieldId: pId, fieldLabel: titleOf(pId), ...xOrder(key), ...keepEmpty },
      group: sId ? { fieldId: sId, fieldLabel: sTitle } : null,
      progress: { ...p, sort: key },
    });
  };

  const roles = p.roles || {};
  const setRole = (name, r) => {
    const next = { ...roles };
    if (r === 'total') delete next[name]; else next[name] = r;   // 'total' is the default: store only what differs
    setP({ roles: Object.keys(next).length ? next : undefined });
  };
  const colors = c.colors || {};
  const setColor = (name, hex) => {
    const next = { ...colors };
    if (hex) next[name] = hex; else delete next[name];
    ch({ colors: Object.keys(next).length ? next : null });
  };
  const statusOptions = isSelect(statusField) && Array.isArray(statusField.options) ? statusField.options : [];
  const isNumeric = !!statusField && PROGRESS_UIDTS.has(statusField.uidt);   // T2217: no options to give a role, so a threshold + two colours

  return (
    <div className="space-y-3 pt-3 border-t border-line">
      {head /* T2418: the chart type picker, so the user can switch back */}
      <F label={<>Status field<HelpTip id="chart.progressStatus" /></>}>
        <SearchableSelect clearable value={isDead(statusId) ? '' : statusId} onChange={(v) => write(v || '', perId, p.sort)} options={fieldOpts} placeholder="Search field" />
        {isDead(statusId) && <StaleFieldNote label={(grp.fieldId ? grp.fieldLabel : x.fieldLabel)} onClear={() => write('', perId, p.sort)} />}
      </F>
      <F label="One bar per">
        <SearchableSelect clearable value={isDead(perId) ? '' : perId} onChange={(v) => write(statusId, v || '', null)} options={perOpts} placeholder="(one bar)" />
        {isDead(perId) && <StaleFieldNote label={x.fieldLabel} onClear={() => write(statusId, '', null)} />}
      </F>

      <p className="text-xs font-semibold text-fg-faint uppercase tracking-wide px-0.5 pt-1">Statuses</p>
      {statusOptions.length > 0 ? (
        <div className="space-y-0.5" data-progress-roles>
          {statusOptions.map((o, i) => {
            const lbl = o.title ?? o.value ?? '';
            return (
              <div key={o.id ?? lbl} className="flex items-start gap-2">
                <div className="flex-1 min-w-0">
                  <ColorRow label={lbl} value={colors[lbl]} fallback={BR_HEX[o.color] ? barTone(BR_HEX[o.color]) : SERIES_COLORS[i % SERIES_COLORS.length]}
                    onChange={(hex) => setColor(lbl, hex)} onReset={() => setColor(lbl, null)} />
                </div>
                <div className="pt-1 shrink-0">
                  <Seg value={roleOf(roles, lbl)} onChange={(r) => setRole(lbl, r)} options={ROLE_OPTS} />
                </div>
              </div>
            );
          })}
          <p className="text-2xs text-fg-faint pt-1">A of B: A counts the Done statuses, B counts Done and In total. Skipped statuses are not drawn.</p>
        </div>
      ) : isNumeric ? (
        <div className="space-y-1" data-progress-number>
          <F label="Done when the value is">
            <FI type="number" value={p.doneValue == null ? '' : String(p.doneValue)} placeholder={String(DONE_VALUE_DEFAULT)}
              onChange={(v) => setP({ doneValue: v.trim() === '' || !Number.isFinite(Number(v)) ? undefined : Number(v) })} />
          </F>
          <ColorRow label="Done" value={p.doneColor} fallback={SERIES_COLORS[0]}
            onChange={(hex) => setP({ doneColor: hex })} onReset={() => setP({ doneColor: undefined })} />
          <ColorRow label="Everything else" value={p.otherColor} fallback={SERIES_COLORS[1]}
            onChange={(hex) => setP({ otherColor: hex })} onReset={() => setP({ otherColor: undefined })} />
          <p className="text-2xs text-fg-faint pt-1">A of B: A counts the records whose value equals the number above, B counts all of them. Without a colour the palette is used.</p>
        </div>
      ) : (
        <p className="text-2xs text-fg-faint px-0.5">{statusId ? 'Roles are set per option of a single-select field. Every value of this field counts in the total.' : 'Pick the status field first.'}</p>
      )}

      {/* T2196 #1: the engine always had x.includeEmpty; the panel never showed it. One bar: x is the
          status, so this counts records with NO status. One bar per: x is the grouping, so it adds a
          bar for records with none. */}
      {(x.fieldId || grp.fieldId) && (
        <label className="flex items-center justify-between py-1.5 cursor-pointer select-none" data-progress-include-empty>
          <span className="text-xs text-fg-2">{perId ? 'Include records without a value in "One bar per"' : 'Include records with no status'}</span>
          <Toggle checked={!!x.includeEmpty} onChange={(v) => ch({ x: { ...x, includeEmpty: v ? true : undefined } })} />
        </label>
      )}

      <p className="text-xs font-semibold text-fg-faint uppercase tracking-wide px-0.5 pt-1">Appearance</p>
      <F label="Label">
        <Seg value={p.label || 'count'} onChange={(v) => setP({ label: v })} options={LABEL_OPTS} />
      </F>
      <F label="Thickness">
        <Seg value={PROGRESS_THICKNESS[p.thickness] ? p.thickness : PROGRESS_THICKNESS_DEFAULT} onChange={(v) => setP({ thickness: v })} options={THICK_OPTS} />
      </F>
      <F label="Legend">
        <Seg value={c.legend === 'top' || c.legend === 'hidden' ? c.legend : 'bottom'} onChange={(v) => ch({ legend: v })} options={LEGEND_OPTS} />
      </F>
      {c.legend !== 'hidden' && (
        <F label="Legend layout">
          <Seg value={progressLegendLayout(p.legendLayout)} onChange={(v) => setP({ legendLayout: v })} options={LEGEND_LAYOUT_OPTS} />
        </F>
      )}
      <F label="No data">
        <Seg value={c.hideWhenEmpty ? 'hide' : 'show'} onChange={(v) => ch({ hideWhenEmpty: v === 'hide' ? true : undefined })} options={EMPTY_OPTS} />
        <p className="text-2xs text-fg-faint pt-1">On a record card, Hide removes the bar when the record has nothing to count.</p>
      </F>
      {perId && (
        <F label="Bar order">
          <FS value={sortKey} onChange={(v) => write(statusId, perId, v)}
            options={isSelect(perField) ? SORT_OPTS : SORT_OPTS.filter((o) => o.value !== 'options')} />
        </F>
      )}
    </div>
  );
}
