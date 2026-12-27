// SPDX-License-Identifier: AGPL-3.0-or-later
// frontend/src/utils/buildColumns.js  (T1479)
// The column model of a table widget, computed and NOT applied.
//
// This was 184 lines nested inside useTableData, interleaving nine setState
// calls, four ref mutations and a localStorage write with the arithmetic that
// produced them -- so the only way to ask "what columns does this config give?"
// was to mount a hook. It now answers that question directly, and the hook is
// left with the applying, which is the part that genuinely belongs to React.
//
// Nothing here is new logic: every branch, comment and quirk moved across
// verbatim. The side effects became RETURNED VALUES, and the caller performs
// them in the same order as before.
//
// One subtlety worth naming, because a tidier rewrite gets it wrong: the
// date_force_timezone map was mutated in place, SETTING ids that have the
// value and DELETING ids that do not -- but only for ids in colOrder. Handing
// back a fresh map instead would silently drop entries for every id outside
// colOrder, so the model returns `forceTzSet` and `forceTzUnset` and the caller
// applies exactly the same two operations.
import { ch } from '../components/table/columnHelper';
import { brHex, numFmtFromSchema, BR_FIELD_TYPE_MAP, LINKED_FIELDS, fmtLinked } from '../components/table/columnHelpers';
import { buildDynColumnDef } from '../hooks/tableColumnDefs';
import { resolveProgressMode, placementProgress } from './progressColor';
import { sortingFnForUidt } from './sortingFns';
import { readRaw } from './storage';

/**
 * @param cfg        the widget column config
 * @param schemaMap  fieldId -> Baserow schema
 * @param opts       what the hook used to read off its own closure:
 *                   isRaw, authUser, allowUserSort, LS_SORT_KEY,
 *                   viewRoles, fieldMeta, manualOrderCarrier, manualOrderBound,
 *                   rideAlong, setupSort, durationFmtRef
 * @returns the model the caller applies: colOrder, typeMap, optsMap, labelsMap,
 *          rtSet, titlesMap, dkMap, linkedByColId, forceTzSet, forceTzUnset,
 *          sortingInit, cfgLocked, colDefs, ghostIds
 */
export function computeColumnModel(cfg, schemaMap = {}, opts = {}) {
  const {
    isRaw = false, authUser = null, allowUserSort = false, LS_SORT_KEY = '',
    viewRoles = [], fieldMeta = null, manualOrderCarrier = null,
    manualOrderBound = false, rideAlong = [], setupSort = null, durationFmtRef = { current: {} },
    tableId = null, pageId = null, widgetId = null,   // T2405: silent formula buttons fire {tableId,rowId,fieldId} read through page/widget
  } = opts;
  const forceTzSet = {}; const forceTzUnset = [];
  let sortingInit = null; let cfgLocked = null;
  let colOrder = (cfg.colOrder?.length > 0) ? cfg.colOrder : Object.keys(cfg.columns ?? {});
  // Self-heal a column config that outlived its table (source switched on a
  // StatTile/Chart tile, copied template, imported page): those field ids have
  // no schema entry here, so they used to render as bare "field_8871" headers
  // over empty cells. Intersect with the live field set -- same guard
  // rawDataEnvelope.buildRawView already applies. Only when a schemaMap was
  // actually passed (callers relying on the {} default keep the old
  // pass-through); if nothing survives, the fallback below opens the table on
  // all live fields, which is the "clean table" a fresh source should show.
  if (Object.keys(schemaMap).length) colOrder = colOrder.filter(id => schemaMap[id]);
  if (!colOrder.length) colOrder = Object.keys(schemaMap);
  // E18-S3 mirror: drop globally role-blocked fields for the viewing role
  // (roleAccess from field_meta; owner viewing as owner is untouched).
  const _vroles = viewRoles;
  if (_vroles.length && !_vroles.includes('owner')) {
    colOrder = colOrder.filter(id => {
      const _ra = fieldMeta?.[id]?.roleAccess;
      // set-overlap, mirroring server permissions.field_role_blocked_cols:
      // hidden when roleAccess is non-empty and NONE of the viewing roles is
      // listed. owner-only (['owner']) never overlaps a previewed business
      // slot, so it correctly disappears in the preview.
      return !(Array.isArray(_ra) && _ra.length && !_ra.some(r => _vroles.includes(r)));
    });
  }
  const typeMap = {}; const optsMap = {}; const labelsMap = {}; const numFmtMap = {};
  let autoNumColId = null;
  colOrder.forEach(id => {
    const meta   = cfg.columns?.[id] ?? {};
    const schema = schemaMap[id] ?? {};
    const uidt   = schema.uidt ?? meta.uidt ?? '';
    if (['Currency','Decimal','Number','Percent','FormulaNumber'].includes(uidt)) {
      // E18-S1: number FORMAT (decimals/separator/prefix/suffix) = native Baserow schema only.
      // fieldFormats kept ONLY for per-view progress-bar display (F12: display/max/showValue/barColor).
      const _ov = cfg.fieldFormats?.[id] ?? {};
      // T310: the widget's own progress display wins; absent one, an inherited
      // schema.progressMode (lookup mirroring a bar-configured source field)
      // applies; else the plain-number default via resolveProgressMode.
      const _pmExplicit = ['bar','value','barValue'].includes(_ov.progressMode) || _ov.display === 'progress' || _ov.numberDisplay === 'progress';
      numFmtMap[id] = {
        ...numFmtFromSchema(schema),
        // Per-widget display mode (bar/value/barValue; legacy shape tolerated).
        progressMode: _pmExplicit ? resolveProgressMode(_ov) : (schema.progressMode ?? resolveProgressMode(_ov)),
      };
      // T2264 (the maintainer 2026-11-22): the field's look (field_meta) is the default;
      // this view's own colour / max (legacy fieldFormats max/progressMax/barColor)
      // overrides it -- placementProgress, the precedence every bar placement shares.
      const _pl = { ...schema, ...placementProgress({ barColor: _ov.barColor, progressMax: _ov.progressMax ?? _ov.max }) };
      numFmtMap[id].max = (typeof _pl.progressMax === 'number' && _pl.progressMax > 0) ? _pl.progressMax : 100;
      numFmtMap[id].start = _pl.progressStart;
      numFmtMap[id].end = _pl.progressEnd;
    }
    if (uidt)              typeMap[id]  = BR_FIELD_TYPE_MAP[uidt] ?? 'text';
    if (schema.date_force_timezone) forceTzSet[id] = schema.date_force_timezone; else forceTzUnset.push(id);
    const sOpts = schema.options?.length ? schema.options.map(o => ({ title: o.title, color: brHex(o.color) })) : null;
    const mOpts = meta.options?.length   ? meta.options                     : null;
    if (sOpts)             optsMap[id]  = sOpts;
    else if (mOpts)        optsMap[id]  = mOpts;
    // T264 (partial revert of E18-S8): label chain = LOCAL customLabel (this
    // view) > GLOBAL field_meta displayLabel > field title (via getLabel's
    // fieldTitlesRef fallback). An empty local commit DELETES the key from the
    // widget config, so the global keeps flowing in wherever no local is set.
    // Raw Data stays truth-mode (both layers suppressed); roleAccess remains
    // global-only (that half of E18-S8 is unchanged).
    const _cl = !isRaw ? String(meta.customLabel ?? '').trim() : '';
    if (_cl) labelsMap[id] = _cl;
    else if (!isRaw && schemaMap[id]?.displayLabel) labelsMap[id] = schemaMap[id].displayLabel;
    if (uidt === 'AutoNumber' || uidt === 'ID') autoNumColId = id;
  });
  // Track rich-text fields (Baserow rich_text_enabled)
  const rtSet = new Set();
  colOrder.forEach(id => {
    if (schemaMap[id]?.rich_text_enabled === true) rtSet.add(id);
  });
  const titlesMap = {};
  colOrder.forEach(id => { if (schemaMap[id]?.title) titlesMap[id] = schemaMap[id].title; });

  const dkMap = {}; colOrder.forEach(id => { const m = cfg.columns?.[id] ?? {}; dkMap[id] = m.fieldName ?? m.label ?? schemaMap[id]?.title ?? id; });
  // T195 S8: the manual-order carrier is not in colOrder -- resolve its title
  // here or handleManualDrop's field branch bails on a null title (silent no-op),
  // and patchCell's refetch fieldsParam (built from these keys) skips its value.
  { const _moc = manualOrderCarrier; if (_moc && !dkMap[_moc] && schemaMap[_moc]?.title) dkMap[_moc] = schemaMap[_moc].title; }
  // T1256: and for the WHOLE ride-along set -- colour-rule fields (T276b, whose
  // values patchCell's replace-refetch would otherwise drop, un-colouring every
  // row after a cell edit), group-by fields (T778) and subtotal chips. A hidden
  // column is still IN colOrder (hidden is a flag, not an omission), so this is
  // a no-op for the normal case; it covers the field that fell out of the column
  // config ENTIRELY -- schema drift, or a widget configured before the field
  // existed -- which would otherwise have no dataKey, group every row as
  // "(empty)" and leave its chip silent for a reason nothing on screen explains.
  // One loop over the named set, not one line per consumer: three hand-kept
  // copies is exactly the drift the T783 note above was written about.
  (rideAlong ?? []).forEach((rid) => { if (rid && !dkMap[rid] && schemaMap[rid]?.title) dkMap[rid] = schemaMap[rid].title; });

  // Build reverse map: colId -> LINKED_FIELDS entry (by fieldName/rawKey match)
  const linkedByColId = {};
  colOrder.forEach(id => {
    const fn = cfg.columns?.[id]?.fieldName ?? id;
    const match = Object.entries(LINKED_FIELDS).find(([, v]) => v.rawKey === fn);
    if (match) linkedByColId[id] = { ...match[1], linkTableId: schemaMap[id]?.link_row_table_id ?? null, allowAddLinked: schemaMap[id]?.allowAddLinked === true, addLinkedFormId: schemaMap[id]?.addLinkedFormId ?? null, addRoles: schemaMap[id]?.addRoles ?? null };
  });

  if (autoNumColId) {
    const _hasSavedSort = allowUserSort && LS_SORT_KEY && readRaw(LS_SORT_KEY);
    const _hasSetupSort = setupSort?.length;
    // T195 S8: a manual-order-bound view defaults to the Manual order sort
    // (TableGrid's sorting init) -- clobbering it here forced re-picking
    // "Manual order" in Sort after every (re)load.
    if (!_hasSavedSort && !_hasSetupSort && !manualOrderBound) sortingInit = [{ id: autoNumColId, desc: true }];
  }

  const dynCols = colOrder
    .filter(id => cfg.columns?.[id]?.visible !== false)
    .map(id => buildDynColumnDef(id, {
      cfg, schemaMap, isRaw, authUser, durationFmtRef, numFmtMap, tableId, pageId, widgetId,
    }));
  // Sync colLocked from config — overrides stale localStorage
  if (cfg.columns && Object.keys(cfg.columns).length > 0) {
    cfgLocked = {};
    Object.entries(cfg.columns).forEach(([key, val]) => {
      if (val.locked === true) cfgLocked[key] = true;
    });
  }
  // Ghost columns for sort fields that are hidden — TanStack needs them for client-side sort
  // T783: this is DELIBERATELY narrower than the ride-along set at the top of the
  // hook. A ghost exists so TanStack has a column to sort BY; colorRules and
  // group-by fields need their VALUES (which the ride-along set delivers) but no
  // TanStack column at all, and giving them one would only add phantom width and
  // global-filter matches on data the user cannot see. Do not "unify" these two.
  const _sortIds = [...new Set([
    ...(setupSort?.map(s => s.id) ?? []),
    // T195 S8: kind=field carrier -> ghost column when hidden/absent from the
    // widget's columns, or the Manual order sort translates to a column id
    // TanStack cannot find and is silently dropped (rows stay in fetch order).
    ...(manualOrderCarrier ? [manualOrderCarrier] : []),
  ])];
  const _visSet = new Set(colOrder.filter(id => cfg.columns?.[id]?.visible !== false));
  // T195 S9: publish the ghost id LIST too. A ghost is a real TanStack column,
  // so it renders a <th>/<td> unless the grid's colHidden map covers it -- and
  // colHidden is derived PURELY from widgetColConfig.columns[id].visible ===
  // false (useTableColumns), which can only ever know about fields that live in
  // the column config. Hidden SORT fields are in it (visible:false) and were
  // therefore hidden by accident; the S8 manual-order carrier is provisioned by
  // the registry manager and never enters colOrder at all, so nothing hid it ->
  // it surfaced as a bare "field_XXXX" header with the Manual order sort arrow
  // (the maintainer, Oferty, 2026-07-29). TableGrid merges this list into colHidden.
  const _ghostIds = _sortIds.filter(id => !_visSet.has(id) && schemaMap[id]);
  const _ghostCols = _ghostIds.map(id => {
    const dataKey = cfg.columns?.[id]?.fieldName ?? cfg.columns?.[id]?.label ?? schemaMap[id]?.title ?? id;
    const _gSortFn = sortingFnForUidt(schemaMap[id]?.uidt ?? '');   // T156; option is v9's `sortFn` -- see tableColumnDefs.jsx, T1219
    // minSize/maxSize 0: `size: 0` alone does NOT give a zero-width column --
    // getSize() clamps against TanStack's default minSize (20), so every ghost
    // used to add 20px of phantom width to table.getTotalSize(), i.e. the same
    // false-horizontal-scroll arithmetic as the Designer "+" affordance
    // (Key learning: extra <th> in HeaderRow). Suppressing the <th> without
    // this would leave the width behind.
    // enableGlobalFilter false: a ghost is still a real TanStack column, so
    // without this the grid's global search matches on the carrier's raw value
    // (a manual-order decimal / a hidden sort field) and returns rows for a
    // query the user cannot see anywhere on screen. Columns hidden through the
    // widget config never reach brColDefs at all, so they were always immune --
    // this closes the same hole for ghosts. Checked by TanStack's
    // getCanGlobalFilter (columnDef.enableGlobalFilter ?? true), which leaves
    // sorting -- the whole reason ghosts exist -- untouched.
    return ch.accessor(row => { const v = row[dataKey]; if (v == null) return ''; if (Array.isArray(v)) return fmtLinked(v[0]) ?? ''; if (typeof v === 'object') return fmtLinked(v) ?? ''; return v; }, { id, header: '', size: 0, minSize: 0, maxSize: 0, enableGlobalFilter: false, cell: () => null, ...(_gSortFn ? { sortFn: _gSortFn } : {}) });
  });
  // Identity-stable: a fresh array on every rebuild would churn TableGrid's
  // colHidden memo (and everything keyed off it) for an unchanged set.

  return { colOrder, typeMap, optsMap, labelsMap, numFmtMap, rtSet, titlesMap, dkMap,
           linkedByColId, forceTzSet, forceTzUnset, autoNumColId, sortingInit, cfgLocked,
           colDefs: [...dynCols, ..._ghostCols], ghostIds: _ghostIds };
}
