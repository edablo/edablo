// SPDX-License-Identifier: AGPL-3.0-or-later
// components/ExcelImportModal.jsx — T72 (file import) + T317 (CSV + delimiter)
//
// Standalone, controlled modal. Distinct from T23 (positional Ctrl+V paste):
// here the user picks an .xlsx/.xls/.csv FILE, parsed client-side (SheetJS —
// zero upload; CSV is decoded + split ourselves with a user-controllable
// delimiter and wrapped as a one-sheet workbook, see utils/xlsxParse.js T317),
// chooses the sheet + header row, maps each column to a
// table field, picks a row range, and the rows are inserted one-by-one through
// the normal create-row path (router_baserow → validate → audit). Insert-only.
//
//   S0  — file picker + sheet/header pick + headers/row-count readout.
//   S1  — header→field mapping (auto-propose + override), row range, per-type
//         coercion (coerce.js), insert, summary + grid reload.
//   S2  — savable mapping presets (PresetBar).
//   S3  — chunked bulk insert + abort + undo-of-run.
//   S4  — dry-run preview (ImportPreview) + linked-record resolution.   ← here
//
// Mounted by RawDataPage (owner data surface); open/tableId/fields/onImported are
// supplied by the host so the same modal can later be surfaced on an interface
// table widget too. `fields` are live schema fields ({field_key,name,type,
// select_options}); `onImported` is called once after ≥1 row is inserted so the
// host can reload the grid.
import { ACCENT } from '../constants';
import { useState, useEffect, useMemo, useRef, useCallback } from 'react';
import portal from '../utils/portal';
import { FileSpreadsheet, Upload, X, Loader2, AlertCircle } from 'lucide-react';
import useEscapeKey from '../hooks/useEscapeKey';
import { ResizeHandle } from '../hooks/useModalResize';   // T2079
import useImportResize from './excelImport/useImportResize';
import ModeToggle from './excelImport/ModeToggle';
import { ImportProgress, SourceControls, UndoImport } from './excelImport/ImportParts';   // T2440: moved out, size cap
import { readWorkbookAsync, sheetNames, inspectSheet, readMatrix, decodeCsvText, detectCsvDelimiter, csvToWorkbook, MAX_WORKBOOK_BYTES, WorkbookTooLargeError } from '../utils/xlsxParse';
import { bulkCreateBrRows, getBrLinkOptionIndex } from '../api/baserow';
import { watchJob } from '../state/jobWatcher';   // T1116 S4
import { apiPost } from '../api/client';
import { registerSchemaUndo } from '../state/schemaUndo';
import { buildRows, proposeMapping, fieldUidt, mappingFromPreset, presetFromMapping, isLinkField, normLabel } from './excelImport/coerce';
import { failedRows, linkImportedRows } from './excelImport/rowLinks';
import ColumnMapper  from './excelImport/ColumnMapper';
import RowRangePicker from './excelImport/RowRangePicker';
import ImportSummary  from './excelImport/ImportSummary';
import ImportPreview  from './excelImport/ImportPreview';
import DefaultValuesSection from './excelImport/DefaultValuesSection';
import PresetBar      from './excelImport/PresetBar';
import MatchSection   from './excelImport/MatchSection';   // T2433
import { useMatchSettings, activeKey, lookupRows, undoableUpdates } from './excelImport/matchRows';
import { recordImportUndo } from './excelImport/importUndo';
import { isNewKey } from './excelImport/inferTypes';   // T2440
import useNewFields from './excelImport/useNewFields';   // T2440
import { listImportPresets, createImportPreset, deleteImportPreset, addSelectOptions } from '../api/importPresets';
import { inputCls as mkInputCls } from './fieldDensity';
import { EMPTY_LIST } from '../utils/stableEmpty';   // T1557 / KL-698: a literal default mints a new value per render


// f.index is the row's position in what we sent, which is `rows` itself now that
// the server does the chunking -- no chunk offset to add back.

export default function ExcelImportModal({ open, onClose, tableId, tableName = null, fields = EMPTY_LIST, onImported = null, canManagePresets = true, pageId = null, widgetId = null,
                                           canCreateFields = false, newTable = null, onTableCreated = null }) {
  const [fileName,  setFileName]  = useState(null);
  const [wb,        setWb]        = useState(null);
  const [sheets,    setSheets]    = useState([]);
  const [sheet,     setSheet]     = useState('');
  const [headerRow, setHeaderRow] = useState(1);
  const [parsing,   setParsing]   = useState(false);
  const [error,     setError]     = useState(null);
  const [dragOver,  setDragOver]  = useState(false);

  // T317 CSV: decoded text kept so a delimiter change re-parses without
  // re-reading the file; null = not a CSV (xlsx/xls path).
  const [csvText,     setCsvText]     = useState(null);
  const [csvDelim,    setCsvDelim]    = useState('auto');   // 'auto' | ',' | ';' | 'tab' | '|'
  const [csvDetected, setCsvDetected] = useState(',');

  // S1 state
  const [mapping,     setMapping]     = useState({});                      // { headerIndex: field_key | '' }
  const [range,       setRange]       = useState({ mode: 'all', from: 2, to: 2 });
  const [decimalMode, setDecimalMode] = useState('auto');                  // 'auto' | 'dot' | 'comma'
  const [dateMode,    setDateMode]    = useState('auto');                  // 'auto' | 'dmy' | 'mdy' | 'ymd'
  const [phase,       setPhase]       = useState('config');                // 'config' | 'preparing' | 'preview' | 'importing' | 'done'
  const [progress,    setProgress]    = useState({ done: 0, total: 0 });
  const [result,      setResult]      = useState(null);
  const [preview,     setPreview]     = useState(null);                    // S4 dry-run: {columns, rows, blankSkipped}
  const [defaults,    setDefaults]    = useState({});                      // S5 bulk defaults: { field_key: rawEditorValue }
  const [createOptionFlags, setCreateOptionFlags] = useState({});          // S7: { field_key: bool } — create missing options
  const { mode: matchMode, setMode: setMatchMode, key: keyChoice, setKey: setKeyChoice, matchCase, setMatchCase, load: loadMatch } = useMatchSettings(open);   // T1166 / T2433

  // S2 state — mapping presets (per-tenant, per-table; loaded on open)
  const [presets,        setPresets]        = useState([]);
  const [presetsLoading, setPresetsLoading] = useState(false);
  const [activePreset,   setActivePreset]   = useState(null);   // applied preset object, or null = auto-map
  const [presetBusy,     setPresetBusy]     = useState(false);  // save/delete in flight

  const inspection = useMemo(() => {
    if (!wb || !sheet) return null;
    try { return inspectSheet(wb, sheet, headerRow); } catch { return null; }
  }, [wb, sheet, headerRow]);

  // T2440: columns that get a NEW field (proposal, edits, names, placeholders).
  const nf = useNewFields({ newTable, canCreateFields, wb, sheet, sheets, fileName, inspection, fields, mapping });
  const { matrix, specs, newColumns, nameErrors, allFields, newTableName, primaryIndex } = nf;
  const resetNew = nf.reset;

  const inputRef = useRef(null);

  // T72-S3 bulk import: abort flag read between chunks + undo-of-this-run state.
  const cancelRef = useRef(false);
  // T1116 S4: the id of the write job doing the insert, so Abort can stop the
  // WORKER rather than only stopping this loop from asking for more. Without it
  // an aborted import would keep inserting on the server after the modal said
  // it had stopped.
  const jobIdRef = useRef(null);
  // T136 S1: guard shared by the modal's own "Undo import" button and the
  // session-global undo action recorded after a run -- whichever deletes the
  // rows first flips it, the other becomes a no-op (no double-delete).
  const runUndoGuardRef = useRef(null);
  const [abortRequested, setAbortRequested] = useState(false);
  const [undoState,      setUndoState]      = useState('idle');   // 'idle' | 'busy' | 'done' | 'error'

  // Fresh state every time the modal (re)opens — it stays mounted, so clear on close.
  useEffect(() => {
    if (!open) {
      setFileName(null); setWb(null); setSheets([]); setSheet('');
      setHeaderRow(1); setParsing(false); setError(null); setDragOver(false);
      setMapping({}); setRange({ mode: 'all', from: 2, to: 2 }); setDecimalMode('auto');
      setPhase('config'); setProgress({ done: 0, total: 0 }); setResult(null);
      setPresets([]); setPresetsLoading(false); setActivePreset(null); setPresetBusy(false);
      cancelRef.current = false; setAbortRequested(false); setUndoState('idle');
      setPreview(null); setDefaults({}); setCreateOptionFlags({});
      setCsvText(null); setCsvDelim('auto'); setCsvDetected(',');
      resetNew();
    }
  }, [open, resetNew]);

  // Load this table's saved mapping presets when the modal opens (S2). Fail-safe:
  // a fetch error just leaves the list empty (importer still works, no presets).
  useEffect(() => {
    if (!open || !tableId) return;
    let alive = true;
    setPresetsLoading(true);
    listImportPresets(tableId)
      .then(res => { if (alive) setPresets(Array.isArray(res?.presets) ? res.presets : []); })
      .catch(() => { if (alive) setPresets([]); })
      .finally(() => { if (alive) setPresetsLoading(false); });
    return () => { alive = false; };
  }, [open, tableId]);

  // Block close while parsing a file, running an import, or undoing one.
  const busyRef = useRef(false);
  busyRef.current = parsing || phase === 'importing' || phase === 'preparing' || undoState === 'busy';
  const close = useCallback(() => { if (!busyRef.current) onClose?.(); }, [onClose]);
  useEscapeKey(close, open);

  const handleFile = useCallback((file) => {
    if (!file) return;
    const lower = (file.name || '').toLowerCase();
    const isCsv = lower.endsWith('.csv');
    if (!isCsv && !lower.endsWith('.xlsx') && !lower.endsWith('.xls')) {
      setError('Please choose an .xlsx, .xls or .csv file.');
      return;
    }
    // T1226: refuse an oversized file BEFORE FileReader pulls it into memory.
    // readWorkbook re-checks the buffer, but by then the bytes are already
    // resident -- which is most of what we are trying to avoid.
    if (typeof file.size === 'number' && file.size > MAX_WORKBOOK_BYTES) {
      setError(`This file is ${Math.round(file.size / (1024 * 1024))} MB. The import limit is `
             + `${Math.round(MAX_WORKBOOK_BYTES / (1024 * 1024))} MB — split it into smaller files.`);
      return;
    }
    setError(null); setParsing(true); setFileName(file.name);
    setCsvText(null); setCsvDelim('auto');
    const reader = new FileReader();
    reader.onload = (e) => {
      try {
        if (isCsv) {
          // T317: decode ourselves (UTF-8 / Windows-1250), detect the
          // delimiter, wrap as a one-sheet workbook — downstream stays
          // format-agnostic.
          const text  = decodeCsvText(e.target.result);
          const delim = detectCsvDelimiter(text);
          const wbk   = csvToWorkbook(text, delim);
          setCsvText(text); setCsvDetected(delim);
          setWb(wbk); setSheets(sheetNames(wbk)); setSheet('CSV'); setHeaderRow(1); setParsing(false);
          return;
        }
        // T1226: the workbook is parsed in a worker so an overrunning parse
        // can be terminated. CSV above stays synchronous -- our own splitter,
        // not SheetJS, and no advisory to mitigate.
        readWorkbookAsync(e.target.result).then((wbk) => {
          const names = sheetNames(wbk);
          if (!names.length) { setError('No sheets found in this workbook.'); setWb(null); setParsing(false); return; }
          setWb(wbk); setSheets(names); setSheet(names[0]); setHeaderRow(1); setParsing(false);
        }).catch((err) => {
          setError(err instanceof WorkbookTooLargeError
            ? err.message
            : 'Could not read this file — is it a valid .xlsx / .xls workbook?');
          setWb(null); setCsvText(null); setParsing(false);
        });
        return;
      } catch (err) {
        // A limit refusal says exactly WHICH limit and by how much; collapsing
        // it into "is it a valid workbook?" would send the user hunting for
        // corruption in a file that is merely too big.
        setError(err instanceof WorkbookTooLargeError
          ? err.message
          : (isCsv ? 'Could not read this file — is it a valid .csv file?'
                   : 'Could not read this file — is it a valid .xlsx / .xls workbook?'));
        setWb(null); setCsvText(null); setParsing(false);
      }
    };
    reader.onerror = () => { setError('Failed to read the file.'); setParsing(false); };
    reader.readAsArrayBuffer(file);
  }, []);

  const resetFile = useCallback(() => {
    setWb(null); setSheets([]); setSheet(''); setFileName(null); setError(null);
    setCsvText(null); setCsvDelim('auto'); setCsvDetected(',');
    setMapping({}); setRange({ mode: 'all', from: 2, to: 2 });
    setActivePreset(null); setPreview(null); setDefaults({}); setCreateOptionFlags({}); loadMatch(null);
    resetNew();
    setPhase('config'); setProgress({ done: 0, total: 0 }); setResult(null);
    cancelRef.current = false; setAbortRequested(false); setUndoState('idle');
  }, [loadMatch, resetNew]);

  // T317: re-parse the loaded CSV with a manually chosen delimiter. Replacing
  // `wb` retriggers inspection → range reset + mapping re-derivation, exactly
  // as switching sheets does on a workbook.
  const applyCsvDelim = useCallback((choice) => {
    setCsvDelim(choice);
    if (csvText == null) return;
    const eff = choice === 'auto' ? csvDetected : (choice === 'tab' ? '\t' : choice);
    try { setWb(csvToWorkbook(csvText, eff)); setError(null); }
    catch { setError('Could not parse this CSV with the chosen separator.'); }
  }, [csvText, csvDetected]);

  // Reset the row range to "all" whenever the detected data span changes (new
  // file / sheet / header row). Kept separate from mapping derivation so that
  // merely (de)selecting a preset — same inspection — never resets the range.
  useEffect(() => {
    if (!inspection) return;
    setRange({ mode: 'all', from: inspection.headerRow + 1, to: inspection.totalRows });
  }, [inspection]);

  // Derive the column mapping whenever the columns change OR the active preset
  // changes: a selected preset re-matches by header name (positional fallback),
  // otherwise auto-propose by name. Manual edits to `mapping` (ColumnMapper) set
  // it directly and don't retrigger this; changing file/sheet/header re-derives.
  useEffect(() => {
    if (!inspection) return;
    if (newTable) { setMapping(nf.newTableMapping(inspection.headers)); return; }   // T2440 S3
    setMapping(activePreset
      ? mappingFromPreset(activePreset, inspection.headers, fields)
      : proposeMapping(inspection.headers, fields));
    // nf.newTableMapping changes with the proposals; re-deriving the mapping on
    // that would undo the person's include/skip choices.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [inspection, fields, activePreset, newTable]);

  // ── derived ────────────────────────────────────────────────────────────────
  const mappedFields = useMemo(
    () => Object.values(mapping).filter(Boolean)
      .map(k => allFields.find(f => f.field_key === k)).filter(Boolean),
    [mapping, allFields],
  );
  // A field that does not exist yet holds no records, so it cannot be the key
  // that finds existing ones.
  const existingMapped = useMemo(() => mappedFields.filter(f => !f.pending), [mappedFields]);
  const mappedCount = mappedFields.length;
  const keyField = newTable ? null : activeKey({ mode: matchMode, key: keyChoice }, existingMapped);
  const hasNumeric  = useMemo(
    () => mappedFields.some(f => { const u = fieldUidt(f); return u === 'Number' || u === 'Rating'; }),
    [mappedFields],
  );
  const hasDate = useMemo(() => mappedFields.some(f => fieldUidt(f) === 'Date'), [mappedFields]);
  // S5: bulk defaults to actually apply = only for fields NOT fed by a column
  // (a mapped column always wins). Passed to buildRows as [{fieldKey, raw}].
  const activeDefaults = useMemo(() => {
    const mapped = new Set(Object.values(mapping).filter(Boolean));
    return Object.keys(defaults)
      .filter(fk => !mapped.has(fk))
      .map(fk => ({ fieldKey: fk, raw: defaults[fk] }));
  }, [defaults, mapping]);
  // Fields already claimed by a default → disabled as column targets (the other
  // half of the either-a-column-or-a-default rule; DefaultValuesSection hides
  // mapped fields, this hides default fields in the mapper).
  const reservedDefaultKeys = useMemo(() => new Set(Object.keys(defaults)), [defaults]);

  const totalRows = inspection?.totalRows ?? 0;
  const firstData = (inspection?.headerRow ?? headerRow) + 1;
  const hiBound   = Math.max(firstData, totalRows);
  const effFrom = range.mode === 'all' ? firstData
    : Math.min(Math.max(firstData, range.from || firstData), hiBound);
  const effTo = range.mode === 'all' ? totalRows
    : Math.min(Math.max(effFrom, range.to || totalRows), hiBound);
  const spanCount = range.mode === 'all'
    ? (inspection?.dataRowCount ?? 0)
    : Math.max(0, effTo - effFrom + 1);

  const canImport = phase === 'config' && !!inspection
    && inspection.colCount > 0 && inspection.dataRowCount > 0
    && mappedCount > 0 && spanCount > 0 && (!!newTable || matchMode === 'add' || !!keyField)
    && nf.ready;

  // Prepare the dry-run preview: fetch link-option indexes for mapped link
  // fields (so link cells resolve to real linked rows), coerce every row, then
  // show the preview grid. The COMMIT (runImport) reuses these exact rows.
  const prepareImport = useCallback(async () => {
    if (!wb || !sheet || !inspection) return;
    setError(null);
    setPhase('preparing');
    const linkFields = mappedFields.filter(isLinkField);
    const linkIndexes = {};
    await Promise.all(linkFields.map(async (f) => {
      const fid = parseInt(String(f.field_key).replace('field_', ''), 10);
      let opts = [];
      try { opts = await getBrLinkOptionIndex(tableId, fid); } catch { opts = []; }
      const m = new Map();
      for (const o of (Array.isArray(opts) ? opts : [])) {
        const k = normLabel(o?.label);
        if (k && !m.has(k)) m.set(k, o.id);      // first wins on duplicate labels
      }
      linkIndexes[f.field_key] = m;
    }));
    const built = buildRows({
      matrix: matrix || readMatrix(wb, sheet), headers: inspection.headers, mapping, fields: allFields,
      fromRow: effFrom, toRow: effTo, decimalMode, dateMode, linkIndexes, defaults: activeDefaults, tableId,
    });
    let states = null;   // T2433: sheet row -> 'new' | 'update' | 'skip'
    if (keyField) {
      try {
        ({ states } = await lookupRows({ tableId, pageId, widgetId, mode: matchMode, keyField, matchCase, fields,
                                         rows: built.rows.filter(r => !r.emptyPayload) }));
      } catch (e) {
        setError(e?.message || 'Could not check which rows already exist.');
        setPhase('config');
        return;
      }
    }
    setPreview({ ...built, linkIndexes, states });
    // S7: default "create options" ON for every field with missing values (designer only).
    const flags = {};
    if (canManagePresets) for (const m of (built.missingOptions || [])) flags[m.fieldKey] = true;
    setCreateOptionFlags(flags);
    setPhase('preview');
  }, [wb, sheet, inspection, mappedFields, mapping, fields, allFields, matrix, effFrom, effTo, decimalMode, dateMode, tableId, activeDefaults, canManagePresets, keyField, matchMode, matchCase, pageId, widgetId]);

  // Commit the reviewed rows. Reuses the preview build (link resolution already
  // done); only rows with something to write are POSTed, empty-payload rows are
  // counted as skipped. Chunked bulk-create with between-chunk abort (T72-S3).
  // T2440: a run that ends before any row is written -- a structure step was
  // refused, or nothing was left to write -- still names and can undo what it made.
  const finishEarly = useCallback((tid, structure, failures, skippedEmpty) => {
    runUndoGuardRef.current = recordImportUndo({
      tableId: tid, pageId, widgetId, createdIds: [], updates: [], onImported,
      createdFields: newTable ? [] : structure.fields, createdTable: structure.table, onTableDeleted: () => onImported?.(),
    });
    setResult({ inserted: 0, total: 0, failures, cellErrors: [], skippedEmpty, warned: 0, createdIds: [], structure, aborted: false });
    setPhase('done');
    if (structure.table) onTableCreated?.(structure.table);
    else if (structure.fields.length) onImported?.();
  }, [pageId, widgetId, onImported, newTable, onTableCreated]);

  const runImport = useCallback(async () => {
    let built = preview;
    if (!built || !Array.isArray(built.rows)) return;

    // T2440: STRUCTURE FIRST. Nothing was created before this click; now the new
    // table and/or the new fields are made, the mapping is pointed at their real
    // ids, and the rows below are rebuilt against them. A refusal half way stops
    // the import before any row is written and the summary offers to remove what
    // was already made (same Undo as a finished run).
    let tid = tableId, effFields = fields, effMapping = mapping, structure = { table: null, fields: [] }, rebuild = false;
    if (newColumns.length) {
      setError(null);
      setPhase('preparing');
      const res = await nf.buildStructure(tableId);
      ({ tid, effFields, effMapping, structure } = res);
      if (res.error) { finishEarly(tid, structure, [{ sheetRow: '-', msg: res.error }], 0); return; }
      setMapping(effMapping);
      rebuild = true;
    }

    // S7: create missing select/multi options first (designer only) → rebuild the
    // rows against the patched fields so previously-missing values resolve to the
    // freshly-created option ids, then import as usual.
    const toCreate = canManagePresets
      ? (built.missingOptions || []).filter(m => createOptionFlags[m.fieldKey] && m.values.length && !isNewKey(m.fieldKey))
      : [];
    if (toCreate.length || rebuild) {
      setError(null);
      setPhase('preparing');
      try {
        const patchedFields = effFields.map(f => ({ ...f }));
        const byKey = new Map(patchedFields.map(f => [f.field_key, f]));
        for (const m of toCreate) {
          const f = byKey.get(m.fieldKey);
          if (!f) continue;
          const fid = parseInt(String(m.fieldKey).replace('field_', ''), 10);
          const res = await addSelectOptions(tableId, fid, m.values);
          if (Array.isArray(res?.select_options)) f.select_options = res.select_options;
          // T136 S5 tail: each column's option append is ONE tagged update_field
          // action -> one native undo step; added===0 (idempotent no-op) wrote
          // nothing, so no step. These steps stack UNDER the later `Import N
          // rows` data step, so Ctrl+Z removes the rows first, then the options.
          if (res?.added > 0) registerSchemaUndo(tableId, `Add ${res.added} option${res.added === 1 ? '' : 's'} "${f.name || m.fieldKey}"`);
        }
        built = buildRows({
          matrix: matrix || readMatrix(wb, sheet), headers: inspection.headers, mapping: effMapping, fields: patchedFields,
          fromRow: effFrom, toRow: effTo, decimalMode, dateMode,
          linkIndexes: preview.linkIndexes || null, defaults: activeDefaults, tableId: tid,
        });
        setPreview({ ...built, linkIndexes: preview.linkIndexes || null, states: preview.states || null });
      } catch (e) {
        // T2440 review: fields or a table already exist -- end with the summary and its Undo, never back to a stale preview.
        if (structure.table || structure.fields.length) { finishEarly(tid, structure, [{ sheetRow: '-', msg: e?.message || 'Could not create options.' }], 0); return; }
        setError(e?.message || 'Could not create options.'); setPhase('preview'); return;
      }
    }

    const rows = built.rows.filter(r => !r.emptyPayload);
    const skippedEmpty = (built.blankSkipped || 0) + (built.rows.length - rows.length);
    if (!rows.length) { finishEarly(tid, structure, [], skippedEmpty); return; }
    setProgress({ done: 0, total: rows.length });
    setPhase('importing');
    cancelRef.current = false; setAbortRequested(false); setUndoState('idle');
    // T1116 S4: the import is ACCEPTED, not awaited. One request hands the whole
    // set to a worker that owns the chunk loop, and progress comes from the job
    // row -- so it survives a refresh, and a run that dies while nobody is
    // watching is still reported instead of vanishing with the tab. The client
    // no longer chunks: a chunk boundary here would only duplicate one the
    // server already has, and the counter would drift from the work that
    // actually landed.
    let inserted = 0; const failures = []; let warned = 0; let createdIds = []; let createdIndex = null; let updatedIds = []; let updatedCount = 0; let notWanted = 0;
    // T2433: the old values of the records this run will overwrite, read just
    // before it starts -- without them undo could only remove the added rows.
    let found = null;
    if (keyField) {
      try {
        found = await lookupRows({ tableId, pageId, widgetId, mode: matchMode, keyField, matchCase, fields: effFields, rows, snapshot: true });
      } catch (e) {
        setError(e?.message || 'Could not check which rows already exist.');
        setPhase('config');
        return;
      }
    }
    for (const r of rows) { if (r.issues.some(x => !x.hard)) warned++; }
    let accepted = null;
    try {
      // T853: the page/widget context travels so the server can enforce
      // allowImportPerms. Without it bulk-create cannot tell an import from any
      // other mass-add and the Import role chip would hide a button while the
      // request still went through -- the exact gap T838 is about.
      accepted = await bulkCreateBrRows(tid, rows.map(r => r.payload), pageId, widgetId,
                                        { mode: 'async', ...(keyField ? { keyFieldId: keyField, importMode: matchMode, ignoreCase: !matchCase } : {}) });
    } catch (e) {
      // T2605: no answer in time is not a refusal -- the server may have accepted the run.
      const unknown = !!e?.isTimeout;
      for (const r of rows) failures.push({ sheetRow: r.sheetRow, unknown, msg: unknown ? 'No answer from the server: the import may still be running.' : (e?.message || 'request failed') });
    }
    if (accepted?.job_id) {
      jobIdRef.current = accepted.job_id;
      const job = await watchJob(accepted.job_id, {
        onProgress: (done, total) => setProgress({ done, total: total || rows.length }),
      });
      jobIdRef.current = null;
      const res = job?.result || {};
      createdIds = (res.created_ids || []).filter(id => id != null);
      inserted = createdIds.length; createdIndex = res.created_index;
      updatedCount = res.updated || 0; updatedIds = res.updated_ids || []; notWanted = res.skipped || 0;
      failures.push(...failedRows(res.failures, rows));
      if (job && !res.unknown && !['done', 'cancelled'].includes(job.status)) {
        // interrupted / error / unknown: an import that did not finish must say
        // so in the summary. Reporting inserted-vs-total and nothing else would
        // read as a clean partial run.
        failures.push({ sheetRow: '?', msg: job.error || `import ${job.status || 'did not complete'}` });
      }
      setProgress({ done: job?.done ?? inserted, total: rows.length });
    } else if (accepted && Array.isArray(accepted.created)) {
      // Server without the async path: it ran the insert synchronously and
      // answered with the finished result. The rows exist -- do not re-send.
      inserted = accepted.created.length;
      createdIds = [...accepted.created]; createdIndex = accepted.created_index;
      updatedIds = accepted.updated || []; updatedCount = updatedIds.length; notWanted = (accepted.skipped || []).length;
      failures.push(...failedRows(accepted.failures, rows));
      setProgress({ done: rows.length, total: rows.length });
    }
    const { problems, linked } = await linkImportedRows({ tableId: tid, pageId, widgetId, rows, createdIds, createdIndex, updatedIds, matched: found?.ids, jobId: accepted?.job_id });   // T2626
    const cellErrors = rows.flatMap(r =>
      r.issues.filter(x => x.hard).map(x => ({ sheetRow: r.sheetRow, field: x.field, msg: x.msg })))
      .concat(problems);
    // T136 S1: the run joins the session-global undo, so Ctrl+Z keeps working
    // after the modal closes.
    const updates = undoableUpdates(found, rows, updatedIds, linked);
    runUndoGuardRef.current = recordImportUndo({ tableId: tid, pageId, widgetId, createdIds, updates, onImported,
      createdFields: newTable ? [] : structure.fields, createdTable: structure.table, onTableDeleted: () => onImported?.() });
    setResult({ inserted, total: rows.length, failures, cellErrors, skippedEmpty, warned, notWanted,
                createdIds, updatedCount, undoable: updates.length, aborted: cancelRef.current, structure });
    setPhase('done');
    if (structure.table) onTableCreated?.(structure.table);
    else if (inserted > 0 || updatedCount > 0 || structure.fields.length) onImported?.();
  }, [preview, tableId, onImported, canManagePresets, createOptionFlags, fields, wb, sheet, inspection, mapping, effFrom, effTo, decimalMode, dateMode, activeDefaults, keyField, matchMode, matchCase, pageId, widgetId,
      newColumns, newTable, nf, matrix, onTableCreated, finishEarly]);

  // Undo the whole run (works after an Abort too). Shares its guard with Ctrl+Z.
  const undoImport = useCallback(async (force = false) => {
    const guard = runUndoGuardRef.current;
    if (!guard || undoState === 'busy') return;
    setUndoState('busy');
    try {
      await guard.revert({ force });
      setUndoState('done');
      setResult(prev => (prev ? { ...prev, undone: true } : prev));
    } catch (e) {
      setError(e?.message || null); setUndoState(e?.needsConfirm ? 'confirm' : 'error');   // T2440: changed since import
    }
  }, [undoState]);

  // ── presets (S2) ─────────────────────────────────────────────────────────
  // Apply a saved preset (or null = back to auto-map). Setting activePreset
  // re-derives the mapping via the effect above; header row / decimal mode are
  // applied here. If the header row changes, inspection recomputes and the range
  // resets to "all" (correct — the data span shifted).
  const applyPreset = useCallback((preset) => {
    setActivePreset(preset || null); loadMatch(preset);
    if (preset) {
      setHeaderRow(Math.max(1, parseInt(preset.header_row, 10) || 1));
      if (['auto', 'dot', 'comma'].includes(preset.decimal_mode)) setDecimalMode(preset.decimal_mode);
      if (['auto', 'dmy', 'mdy', 'ymd'].includes(preset.date_mode)) setDateMode(preset.date_mode);
      setDefaults(preset.defaults && typeof preset.defaults === 'object' ? preset.defaults : {});
    } else {
      setDefaults({});
    }
  }, [loadMatch]);

  // Save the current mapping as a named preset. Captures only mapped columns
  // (header label + field_key + index) plus header row + decimal mode. The saved
  // preset becomes active; the mapping is unchanged (it already matches).
  const savePreset = useCallback(async (name) => {
    if (!inspection) return;
    const columns = presetFromMapping({ headers: inspection.headers, mapping, fields });
    if (!columns.length) return;
    setPresetBusy(true);
    try {
      const created = await createImportPreset(tableId, {
        name,
        header_row:   inspection.headerRow,
        decimal_mode: decimalMode,
        date_mode:    dateMode,
        columns,
        defaults,
        match_mode:   matchMode,
        key_field:    keyField,
        match_case:   matchCase,
      });
      setPresets(prev => [...prev, created]);
      setActivePreset(created);
    } catch (e) {
      setError(e?.message || 'Could not save preset.');
    } finally {
      setPresetBusy(false);
    }
  }, [inspection, mapping, fields, decimalMode, dateMode, tableId, defaults, matchMode, keyField, matchCase]);

  // Delete a preset by id; clears the active selection if it was the one removed
  // (which re-derives the mapping back to auto-map via the effect).
  const removePreset = useCallback(async (presetId) => {
    setPresetBusy(true);
    try {
      const res = await deleteImportPreset(tableId, presetId);
      setPresets(Array.isArray(res?.presets) ? res.presets : []);
      setActivePreset(prev => (prev && prev.id === presetId ? null : prev));
    } catch (e) {
      setError(e?.message || 'Could not delete preset.');
    } finally {
      setPresetBusy(false);
    }
  }, [tableId]);

  const { boxRef, boxStyle, onGrip } = useImportResize();   // T2079
  if (!open) return null;

  const onDrop = (e) => {
    e.preventDefault(); setDragOver(false);
    const f = e.dataTransfer?.files?.[0];
    if (f) handleFile(f);
  };

  const inputCls = mkInputCls('form');
  const reviewCount = range.mode === 'all' ? (inspection?.dataRowCount ?? 0) : spanCount;
  const reviewLabel = `Review ${reviewCount} row${reviewCount === 1 ? '' : 's'}`;
  const previewImportCount = preview ? preview.rows.filter(r => !r.emptyPayload && preview.states?.get(r.sheetRow) !== 'skip').length : 0;

  return portal(
    <div className="fixed inset-0 z-[100] flex items-center justify-center bg-backdrop" onMouseDown={close}>
      <div ref={boxRef} className="relative flex flex-col w-[640px] max-w-overlay rounded-2xl bg-surface shadow-modal" style={boxStyle} onMouseDown={e => e.stopPropagation()}>

        {/* Header */}
        <div className="flex items-center justify-between px-5 py-4 border-b border-line">
          <div className="flex items-center gap-2 min-w-0">
            <FileSpreadsheet size={18} style={{ color: ACCENT }} className="flex-shrink-0" />
            <h2 className="text-sm font-semibold text-fg truncate">
              {newTable ? 'New table from file' : <>Import{tableName ? <span className="font-normal text-fg-faint"> · into {tableName}</span> : null}</>}
            </h2>
          </div>
          <button onClick={close} disabled={busyRef.current} className="text-fg-faint hover:text-fg-2 disabled:opacity-40"><X size={18} /></button>
        </div>

        {/* Body */}
        <div className="px-5 py-4 space-y-4 flex-1 min-h-0 overflow-auto">

          {/* ── DONE: summary ── */}
          {phase === 'done' && <ImportSummary result={result} />}
          {phase === 'done' && error && (
            <div className="text-xs text-red-600">{error}</div>
          )}

          {/* ── IMPORTING: progress ── */}
          {phase === 'importing' && (
            <ImportProgress progress={progress} abortRequested={abortRequested}
                            onAbort={() => {
                              cancelRef.current = true; setAbortRequested(true);
                              // T1116 S4: stop the WORKER, not just this loop. The job finishes the batch
                              // already handed to Baserow and then stops; rows already imported stay, and
                              // the summary's Undo removes them if that is what the user meant.
                              if (jobIdRef.current) apiPost(`/api/jobs/${jobIdRef.current}/cancel`, {}).catch(() => {});
                            }} />
          )}

          {/* ── PREPARING: building the preview (fetching link options) ── */}
          {phase === 'preparing' && (
            <div className="py-8 flex items-center justify-center gap-2 text-sm text-fg-faint">
              <Loader2 size={16} className="animate-spin" style={{ color: ACCENT }} /> Preparing preview…
            </div>
          )}

          {/* ── PREVIEW: dry run ── */}
          {phase === 'preview' && preview && (
            <ImportPreview columns={preview.columns} rows={preview.rows} blankSkipped={preview.blankSkipped} states={preview.states}
                           missingOptions={preview.missingOptions} createFlags={createOptionFlags}
                           onToggleCreate={fk => setCreateOptionFlags(f => ({ ...f, [fk]: !f[fk] }))}
                           canCreate={canManagePresets}
                           creates={nf.creates} />
          )}

          {/* ── CONFIG ── */}
          {phase === 'config' && (
            <>
              {/* File picker / dropzone */}
              {!wb && (
                <div
                  onClick={() => inputRef.current?.click()}
                  onDragOver={e => { e.preventDefault(); setDragOver(true); }}
                  onDragLeave={() => setDragOver(false)}
                  onDrop={onDrop}
                  className="rounded-lg border-2 border-dashed p-7 text-center cursor-pointer transition-colors"
                  style={{ borderColor: dragOver ? ACCENT : 'var(--line)', background: dragOver ? 'rgb(var(--accent-tint-rgb) / 0.06)' : 'transparent' }}
                >
                  {parsing ? (
                    <div className="flex items-center justify-center gap-2 text-sm text-fg-faint">
                      <Loader2 size={16} className="animate-spin" /> Reading {fileName}…
                    </div>
                  ) : (
                    <>
                      <Upload size={22} className="mx-auto mb-2 text-fg-faint" />
                      <div className="text-sm text-fg-2">Drop a spreadsheet here, or <span style={{ color: ACCENT }} className="font-medium">browse</span></div>
                      <div className="text-xs text-fg-faint mt-1">.xlsx, .xls or .csv</div>
                    </>
                  )}
                  <input ref={inputRef} type="file" accept=".xlsx,.xls,.csv" className="hidden"
                         onChange={e => { handleFile(e.target.files?.[0]); e.target.value = ''; }} />
                </div>
              )}

              {/* Error */}
              {error && (
                <div className="flex items-start gap-2 text-sm text-red-600 bg-red-50 border border-red-100 rounded-lg px-3 py-2">
                  <AlertCircle size={14} className="flex-shrink-0 mt-0.5" /> <span>{error}</span>
                </div>
              )}

              {/* Loaded workbook */}
              {wb && (
                <>
                  <div className="flex items-center justify-between gap-3">
                    <div className="flex items-center gap-2 text-sm text-fg-2 min-w-0">
                      <FileSpreadsheet size={14} className="text-fg-faint flex-shrink-0" />
                      <span className="truncate">{fileName}</span>
                    </div>
                    <button onClick={resetFile} className="text-xs text-fg-faint hover:text-fg-2 flex-shrink-0">Choose different file</button>
                  </div>

                  <SourceControls sheets={sheets} sheet={sheet} onSheet={setSheet} csvText={csvText} csvDelim={csvDelim}
                                  csvDetected={csvDetected} onCsvDelim={applyCsvDelim} headerRow={headerRow} onHeaderRow={setHeaderRow}
                                  inspection={inspection} inputCls={inputCls} />

                  {newTable && inspection && (
                    <label className="block">
                      <span className="block text-xs font-medium text-fg-2 mb-1">Table name</span>
                      <input value={newTableName} onChange={e => nf.setNewTableName(e.target.value)} data-import-table-name
                             className={inputCls} style={{ width: '100%' }} />
                    </label>
                  )}

                  {!newTable && <PresetBar
                    presets={presets}
                    activeId={activePreset?.id || null}
                    onSelect={applyPreset}
                    onSave={savePreset}
                    onDelete={removePreset}
                    canSave={mappedCount > 0}
                    canManage={canManagePresets}
                    busy={presetBusy}
                    loading={presetsLoading}
                  />}

                  {/* Empty-ish guards */}
                  {inspection && inspection.colCount === 0 && (
                    <div className="text-sm text-fg-faint">Row {headerRow} is empty — pick the row that holds your column titles.</div>
                  )}
                  {inspection && inspection.colCount > 0 && inspection.dataRowCount === 0 && (
                    <div className="text-xs text-amber-600">No data rows found below the header row — check the header row number.</div>
                  )}
                  {inspection && inspection.duplicateLabels.length > 0 && (
                    <div className="text-xs text-amber-600">Duplicate column titles: {inspection.duplicateLabels.join(', ')}. Each maps independently.</div>
                  )}

                  {/* Mapping + range */}
                  {inspection && inspection.colCount > 0 && inspection.dataRowCount > 0 && (
                    <>
                      {!newTable && <MatchSection mode={matchMode} onMode={setMatchMode} keyField={keyField} onKey={setKeyChoice}
                                    matchCase={matchCase} onMatchCase={setMatchCase}
                                    mappedFields={existingMapped} />}

                      <ColumnMapper headers={inspection.headers} fields={allFields} mapping={mapping} onChange={setMapping}
                                    reservedKeys={reservedDefaultKeys}
                                    canCreate={!!newTable || canCreateFields} specs={specs || undefined} onSpec={nf.onSpec} nameErrors={nameErrors}
                                    newTable={!!newTable} primaryIndex={primaryIndex} onPrimary={nf.setPrimaryIndex} />

                      {!newTable && <DefaultValuesSection tableId={tableId} fields={fields} mapping={mapping}
                                            defaults={defaults} onChange={setDefaults} />}

                      {hasNumeric && (
                        <ModeToggle label="Decimal" value={decimalMode} onChange={setDecimalMode}
                                    options={[['auto', 'Auto'], ['dot', '.'], ['comma', ',']]}
                                    hint="how to read “1,234” in text cells (real numbers are unaffected)" />
                      )}

                      {hasDate && (
                        <ModeToggle label="Day format" value={dateMode} onChange={setDateMode}
                                    options={[['auto', 'Auto'], ['dmy', 'D/M/Y'], ['mdy', 'M/D/Y'], ['ymd', 'Y-M-D']]}
                                    hint="how to read “01.02.2026” in text cells (Auto follows the field’s own date format)" />
                      )}

                      <RowRangePicker headerRow={inspection.headerRow} totalRows={totalRows}
                                      mode={range.mode} from={range.from} to={range.to} onChange={setRange} />

                      {mappedCount === 0 && (
                        <div className="text-xs text-fg-faint">{newTable ? 'Include at least one column.' : 'Map at least one column to a field to import.'}</div>
                      )}
                      {newTable && primaryIndex != null && !isNewKey(mapping[primaryIndex]) && mappedCount > 0 && (
                        <div className="text-xs text-amber-600">The primary field's column is left out - mark another column with the star.</div>
                      )}
                    </>
                  )}
                </>
              )}
            </>
          )}
        </div>

        {/* Footer */}
        <div className="flex justify-end gap-2 px-5 py-4 border-t border-line">
          {phase === 'done' ? (
            <>
              <UndoImport show={!!runUndoGuardRef.current && !result?.undone} result={result} state={undoState} error={error} onUndo={undoImport} onKeep={() => setUndoState('idle')} />
              <button onClick={resetFile} disabled={undoState === 'busy'} className="px-3 py-1.5 text-sm rounded-lg text-fg-2 hover:bg-surface-2 disabled:opacity-40">Import another file</button>
              <button onClick={close} disabled={undoState === 'busy'} className="px-3 py-1.5 text-sm rounded-lg text-accent-fg disabled:opacity-40" style={{ background: ACCENT }}>Done</button>
            </>
          ) : phase === 'preview' ? (
            <>
              <button onClick={() => { setPreview(null); setCreateOptionFlags({}); setPhase('config'); }}
                      className="mr-auto px-3 py-1.5 text-sm rounded-lg text-fg-2 hover:bg-surface-2">← Back</button>
              <button onClick={close} className="px-3 py-1.5 text-sm rounded-lg text-fg-2 hover:bg-surface-2">Close</button>
              <button onClick={runImport} disabled={previewImportCount === 0}
                      className="px-3 py-1.5 text-sm rounded-lg text-accent-fg disabled:opacity-40" style={{ background: ACCENT }}>
                Import {previewImportCount} row{previewImportCount === 1 ? '' : 's'}
              </button>
            </>
          ) : (
            <>
              <button onClick={close} disabled={busyRef.current}
                      className="px-3 py-1.5 text-sm rounded-lg text-fg-2 hover:bg-surface-2 disabled:opacity-40">
                {phase === 'importing' ? 'Importing…' : phase === 'preparing' ? 'Preparing…' : 'Close'}
              </button>
              {phase === 'config' && wb && (
                <button onClick={prepareImport} disabled={!canImport}
                        className="px-3 py-1.5 text-sm rounded-lg text-accent-fg disabled:opacity-40"
                        style={{ background: ACCENT }}>
                  {reviewLabel}
                </button>
              )}
              {phase === 'preparing' && (
                <button disabled
                        className="px-3 py-1.5 text-sm rounded-lg text-accent-fg opacity-60 flex items-center gap-1.5"
                        style={{ background: ACCENT }}>
                  <Loader2 size={14} className="animate-spin" /> Preparing…
                </button>
              )}
            </>
          )}
        </div><ResizeHandle onPointerDown={onGrip} />
      </div>
    </div>,
    document.body
  );
}
