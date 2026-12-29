// SPDX-License-Identifier: AGPL-3.0-or-later
// components/table/TableGridModals.jsx -- every dialog the grid can raise
// (T1179 S6, split out of TableGrid.jsx at 1709 lines).
//
// Bulk edit, public link, attachments, the row-delete confirm, the
// duplicate-field prompt, Excel import, field delete, PDF preview: overlays that
// share nothing except the grid they hang off. They were the last 343 lines of a
// 1709-line render and they are the part nobody needs to read while working on
// the TABLE itself -- which is what makes them worth their own file.
//
// The long prop list is honest rather than hidden: these dialogs really do read
// that much grid state, and threading it explicitly keeps the coupling visible
// instead of burying it in a context nobody remembers to update. It was MEASURED
// (48 names) and nothing here reads anything defined after it -- the check that
// decides whether a block can move, and the one S4 skipped.

import portal from '../../utils/portal';
import { useTableGridModals } from './TableGridContext';   // T1479
import { fieldLabel } from '../../utils/fieldMeta';   // T1347
import SmartPortal from '../SmartPortal';
import RowContextMenu from './RowContextMenu';
import AddColumnPicker from './AddColumnPicker';
import { lazyDialog } from '../lazyPart';
import ExcelImportModal from '../LazyExcelImportModal';   // T1448: xlsx loads with the dialog, not with the page
import { canDesign, canBuild } from '../../utils/roles';
import { apiPost } from '../../api/client';
import { showToast } from '../../utils/toast';
import { undoStore } from '../../state/undoStore';
import { rowTitle } from '../../utils/undoLabels';
import AttachmentModal from '../AttachmentModal';
import CellExpandPopover from '../CellExpandPopover';
import TableOverlays from './TableOverlays';
import { Check } from 'lucide-react';
import { EMPTY_LIST } from '../../utils/stableEmpty';   // T1557: a fresh [] per parent render re-proposes the mapping and discards the user's columns



// T2647: the dialogs below are a third of the grid's code and most visits open none of them.
const BulkEditModal = lazyDialog(() => import('./BulkEditModal'), 'bulkedit');
const PublicLinkModal = lazyDialog(() => import('./PublicLinkModal'), 'publiclink');
const ColumnSettingsPopover = lazyDialog(() => import('../widgetConfig/ColumnSettingsPopover'), 'columnsettings');
const FieldEditorModal = lazyDialog(() => import('../FieldEditorModal'), 'fieldeditor');
const FieldDependenciesModal = lazyDialog(() => import('../FieldDependenciesModal'), 'fielddeps');
const PdfPreviewModal = lazyDialog(() => import('../PdfPreviewModal'), 'pdfpreview');   // T839: widget-scope export opens a preview

const fileRefs = (list) => (list || []).map(f => ({ name: f.name, visible_name: f.visible_name || f.name }));

// T2494: a file added, deleted or renamed in the files window of a cell is an undo step like any
// cell edit (the manual promises Ctrl+Z for files; only the record card had it).
async function saveFiles(patchCell, { tableId, rowId, ft, row, dataKeys, pageId, widgetId }, before, after) {
  await patchCell(tableId, rowId, { [ft]: after });
  const title = rowTitle(row, Object.values(dataKeys ?? {}));
  undoStore.record([{ tableId, rowId, ft, oldVal: fileRefs(before), newVal: after }],
    title ? `${ft} — ${title}` : `Edit "${ft}"`, { op: 'cell', ctx: { pageId, widgetId } });
}

export default function TableGridModals() {
  // T1479: these arrived as 112 props, written out at the call site and again
  // here. Same names, same values -- now read from the provider next door.
  const {
  actionWidgetId,
  addColPicker,
  aiExtract,
  allowAdd,
  allowBulkEdit,
  allowCopy,
  allowDelete,
  allowEnlarge,
  allowExcelImport,
  allowPublicLink,
  allowUserGrouping,
  allowUserSort,
  brRows,
  brSourceId,
  closePdfPreview,
  colSettings,
  d4CreateFilter,
  d4Duplicate,
  d4InsertLeft,
  d4InsertRight,
  dataKeyRef,
  depsField,
  doFieldDuplicate,
  execDelete,
  fieldEditor,
  fieldMetaRef,
  freezePrimaryCol, canEditFreeze = false,   // T1941: widgets edit their view's frozenCols from the header too
  handleBulkDuplicate,
  handleCopyCells,
  handleDuplicateRow,
  handleEnlargeRow,
  handleFieldEditorSaved,
  handleInsertAbove,
  handleInsertBelow,
  handleSortingChange,
  leadColPicker,
  loadBrData,
  onAddFieldEnd,
  onColVisibilityChange,
  onColumnPropChange,
  onFieldFormatChange,
  onUnlinkRow,
  patchCell,
  pdfPreview,
  publicLinkFormId,
  rawColMenu,
  scopeRowIds,
  setAddColPicker,
  setBrRows,
  setColSettings,
  setDepsField,
  setFieldEditor,
  setInsertTarget,
  setLeadColPicker,
  setUserGrouping,
  tableId,
  widgetColConfig,
  widgetId,
  attachmentModal,
  bulkEditColsFor,
  bulkEditOpen,
  canBrowseRaw,
  canEditSchema,
  changeLeadColMode,
  commitCell,
  confirmDeleteState,
  duplicateFieldPrompt,
  editMode,
  expandCell,
  fieldTitlesRef,
  frozenColsMap,
  getCollaboratorOptions,
  getLabel,
  handleBulkEditApply,
  headerSel,
  importFields,
  importOpen,
  isLocked,
  leadColMode,
  pageId,
  publicLinkRowId,
  rawArrange,
  resetFreeze,
  rowMenuAnchor,
  rowMenuOpenId,
  rtPreview,
  schemaMapRef,
  selectedRows,
  setAttachmentModal,
  setBulkEditOpen,
  setConfirmDeleteState,
  setDelFields,
  setDuplicateFieldPrompt,
  setExpandCell,
  setFreezeUpToHere,
  setImportOpen,
  setPublicLinkRowId,
  setRowMenuOpenId,
  setRtPreview,
  setSelectedRows,
  user,
  widgetColConfigRef,
  } = useTableGridModals();
  return (
    <>
      {bulkEditOpen && (
        <BulkEditModal
          cols={bulkEditColsFor()}
          count={selectedRows.size}
          tableId={brSourceId ?? tableId}
          collaborators={getCollaboratorOptions()}
          onApply={handleBulkEditApply}
          onClose={() => setBulkEditOpen(false)}
        />
      )}
      {publicLinkRowId != null && portal(
        <PublicLinkModal
          tableId={brSourceId ?? tableId}
          rowId={publicLinkRowId}
          row={(brRows ?? []).find(r => (r.Id ?? r.id) === publicLinkRowId) ?? null}
          defaultFormId={publicLinkFormId}
          onClose={() => setPublicLinkRowId(null)}
        />, document.body)}
      {attachmentModal && portal(
        <AttachmentModal
          files={attachmentModal.files}
          readOnly={attachmentModal.readOnly}
          title={attachmentModal.fieldTitle}
          initialSortKey={attachmentModal.sortAlpha ? 'name' : null}
          maxFiles={attachmentModal.maxFiles ?? null} limits={attachmentModal.limits}
          uploadCtx={{ /* T1556 */ tableId: brSourceId ?? tableId, field: attachmentModal.fieldTitle }}
          onClose={() => setAttachmentModal(null)}
          onFilesChange={async (newFiles) => {
            const { rowId: _amRid, colId: _amCid, fieldTitle: _amFt } = attachmentModal;
            const _amDk = dataKeyRef.current[_amCid] ?? _amCid;
            const _amPayload = fileRefs(newFiles);
            const _amSnap = brRows?.find(r => (r.Id ?? r.id) === _amRid);
            // Optimistic duplicate placeholder (tmp_ id): the files are ALREADY in
            // Baserow storage (the modal uploaded them); only the row-reference PATCH
            // would hit a nonexistent tmp_ id. Show them locally and buffer the
            // reference list on the row (_pendingEdits); useRowOps flushes it via
            // patchCell on swap. Same path as link/cell edits on the placeholder.
            if (_amSnap?._optimistic) {
              setBrRows(prev => prev?.map(r => {
                if ((r.Id ?? r.id) !== _amRid) return r;
                const others = (r._pendingEdits ?? []).filter(e => e.dk !== _amDk);
                return { ...r, [_amDk]: newFiles, _pendingEdits: [...others, { dk: _amDk, ft: _amFt, value: _amPayload }] };
              }) ?? null);
              setAttachmentModal(p => p ? { ...p, files: newFiles } : null);
              return;
            }
            setBrRows(prev => prev?.map(r => (r.Id ?? r.id) === _amRid ? { ...r, [_amDk]: newFiles } : r) ?? null);
            setAttachmentModal(p => p ? { ...p, files: newFiles } : null);
            if (brSourceId) {
              try {
                await saveFiles(patchCell, { tableId: brSourceId, rowId: _amRid, ft: _amFt, row: _amSnap, dataKeys: dataKeyRef.current, pageId, widgetId: actionWidgetId || widgetId }, attachmentModal.files, _amPayload);
              } catch { showToast('Save failed — changes not applied.'); }
            }
          }}
        />,
        document.body
      )}

      {fieldEditor != null && brSourceId && (
        <FieldEditorModal
          tableId={brSourceId}
          fieldId={fieldEditor.fid}
          initialDelete={!!fieldEditor.del}
          onClose={() => { setFieldEditor(null); setInsertTarget(null); }}
          onSaved={handleFieldEditorSaved}
        />
      )}
      {leadColPicker && (
        <SmartPortal anchor={leadColPicker.anchor} onClose={() => setLeadColPicker(null)} placement="bottom-start" zIndex={10100}>
          <div data-dropdown-keep
            style={{ background:'var(--surface)', border:'1px solid var(--line)', borderRadius:'calc(8px * var(--radius-factor, 1))',
                     boxShadow:'var(--shadow-menu)', padding:4, minWidth:210 }}>
            <p className="text-2xs" style={{ color:'var(--fg-faint)', padding:'4px 10px 2px', fontWeight:600, textTransform:'uppercase', letterSpacing:'0.05em' }}>Row numbers</p>
            {[{value:'order',label:'Display order'},{value:'rowid',label:'Row identifier (DB id)'}].map(op => (
              <button key={op.value}
                onClick={() => { changeLeadColMode(op.value); setLeadColPicker(null); }}
                className="text-xs" style={{ width:'100%', display:'flex', alignItems:'center', justifyContent:'space-between',
                         textAlign:'left', borderRadius:'calc(8px * var(--radius-factor, 1))', padding:'6px 10px',
                         border:'none', background:'transparent', borderLeft: leadColMode === op.value ? '2px solid var(--accent)' : '2px solid transparent',
                         color:'var(--fg-2)', cursor:'pointer' }}>
                <span>{op.label}</span>
                {leadColMode === op.value && <Check size={14} color="var(--accent)" />}
              </button>
            ))}
          </div>
        </SmartPortal>
      )}
      {depsField != null && brSourceId && (
        <FieldDependenciesModal
          tableId={brSourceId}
          fieldId={depsField}
          onClose={() => setDepsField(null)}
        />
      )}
      {/* T72-S3: Excel import on the interface table widget. Only mounted when the
          owner/designer turned the widget toggle on (importOpen can only flip via
          the toolbar button, which is likewise gated). Same modal as Raw Data;
          fields come from the technician-safe import-schema endpoint. Preset
          management follows the designer capability (technicians apply, owner
          manages); the create-row path independently gates the writes. */}
      {allowExcelImport && (
        <ExcelImportModal
          open={importOpen}
          onClose={() => setImportOpen(false)}
          tableId={brSourceId ?? tableId}
          fields={importFields || EMPTY_LIST}
          pageId={pageId}
          widgetId={actionWidgetId || widgetId}
          onImported={() => { try { loadBrData(brSourceId, widgetColConfigRef.current ?? {}); } catch {} }}
          canManagePresets={canDesign(user)} canCreateFields={canDesign(user)}   // T2440: + Create field; POST .../fields re-checks schema edit
        />
      )}
      {/* Designer "+" at the end of the header row: reveal a column hidden in
          THIS view. Same write path as the WCP Columns section / column popover
          (onColVisibilityChange -> columns[id].visible), so nothing new to
          persist. The list is computed at RENDER time (schemaMapRef is a ref —
          a useMemo would read it stale) and stays open after a pick so several
          columns can be brought back in one go; widgetColConfig changing
          re-renders it. Offered: fields explicitly hidden (visible === false)
          plus [T2011] schema fields absent from a non-empty colOrder; onPick
          sends visibility AND colOrder, so both kinds render after a pick. */}
      {addColPicker && (() => {
        const cols = widgetColConfig?.columns ?? {};
        const sm   = schemaMapRef.current ?? {};
        const ord  = (widgetColConfig?.colOrder?.length > 0) ? widgetColConfig.colOrder : Object.keys(cols);
        const seq  = [...ord, ...Object.keys(sm).filter(id => !ord.includes(id))];
        // [T2011] A field missing from a non-empty colOrder is hidden too: the
        // grid renders colOrder only, and ColumnsSection merges such fields as
        // visible:false WITHOUT persisting, so the saved config has no entry.
        const hasOrder = (widgetColConfig?.colOrder?.length ?? 0) > 0;
        const hidden = seq
          .filter(id => cols[id]?.visible === false || (hasOrder && !ord.includes(id)))
          .map(id => ({ id, title: fieldTitlesRef.current?.[id] ?? sm[id]?.title ?? id, uidt: sm[id]?.uidt ?? '' }));
        return (
          <AddColumnPicker
            anchor={addColPicker.anchor}
            fields={hidden}
            onCreateField={onAddFieldEnd ? () => { setAddColPicker(null); onAddFieldEnd(); } : null}
            onPick={(id) => {
              // The revealed column must land at the END of the table, and each
              // further pick after it -- otherwise a column returns to its old
              // slot in colOrder and picking A then B renders them B, A.
              // Visibility and order have to travel in ONE call: the canvas /
              // drilldown writers merge each patch onto a config snapshot taken
              // from props, so two calls in the same tick would make the second
              // clobber the first. Base order falls back to the SCHEMA order
              // (not Object.keys(columns)) because that is what an empty
              // colOrder renders as -- deriving it from the columns map could
              // reshuffle or drop fields that have no entry there.
              const smKeys = Object.keys(sm);
              const base = (widgetColConfig?.colOrder?.length > 0)
                ? [...widgetColConfig.colOrder]
                : (smKeys.length ? smKeys : Object.keys(cols));
              // [T2011] With a saved colOrder, do NOT append the other schema
              // fields missing from it: absent from colOrder = hidden, and
              // adding them without visible:false would reveal them all at once.
              const full = hasOrder ? base : [...base, ...smKeys.filter(k => !base.includes(k))];
              onColVisibilityChange?.(id, true, { colOrder: [...full.filter(k => k !== id), id] });
            }}
            onClose={() => setAddColPicker(null)}
          />
        );
      })()}
      {colSettings && (() => {
        const fid = colSettings.fieldId;
        const cols = widgetColConfig?.columns ?? {};
        const cd = cols[fid] ?? {};
        const sm = schemaMapRef.current?.[fid] ?? {};
        return (
          <ColumnSettingsPopover
            hideTrigger externalAnchor={colSettings.anchor}
            forceOpen onForceClose={() => setColSettings(null)}
            fieldId={fid} fieldTitle={fieldTitlesRef.current?.[fid] ?? fid}
            uidt={sm.uidt ?? ''} isVis={cd.visible !== false}
            fieldSchema={sm}   /* T1530: field_meta.location -- the Code option greys out where it cannot work */
            rawColMenu={rawColMenu}
            colData={cd} fieldFormat={widgetColConfig?.fieldFormats?.[fid]} locked={isLocked(fid)}
            inheritedLabel={fieldLabel(sm) || fieldTitlesRef.current?.[fid] || fid}   /* T264: what an empty local Label inherits; T1347 one function */
            onLockToggle={(id, v) => onColumnPropChange?.(id, 'locked', v || undefined)}
            onToggle={(id) => onColVisibilityChange?.(id, !(cols[id]?.visible !== false))}
            onColPatch={(patch) => Object.entries(patch).forEach(([k, v]) => onColumnPropChange?.(fid, k, v))}
            onFormatPatch={(patch) => onFieldFormatChange?.(fid, patch)}
            onFormatReset={() => onFieldFormatChange?.(fid, null)}
            linkTableId={sm.link_row_table_id}
            tableId={brSourceId}
            onEditField={canEditSchema && brSourceId ? (fid2) => { const _n = parseInt(String(fid2).split('_')[1], 10); if (!isNaN(_n)) setFieldEditor({ fid: _n, del: false }); } : null}
            onShowDependencies={canBrowseRaw && brSourceId ? (fid2) => { const _n = parseInt(String(fid2).split('_')[1], 10); if (!isNaN(_n)) setDepsField(_n); } : null}
            onInsertLeft={d4InsertLeft}
            onInsertRight={d4InsertRight}
            onDuplicate={d4Duplicate}
            onCreateFilter={rawColMenu ? (fid2) => { setColSettings(null); rawArrange('filter', { fieldId: fid2 }); } : d4CreateFilter}
            onSortAsc={rawColMenu ? (fid2) => rawArrange('sort', { sorting: [{ id: fid2, desc: false }] }) : (allowUserSort ? (fid2) => handleSortingChange([{ id: fid2, desc: false }]) : null)}
            onSortDesc={rawColMenu ? (fid2) => rawArrange('sort', { sorting: [{ id: fid2, desc: true }] }) : (allowUserSort ? (fid2) => handleSortingChange([{ id: fid2, desc: true }]) : null)}
            onGroupBy={rawColMenu ? (fid2) => rawArrange('group', { fieldId: fid2 }) : (allowUserGrouping ? (fid2) => setUserGrouping([{ fieldId: fid2, fieldName: fieldTitlesRef.current?.[fid2] ?? fid2, defaultCollapsed: false, desc: false }]) : null)}
            editMode={editMode}
            selCount={headerSel.count}
            onDeleteSelected={canEditSchema && brSourceId && headerSel.count > 1 ? () => {
              // Synthetic/computed columns and the primary field are dropped here
              // rather than failing later in the run: the primary cannot be
              // deleted at all (Baserow protects it) and only real field_N ids
              // have a schema endpoint. The dialog then names exactly what will
              // go, which may be fewer columns than are selected.
              // The id is NUMERIC from here on: the grid speaks 'field_9165' but
              // every /api/raw/.../fields/{field_id} route takes an int, and a
              // prefixed id comes back as a 422 whose FastAPI detail array
              // stringifies to "[object Object]" (T1091 fix, ace4dd40 shipped
              // the prefixed form and could not delete anything).
              const list = headerSel.ids
                .filter(id => /^field_\d+$/.test(String(id)) && !schemaMapRef.current?.[id]?.primary)
                .map(id => ({ id: parseInt(String(id).split('_')[1], 10), label: getLabel(id) }))
                .filter(f => !isNaN(f.id));
              if (list.length) setDelFields(list);
            } : null}
            isPrimary={!!schemaMapRef.current?.[fid]?.primary}
            onSetPrimary={canBuild(user) && brSourceId ?   /* T2416: schema edit = owner or designer */ async (fid2) => {
              const numId = parseInt(String(fid2).split('_')[1], 10);
              if (isNaN(numId)) return;
              try {
                await apiPost(`/api/raw/tables/${brSourceId}/set-primary-field`, { field_id: numId });
                // Raw Data renders columns from the saved view colOrder (not PG
                // order), so moving the primary to the left also needs a view-
                // config reorder. RawDataPage owns the saved-views state; it
                // listens for this event and splices field_key to the front of
                // every saved view's colOrder. (The backend PG reorder still
                // covers the synthetic / never-saved view via schema-changed.)
                window.dispatchEvent(new CustomEvent('edablo:raw-set-primary', { detail: { tableId: brSourceId, fieldKey: fid2 } }));
                window.dispatchEvent(new CustomEvent('edablo:schema-changed', { detail: { tableId: brSourceId } }));
                showToast('Primary field changed', 'success');
              } catch (e) {
                showToast('Failed to change primary field: ' + (e?.message ?? 'error'));
              }
            } : null}
            isFrozenEnd={frozenColsMap != null && Object.keys(frozenColsMap).at(-1) === fid}
            onSetFreezeUpToHere={canEditFreeze ? setFreezeUpToHere : null}
            onResetFreeze={canEditFreeze && frozenColsMap && (Object.keys(frozenColsMap).length > 1 || !freezePrimaryCol) ? resetFreeze : null}
          />
        );
      })()}
      <RowContextMenu
        rowMenuOpenId={rowMenuOpenId}
        rowMenuAnchor={rowMenuAnchor}
        setRowMenuOpenId={setRowMenuOpenId}
        selectedRows={selectedRows}
        allowAdd={allowAdd}
        allowCopy={allowCopy}
        allowDelete={allowDelete}
        allowBulkEdit={allowBulkEdit}
        allowPublicLink={allowPublicLink}
        allowEnlarge={allowEnlarge}
        onUnlink={onUnlinkRow}
        onBulkEdit={(id) => { if (!selectedRows.has(id)) setSelectedRows(new Set([id])); setBulkEditOpen(true); }}
        onPublicLink={(id) => setPublicLinkRowId(id)}
        onAiExtract={(() => {
          // T25: valid config -> handler, else null (menu item hidden). Two
          // source kinds: attachment (needs sourceFieldId) or fields (needs
          // >=1 context field; the modal expands them into placeholders).
          const ax = aiExtract;
          if (!ax || !Array.isArray(ax.mapping)) return null;
          const rows = ax.mapping.filter(m => m && m.fieldId && String(m.label || '').trim());
          if (!rows.length) return null;
          const sk = ax.sourceKind === 'fields' ? 'fields' : 'attachment';
          const ctx = Array.isArray(ax.contextFieldIds) ? ax.contextFieldIds.filter(Boolean) : [];
          if (sk === 'attachment' && !ax.sourceFieldId) return null;
          if (sk === 'fields' && !ctx.length) return null;
          return (rid) => {
            const instructions = {};
            rows.forEach(m => { instructions[m.fieldId] = String(m.label).trim(); });
            const req = { fieldIds: rows.map(m => m.fieldId), instructions,
                          source: sk === 'attachment'
                            ? { kind: 'attachment', field_id: ax.sourceFieldId }
                            : { kind: 'fields' } };
            if (sk === 'fields') req.contextFieldIds = ctx;
            if (['haiku', 'sonnet', 'opus'].includes(ax.model)) req.model = ax.model;
            window.dispatchEvent(new CustomEvent('edablo:ai-extract', { detail: {
              tableId: brSourceId ?? tableId, rowId: rid, kind: 'extract', requests: [req],
              pageId, widgetId: actionWidgetId || widgetId,   // T1578: the origin rides with the job
            }}));
          };
        })()}
        onAiFill={Object.values(fieldMetaRef?.current || {}).some(e => e?.ai_fill?.enabled === true) ? (rid) => {
            // T24 S2: config-mode fill. The engine takes ONE source per call, so
            // group the enabled ai_fill fields by source signature client-side
            // (batch-by-source) and send one request per group.
            const groups = new Map();
            Object.entries(fieldMetaRef.current || {}).forEach(([fid, e]) => {
              const af = e && e.ai_fill;
              if (!af || af.enabled !== true) return;
              const src = af.source || {};
              const sig = String(src.kind || '') + '|' + (src.kind === 'attachment' ? String(src.field_id || '') : '');
              if (!groups.has(sig)) groups.set(sig, []);
              groups.get(sig).push(fid);
            });
            const requests = [...groups.values()].map(fieldIds => ({ fieldIds }));
            if (!requests.length) return;
            window.dispatchEvent(new CustomEvent('edablo:ai-extract', { detail: {
              tableId: brSourceId ?? tableId, rowId: rid, kind: 'fill', requests,
              pageId, widgetId: actionWidgetId || widgetId,   // T1578: the origin rides with the job
            }}));
          } : null}
        handleInsertAbove={handleInsertAbove}
        handleInsertBelow={handleInsertBelow}
        handleBulkDuplicate={handleBulkDuplicate}
        handleDuplicateRow={handleDuplicateRow}
        handleCopyCells={handleCopyCells}
        handleEnlargeRow={handleEnlargeRow}
        setConfirmDeleteState={setConfirmDeleteState}
      />
      <TableOverlays
        rtPreview={rtPreview} setRtPreview={setRtPreview}
        confirmDeleteState={confirmDeleteState} setConfirmDeleteState={setConfirmDeleteState} execDelete={execDelete}
        linkedDelete={scopeRowIds != null} linkedTableId={tableId}
        duplicateFieldPrompt={duplicateFieldPrompt} setDuplicateFieldPrompt={setDuplicateFieldPrompt} doFieldDuplicate={doFieldDuplicate}
      />
      {expandCell && (
        <CellExpandPopover
          value={expandCell.value}
          chips={expandCell.chips ?? null}
          editorType={expandCell.editorType}
          fieldTitle={expandCell.fieldTitle}
          canEdit={expandCell.canEdit}
          anchorRect={expandCell.rect}
          options={expandCell.options ?? []}
          onClose={() => setExpandCell(null)}
          onSave={v => { commitCell(expandCell.rowId, expandCell.colId, v); setExpandCell(null); }}
        />
      )}
      {/* T839: the widget's own PDF opens HERE rather than dropping a file, the
          same way every other export has behaved since T782 -- Print and Save sit
          side by side in the viewer's toolbar. */}
      {pdfPreview && (
        <PdfPreviewModal
          blob={pdfPreview.blob}
          filename={pdfPreview.filename}
          onClose={closePdfPreview}
        />
      )}
    </>
  );
}
