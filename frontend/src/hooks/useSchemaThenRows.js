// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * useSchemaThenRows.js (T1474)
 *
 * Schema first, then the rows it lets us narrow -- the fetch shape Scheduler,
 * Matrix and Tree had each written out for themselves, identical down to the
 * generation guard and the error string.
 *
 * Why the two round-trips are in this order, since it looks wasteful: the row
 * request carries a `fields` narrowing built FROM the schema (the label falls
 * back to the primary field, whose id only the schema knows). One extra small
 * request buys a 54x smaller big one -- see utils/rowFieldsParam.js, T1378.
 *
 * The generation guard is not decoration either. These widgets re-fetch on
 * every config edit and on every SSE event for their table, so two responses
 * can be in flight at once; without `gen` the slower one wins and the view
 * shows rows for a config the user has already changed.
 *
 * `wantFieldIds` is the caller's whole contribution, and it is the dangerous
 * part: a column left out of it is not requested, so anything reading it --
 * a filter condition, a colour rule, a card slot -- evaluates against data that
 * never arrived. That failure is silent by construction (KL-684, T1381): no
 * error, no warning, just an empty board or a rule that never matches. Callers
 * pass every id they will read, not every id they will show.
 *
 * `onRows` runs after a successful load, for the widget-specific reset that
 * belongs to the fetch rather than to this hook (Scheduler and Matrix clear
 * their in-flight drag moves there). It is held in a ref so that passing an
 * inline arrow does not re-create `reload` on every render -- which would
 * re-fetch forever, the same shape as KL-698.
 *
 * `rowIds` and `scopeEmpty` are the LINKED-HOST scoping, and both are here because
 * leaving them out would have been silent: a widget scoped to the rows of a linked
 * record would have fetched the whole table instead, which renders perfectly and is
 * simply the wrong data. `scopeEmpty` is the other half -- when the host has nothing
 * linked, the callers short-circuit to no rows WITHOUT a request, and a hook that
 * dropped that would turn "nothing linked" into "everything". Neither would have
 * failed a gate. Reported by the session doing T1449 before adopting this hook.
 *
 * `whereFromSchema` / `whereKey` (T1572) narrow the fetch with something only the
 * SCHEMA can tell you. The Scheduler's time window is the case: whether a date
 * bound may be sent at all depends on the field's uidt, and the uidt arrives in
 * the schema request this hook makes one line earlier. Computing it in the
 * widget instead would mean skipping the window on the FIRST load of every
 * mount -- which is the expensive one, so the narrowing would miss the fetch it
 * exists for and only help while scrolling.
 *
 * The pair is split because a function cannot be a dependency here: every caller
 * builds it inline, so an identity dependency would rebuild `reload` each render
 * and re-fetch forever -- KL-698, the same trap `wantFieldIds` is compared by
 * value to avoid. The FUNCTION lives in a ref (identity ignored); `whereKey` is
 * the caller's own statement of when its inputs changed, and is what triggers
 * the refetch. A caller passing a constant key gets no refetch, which is the
 * right answer for a window that has not moved -- that is the dedup the ticket
 * asks for, expressed as "say when it changed" rather than as a timer.
 *
 * `wantFromSchema` (T2494) is the same idea for a COLUMN only the schema can name:
 * the Gallery's "auto: first attachment" photo has no id in the config, so it was
 * never requested and every card showed an empty photo box. A function of the
 * schema, returning ids; held in a ref for the reason above.
 *
 * `errText` exists because this string is what the USER reads, and the widgets
 * adopting this hook do not all say the same thing today (three say 'Failed to
 * load rows', three say 'Failed to load'). Defaulting it keeps the first three
 * unchanged and lets the others keep their wording -- a merge that silently
 * reworded an error message would be a behaviour change smuggled into a
 * refactor, which is the thing this ticket spent its effort avoiding. T1449.
 *
 * The hook deliberately does NOT own schema/rows/err. It could, and that would
 * read better -- but those three are declared at the top of each widget and
 * READ a dozen lines further down (`field()`, `resF`, the tree builder), well
 * above the point where the fetch is set up. Owning them would mean hoisting
 * this call above those readers, which means reordering hooks in three large
 * components to save four `useState` lines. The setters come in as arguments
 * instead: the widget's state layout does not move, and this call drops in
 * exactly where its `reload` used to stand.
 */
import { useRef, useCallback, useEffect } from 'react';

import { getBrFields, getBrTableData } from '../api/baserow';
import { getFieldMeta } from '../api/builder';
import { andWhereStrings } from '../components/FilterControl/utils';
import { applyFieldMeta } from '../utils/fieldMeta';
import { rowFieldsParam } from '../utils/rowFieldsParam';

export default function useSchemaThenRows({
  tableId, pageId, wid, wantFieldIds, where, lastEvent,
  setSchema, setRows, setErr, onRows, onStart, errText = 'Failed to load rows',
  rowIds = '', scopeEmpty = false, scopeRowIds,
  whereFromSchema = null, whereKey = '', wantFromSchema = null,
}) {
  // T1436: take the RAW prop as well, and derive the two fetch inputs here.
  //
  // `scopeRowIds` is what the linked record host actually passes down (through
  // ViewRouter's ...rendererProps); `rowIds` / `scopeEmpty` are what the fetch
  // needs. Converting between them was a three-line idiom PASTED into eight
  // widgets -- and the four newest view types (tree, scheduler, matrix, route)
  // simply never pasted it, so the host's scope reached them and was dropped in
  // silence: a record showing the WHOLE table instead of its linked rows, with no
  // error and no red gate. A contract that lives in a copied idiom is forgotten
  // invisibly; one that lives in the hook every caller already uses is not.
  //
  // Callers that already computed the pair keep passing it -- this is additive,
  // and `scopeRowIds` wins only when it is actually an array.
  const _scoped = Array.isArray(scopeRowIds);
  if (_scoped) {
    scopeEmpty = scopeRowIds.length === 0;
    rowIds = scopeRowIds.filter((v) => v != null).join(',');
  }
  const gen = useRef(0);

  const onRowsRef = useRef(onRows);
  const onStartRef = useRef(onStart);   // T2596: what it returns comes back to onRows: which read these rows are from
  useEffect(() => { onRowsRef.current = onRows; onStartRef.current = onStart; });   // before the reload effect below, so the first load already sees it

  // Held by ref for the reason spelled out above: `whereKey`, not this
  // function's identity, decides when to re-fetch.
  const whereFromSchemaRef = useRef(whereFromSchema);
  useEffect(() => { whereFromSchemaRef.current = whereFromSchema; });
  const wantFromSchemaRef = useRef(wantFromSchema);
  useEffect(() => { wantFromSchemaRef.current = wantFromSchema; });

  const reload = useCallback(() => {
    if (!tableId) { setRows(null); setSchema([]); return; }
    const g = ++gen.current, read = onStartRef.current?.();
    setErr(null);
    Promise.all([getBrFields(tableId, pageId, wid), getFieldMeta(tableId).catch(() => ({}))])
      .then(([fr, fm]) => {
        if (g !== gen.current) return null;
        const meta = fm?.fields ?? {};
        const sch = (fr?.fields ?? []).map(f => applyFieldMeta(f, meta[f.id] ?? {}));
        setSchema(sch);
        // The SCHEMA is still fetched when the scope is empty -- the widget needs
        // field titles to render its own chrome, and the callers that short-circuit
        // here do exactly this today.
        if (scopeEmpty) return { list: [] };
        // A schema-derived narrowing is ANDed on for the FETCH only; `where`
        // itself stays what the caller passed, so anything sharing that string
        // (a print publisher, a saved view) is not handed a filter it never had.
        const extra = whereFromSchemaRef.current?.(sch) || '';
        const w = extra ? andWhereStrings([where, extra]) : where;
        return getBrTableData(tableId, 0, rowFieldsParam(sch, [...(wantFieldIds || []), ...(wantFromSchemaRef.current?.(sch) || [])]), w, pageId, wid, rowIds);
      })
      .then(dr => {
        if (!dr || g !== gen.current) return;
        setRows(dr?.list ?? []);
        onRowsRef.current?.(read);
      }).catch(() => { if (g === gen.current) { setErr(errText); setRows([]); } });
    // wantFieldIds is compared BY VALUE: every caller builds it from spreads, so
    // an identity dependency would rebuild `reload` each render and re-fetch
    // forever -- KL-698 with a different name on it.
  }, [tableId, where, whereKey, pageId, wid, rowIds, scopeEmpty, JSON.stringify(wantFieldIds)]);   // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => { reload(); }, [reload]);
  useEffect(() => { if (lastEvent && Number(lastEvent.table) === Number(tableId)) reload(); }, [lastEvent]);   // eslint-disable-line react-hooks/exhaustive-deps

  return reload;
}
