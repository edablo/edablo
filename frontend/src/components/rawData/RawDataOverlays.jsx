// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * RawDataOverlays.jsx (T1482)
 *
 * Every portal, modal and floating host of the Raw Data page, lifted out of
 * RawDataPage.jsx verbatim. The page had sat at 1170 lines against a 1169 cap
 * since 2026-08-31, and the size ratchet only checks files a push touches --
 * so the breach was invisible until somebody edited the page, and then it
 * landed on that person for one line they did not write. Three audits in a row
 * named this cut (2026-09-02, 09-04, 09-06).
 *
 * T1482 was honest that this was line-count relief, not a design improvement:
 * forty-nine props was the measure of the problem. T1562 finished the job. The
 * page's state is no longer flat, so the interface is two objects and eighteen
 * values instead of forty-nine loose names.
 *
 * THE PROPERTY THAT SURVIVED THAT CHANGE, because it is the reason this file
 * was safe to create at all: T1482's prop list was not hand-written -- it was
 * the free-variable set of the moved JSX, computed with espree (names READ but
 * not BOUND by the fragment), so a forgotten prop was impossible rather than
 * merely unlikely. It matters because the failure is silent: a forgotten prop
 * does not crash, it quietly stops opening a modal.
 *
 * Grouping the pairs into an object would normally give that up -- `ov.setDepsOpn`
 * is not an error anywhere, it is `undefined` until somebody clicks. So the
 * computation moved into a guard that runs on every push instead of once, at
 * the move: test_raw_overlays_props.cjs (free variables, plus every key taken
 * matched against every key the hooks promise, in both directions).
 */
import useRawAccess               from '../../hooks/useRawAccess';
import { useAuth }                from '../../context/AuthContext';
import { canBuild }               from '../../utils/roles';   // T2416
import Spinner                    from '../Spinner';
import SmartPortal                from '../SmartPortal';
import RecordHostStack            from '../RecordHostStack';
import RecordFormHost             from '../RecordFormHost';
import RecordDeleteHost           from '../RecordDeleteHost';
import RecordLayoutsManagerHost   from '../RecordLayoutsManagerHost';
import AiExtractMount             from '../AiExtractMount';
import TableDeleteModal           from '../TableDeleteModal';
import NotifRulesPanel            from '../NotifRulesPanel';   // T1745
import TableDependenciesModal     from '../TableDependenciesModal';
import FieldDependenciesModal     from '../FieldDependenciesModal';
import FieldEditorModal           from '../FieldEditorModal';
import DefaultValuesPanel         from '../DefaultValuesPanel';
import AddDatabaseModal           from '../AddDatabaseModal';
import ExcelImportModal           from '../LazyExcelImportModal';   // T1448: xlsx loads with the dialog, not with the page
import RawViewConfig              from '../widgetConfig/RawViewConfig';
import { DbMenu, RawTableMenu, TypeColorLegend } from './RawSidebarBits';
import TableAccessDialog          from './TableAccessDialog';   // T2139
import { useTableAccess, openTableAccessDialog, closeTableAccessDialog } from '../../state/tableAccess';
import { showToast }              from '../../utils/toast';
import { EMPTY_LIST } from '../../utils/stableEmpty';   // T1557: a fresh [] per parent render re-proposes the mapping and discards the user's columns

export default function RawDataOverlays({
  ov, admin,
  activeId, activeTable, bases, editViewId, fetchDbInfo, fetchTables,
  isOwner, maxDatabases, navigate, patchRawWidget, schema, setSchemaVer,
  setXrayMode, widget, xrayBuckets, xrayMode, xrayNavIdx, xrayNavigate,
}) {
  // T1562: two objects instead of thirty-one loose props. `ov` is which surface
  // is open (useRawDataOverlays), `admin` is what changes the workspace
  // (useRawAdminOps). Destructured here so the body below is unchanged -- and so
  // that a name nobody uses any more is reported by eslint, which a dead PROP
  // never is.
  const {
    cfgAnchor, defaultsOpen, setDefaultsOpen, notifOpen, setNotifOpen,
    deleteTarget, setDeleteTarget, depsOpen, setDepsOpen,
    editFieldId, setEditFieldId, fieldDepsId, setFieldDepsId,
    importOpen, setImportOpen, openSection, setOpenSection, fromFileBase, setFromFileBase,
    showAddDb, setShowAddDb, xrayLegendOpen, xrayAnchor,
    closeSection, closeXrayLegend,
  } = ov;
  const {
    cloneJob, dbMenuState, setDbMenuState, menuState, setMenuState,
    setRenamingId, detachBase, duplicateTable, makeSnapshot, startClone,
  } = admin;
  // T1629: the delete gate is DERIVED here rather than passed in. The props
  // guard (T1562) is right to refuse a twenty-second loose prop, and a
  // permission is not overlay state nor an admin op, so neither object is its
  // home either -- `useRawAccess` is the single source and it is synchronous.
  const { user } = useAuth();
  const mayBuild = canBuild(user);   // T2416: builder surfaces; isOwner = table access + databases
  const { canEdit } = useRawAccess(user);
  const _accessDialog = useTableAccess().dialog;   // T2139
  return (
    <>
        {/* S3: table ... menu (Rename / Delete) */}
        {menuState && (
          <SmartPortal anchor={menuState.anchor} placement="bottom-end" onClose={() => setMenuState(null)} zIndex={9500}>
            {/* T1629 (the maintainer, 2026-09-12): PARITY with the server. Delete moved onto
                the schema-edit capability in T1151; this menu kept it at owner for
                three weeks after, so a designer was refused a button the API would
                have honoured. The interlocks are NOT the gate and are untouched:
                the table delete still refuses without a snapshot from the last
                48 h (measured: 409). */}
            <RawTableMenu
              canDelete={canEdit}
              onRename={() => { const t = menuState.table; setMenuState(null); setRenamingId(t.id); }}
              onDuplicate={() => duplicateTable(menuState.table)}
              onDelete={() => { setDeleteTarget(menuState.table); setMenuState(null); }}
              onAccess={isOwner ? () => { const t = menuState.table; setMenuState(null); openTableAccessDialog(t); } : null}
              onClose={() => setMenuState(null)}
            />
          </SmartPortal>
        )}
        {/* T2139: "Who can see this table" + the all-tables overview, one dialog. */}
        {isOwner && _accessDialog && (
          <TableAccessDialog table={_accessDialog.table} tables={_accessDialog.tables}
                             onClose={closeTableAccessDialog} />
        )}
  
        {/* Per-view settings popover, one section at a time (Columns / Filter /
            Grouping / Sort / Colors) anchored under the clicked toolbar icon.
            zIndex 9400 keeps nested pickers' SmartPortals (default 9999) above it;
            their anchors live inside this portal so the data-dropdown-keep guard
            stops click-away false positives. */}
        {openSection && mayBuild && widget && activeId && cfgAnchor && (
          <SmartPortal anchor={cfgAnchor} placement="bottom-end" onClose={closeSection} zIndex={9400}>
            <RawViewConfig
              widget={widget}
              editViewId={editViewId}
              patchWidget={patchRawWidget}
              tableId={activeId}
              section={openSection}
              onRequestSection={(s) => setOpenSection(s)}
            />
          </SmartPortal>
        )}
  
        {/* Type X-ray legend — present field types in the active table; click a
            type to isolate. Ephemeral (nothing saved). zIndex matches the other
            owner-bar popovers. */}
        {xrayLegendOpen && xrayAnchor && (
          <SmartPortal anchor={xrayAnchor} placement="bottom-end" onClose={closeXrayLegend} zIndex={9400}>
            <TypeColorLegend
              buckets={xrayBuckets}
              mode={xrayMode}
              onSetMode={(m) => setXrayMode(m)}
              navIdx={xrayNavIdx}
              onNavigate={xrayNavigate}
              onClose={closeXrayLegend}
            />
          </SmartPortal>
        )}
  
        {/* S3: destructive delete (snapshot gate + type-name confirm) */}
        {deleteTarget && (
          <TableDeleteModal
            table={deleteTarget}
            onClose={() => setDeleteTarget(null)}
            onDeleted={(id) => {
              setDeleteTarget(null);
              fetchTables();
              if (id === activeId) navigate('/workspace/databases', { replace: true });
            }}
          />
        )}
  
        {/* EDEP: table-level Dependencies overview */}
        {depsOpen && activeId && (
          <TableDependenciesModal
            tableId={activeId}
            tableName={activeTable?.name}
            onClose={() => setDepsOpen(false)}
          />
        )}
  
        {/* T202: per-field Dependencies detail, opened from the Columns picker's
            broken marker. Page-level so the config popover may close underneath. */}
        {fieldDepsId != null && activeId && (
          <FieldDependenciesModal
            tableId={activeId}
            fieldId={fieldDepsId}
            onClose={() => setFieldDepsId(null)}
          />
        )}
  
        {/* T11: Default values overview — reads from the already-loaded schema;
            Edit delegates to FieldEditorModal (edit mode) via editFieldId. */}
        {defaultsOpen && activeId && (
          <DefaultValuesPanel
            tableId={activeId}
            fields={schema?.fields}
            onEditField={(fid) => setEditFieldId(fid)}
            onClose={() => setDefaultsOpen(false)}
          />
        )}
  
        {/* T1745: due-date reminders for this table. Owner-only server-side; the
            panel reads the SAME already-loaded schema DefaultValuesPanel does,
            so picking the date field costs no extra request. */}
        {notifOpen && activeId && (
          <NotifRulesPanel
            tableId={activeId}
            fields={schema?.fields || EMPTY_LIST}
            onClose={() => setNotifOpen(false)}
          />
        )}

        {/* T11: FieldEditorModal opened from DefaultValuesPanel to edit one field.
            Separate mount from the create flow — saving fires edablo:schema-changed,
            which refetches the schema so the panel reflects the new default. */}
        {editFieldId != null && activeId && (
          <FieldEditorModal
            tableId={activeId}
            fieldId={editFieldId}
            onClose={() => setEditFieldId(null)}
          />
        )}
  
        {/* T72 — Import from Excel (owner-only). Controlled by importOpen; passes the
            active table's live schema so the S1 mapper can target real fields. S0
            parses the workbook client-side and shows headers + data-row count. */}
        <ExcelImportModal
          pageId="__raw"   // T1269: named context; else the import undo is an anonymous delete the server now refuses
          open={importOpen}
          onClose={() => setImportOpen(false)}
          tableId={activeId}
          tableName={activeTable?.name}
          fields={schema?.fields || EMPTY_LIST}
          onImported={() => setSchemaVer(v => v + 1)}
          canCreateFields={canEdit}   // T2440: schema editors may create missing fields; the server re-checks
        />

        {/* T2440 S3 — New table -> From file. Same modal with no target table:
            Import makes the table (fields + rows) and we move to it; an Undo
            from its summary deletes it again and refreshes the list. */}
        <ExcelImportModal
          pageId="__raw"
          open={!!fromFileBase && canEdit}
          onClose={() => setFromFileBase(null)}
          tableId={null}
          fields={EMPTY_LIST}
          newTable={fromFileBase}
          canManagePresets={false}
          onImported={() => { fetchTables(); navigate('/workspace/databases'); }}   /* T2440: only Undo deletes the new table -- leave its URL */
          onTableCreated={(t) => { fetchTables(); if (t?.id) navigate(`/workspace/databases/${t.id}`); }}
        />
  
        {/* Database node ⋯ context menu — T30/T31.3: Duplicate base (native
            clone job, owner + free slot) / Snapshot (tenant-wide since T38-S6) /
            Export (soon). Carries the clicked base (multi-base ⋮); single-base
            falls back to the primary. Non-owners keep the read-only shell. */}
        {dbMenuState && (
          <SmartPortal anchor={dbMenuState.anchor} placement="bottom-end" onClose={() => setDbMenuState(null)} zIndex={9500}>
            <DbMenu
              onClose={() => setDbMenuState(null)}
              canDuplicate={isOwner && maxDatabases > 1 && bases.length < maxDatabases && !cloneJob}
              duplicateHint={cloneJob ? 'Duplicate already running' : 'Database limit reached — ask the operator to raise it'}
              onDuplicate={isOwner ? () => startClone(dbMenuState.base || bases[0]) : null}
              onSnapshot={mayBuild ? makeSnapshot : null}
              /* Detach is offered only for an EXTRA base of the caller's own
                 tenant: no base context (single-base node) or the primary means
                 there is nothing detachable, and the row stays absent. */
              onDetach={isOwner && dbMenuState.base && dbMenuState.base.id !== bases[0]?.id
                ? () => detachBase(dbMenuState.base) : null}
            />
          </SmartPortal>
        )}
  
        {/* T30: non-blocking clone progress card (corner pattern — the panel
            stays fully clickable while the duplicate job runs). */}
        {cloneJob && (
          <div className="fixed bottom-4 right-4 z-overlay flex items-center gap-2 px-3 py-2 rounded-lg shadow-menu"
               style={{ background: 'var(--surface)', border: '1px solid var(--line)' }}>
            <Spinner />
            <span className="text-sm text-fg-2">
              Duplicating {cloneJob.sourceName ? `"${cloneJob.sourceName}"` : 'base'}…
              {typeof cloneJob.progress === 'number' && cloneJob.progress > 0 ? ` ${cloneJob.progress}%` : ''}
            </span>
          </div>
        )}
  
        {/* Record drawer/modal stack + inline record-creation form (global
            event listeners; InterfacePage mounts its own — this route doesn't
            pass through it) */}
        <RecordHostStack />
        <RecordFormHost />
        <RecordDeleteHost />
        <AiExtractMount />
  
        {showAddDb && (
          <AddDatabaseModal
            onClose={() => setShowAddDb(false)}
            onAdded={(res) => {
              setShowAddDb(false);
              fetchDbInfo();   // refresh bases[] + max_databases (slot count)
              fetchTables();   // pick up the new base's tables + re-tag base groups
              showToast(res?.mode === 'connect' ? 'Database connected' : 'Database created', 'success');
            }}
          />
        )}
        {/* T944 follow-up: usage rows in the where-used modal navigate via
            edablo:open-record-layouts; without a mounted host that dispatch is a
            dead click on this page (the host otherwise lives only on
            InterfacePage). Owner-gated exactly like there. */}
        {mayBuild && <RecordLayoutsManagerHost />}
    </>
  );
}
