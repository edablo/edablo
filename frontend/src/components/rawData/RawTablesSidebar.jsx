// SPDX-License-Identifier: AGPL-3.0-or-later
// components/rawData/RawTablesSidebar.jsx
// T81 S2: the Raw Data LEFT PANEL relocated 1:1 from RawDataPage.jsx -- the
// single-base flat list (database accordion + search + table rows + New table)
// and the T38 multi-base grouped variant, with drag-to-reorder (dnd-kit
// sensors live here; the persisting handleDragEnd stays in the page). Pure
// presentation: every piece of state and every mutation arrives as a prop.
import { DndContext, closestCenter } from '@dnd-kit/core';
import useDndSensors from '../../hooks/useDndSensors';
import { SortableContext, verticalListSortingStrategy } from '@dnd-kit/sortable';
import { Database, Search, ChevronRight, ChevronDown, Plus, MoreVertical, ArrowDownAZ, FileSpreadsheet } from 'lucide-react';
import { TableAccessButton } from './TableAccessDialog';   // T2139
import { ACCENT } from '../../constants';
import Spinner from '../Spinner';
import { InlineNameInput, TableListItem, SortableTableListItem } from './RawSidebarBits';
import TrashedTablesButton from './TrashedTablesButton';

export default function RawTablesSidebar({
  tables, error, filteredTables,
  search, setSearch,
  isOwner, mayBuild, canEdit, activeId, navigate,   // T2416: isOwner = table access only
  issuesByTable = {},   // T235: tableId(string) -> {error,warn}, drives the status dot
  dbInfo, dbExpanded, setDbExpanded,
  bases, isMultiBase,
  collapsedBases, setCollapsedBases,
  creating, setCreating,
  createInBase, setCreateInBase,
  createTable, renamingId, setRenamingId,
  commitRename, openMenu,
  handleSortAZ, handleDragEnd, dndEnabled,
  setMenuState, setMutErr, mutErr,
  setDbMenuState,
  canAddDatabase, maxDatabases, setShowAddDb,
  onTableRestored,   // T1049: refetch the list after a restore
  onNewFromFile = null,   // T2440: (appId|null) -> open "New table from file"
}) {
  // Drag-to-reorder sensors (owner-only; dndEnabled is computed by the page).
  const dndSensors = useDndSensors();
  const accessBtn = isOwner && tables && tables.length > 0 && <TableAccessButton tables={tables} />;   // T2139


  // Render a table-row list (drag-reorder when enabled, flat otherwise) for a
  // given subset — shared by the flat single-base list and per-base groups.
  // Each call wraps its own DndContext so reorders stay within one base.
  const renderRows = (rows) => (
    dndEnabled ? (
      <DndContext sensors={dndSensors} collisionDetection={closestCenter} onDragEnd={handleDragEnd}>
        <SortableContext items={rows.map(t => t.id)} strategy={verticalListSortingStrategy}>
          {rows.map(t => (
            <SortableTableListItem
              key={t.id}
              table={t}
              issues={issuesByTable[String(t.id)] || null}
              active={t.id === activeId}
              renaming={renamingId === t.id}
              showActions={canEdit}
              onClick={() => navigate(`/workspace/databases/${t.id}`)}
              onMenu={openMenu}
              onRenameCommit={name => commitRename(t.id, name)}
              onRenameCancel={() => setRenamingId(null)}
            />
          ))}
        </SortableContext>
      </DndContext>
    ) : (
      rows.map(t => (
        <TableListItem
          key={t.id}
          table={t}
          issues={issuesByTable[String(t.id)] || null}
          active={t.id === activeId}
          renaming={renamingId === t.id}
          showActions={canEdit}
          onClick={() => navigate(`/workspace/databases/${t.id}`)}
          onMenu={openMenu}
          onRenameCommit={name => commitRename(t.id, name)}
          onRenameCancel={() => setRenamingId(null)}
        />
      ))
    )
  );

  return (<>
        {/* ── Left panel: table list ── */}
        <div className="flex flex-col flex-shrink-0 border-r border-line overflow-hidden bg-surface-2" style={{ width: 220 }}>
          {/* Header "Databases" usunięty — sidebar już pokazuje DATABASE > Databases,
              wyświetlanie go tu drugi raz było redundantne (the maintainer UX decision 2026-06). */}

          {/* T38-S4: multi-base panel — global search/sort on top, then one
              collapsible node per base (tables filtered by base_id). Single-base
              tenants keep the flat panel below (gated on !isMultiBase). */}
          {isMultiBase && (
            <>
              {/* Global search + Sort A→Z (filters/sorts across every base) */}
              <div className="px-2 py-2 border-b border-line">
                <div className="flex items-center gap-1.5">
                  <div className="relative flex-1">
                    <Search size={12} className="absolute left-2 top-1/2 -translate-y-1/2 text-fg-faint pointer-events-none" />
                    <input
                      type="text"
                      value={search}
                      onChange={e => setSearch(e.target.value)}
                      placeholder="Search tables…"
                      className="w-full pl-6 pr-2 py-1.5 text-xs border border-line rounded-lg bg-surface text-fg outline-none"
                    />
                  </div>
                  {mayBuild && tables && tables.length > 1 && (
                    <button
                      onClick={handleSortAZ}
                      title="Sort A→Z"
                      className="flex-shrink-0 p-1.5 rounded-lg text-fg-faint hover:bg-surface-2 hover:text-fg-2 transition-colors">
                      <ArrowDownAZ size={14} />
                    </button>
                  )}
                  {accessBtn}
                </div>
              </div>

              <div className="flex-1 overflow-y-auto py-1 px-1">
                {tables === null ? (
                  <div className="flex justify-center pt-6"><Spinner /></div>
                ) : error ? (
                  <p className="text-xs text-red-500 px-3 py-2">{error}</p>
                ) : (
                  bases.map((base, bi) => {
                    const baseRows = filteredTables.filter(t => t.base_id === base.id);
                    const collapsed = !!collapsedBases[base.id];
                    const isPrimary = bi === 0;   // primary (home) base is always first
                    return (
                      <div key={base.id} className="mb-1">
                        {/* T30/T31.3: base node header — toggle + hover ⋮ / right-click → DbMenu
                            with THIS base as context (Duplicate base / Snapshot / Export). */}
                        <div
                          className="flex items-center rounded-lg hover:bg-surface transition-colors group"
                          onContextMenu={(e) => { e.preventDefault(); setDbMenuState({ anchor: e.currentTarget, base }); }}>
                          <button
                            onClick={() => setCollapsedBases(s => ({ ...s, [base.id]: !s[base.id] }))}
                            className="flex items-center gap-1.5 flex-1 min-w-0 px-1.5 py-1.5 text-left">
                            {collapsed
                              ? <ChevronRight size={14} className="flex-shrink-0 text-fg-faint" />
                              : <ChevronDown size={14} className="flex-shrink-0 text-fg-faint" />}
                            <Database size={12} className="flex-shrink-0" style={{ color: ACCENT, opacity: 0.8 }} />
                            <span className="truncate text-xs font-medium text-fg-2">{base.name}</span>
                            {isPrimary && (
                              <span className="text-2xs uppercase tracking-wide text-fg-faint border border-line rounded-lg px-1 leading-tight flex-shrink-0">primary</span>
                            )}
                            <span className="ml-auto text-2xs text-fg-faint flex-shrink-0">{baseRows.length}</span>
                          </button>
                          <button
                            onClick={(e) => { e.stopPropagation(); setDbMenuState({ anchor: e.currentTarget, base }); }}
                            title="Base options"
                            className="flex-shrink-0 p-1 mr-1 rounded-lg text-fg-faint opacity-0 group-hover:opacity-100 [@media(hover:none)]:opacity-100 hover:bg-surface-2 hover:text-fg-2 transition-colors">
                            <MoreVertical size={14} />
                          </button>
                        </div>
                        {!collapsed && (
                          <div style={{ paddingLeft: 4 }}>   {/* T237: tighter nesting indent */}
                            {createInBase === base.id && (
                              <div className="px-1 py-0.5 mb-0.5">
                                <InlineNameInput initial="" placeholder="New table name…"
                                  onCommit={(nm) => createTable(nm, base.id)} onCancel={() => setCreateInBase(null)} />
                              </div>
                            )}
                            {baseRows.length === 0 ? (
                              <p className="text-2xs text-fg-faint px-3 py-1.5">
                                {search ? 'No matching tables' : 'No tables'}
                              </p>
                            ) : renderRows(baseRows)}
                            {/* + New table — per base; the table is created in THIS base (T38-S5). */}
                            {canEdit && tables !== null && !error && createInBase !== base.id && (
                              <NewTableRow onNew={() => { setCreateInBase(base.id); setMenuState(null); setMutErr(null); }}
                                           onFromFile={onNewFromFile ? () => { setMenuState(null); setMutErr(null); onNewFromFile(base.id); } : null} />
                            )}
                          </div>
                        )}
                      </div>
                    );
                  })
                )}
              </div>

            </>
          )}

          {/* Database node — expandable accordion; tables nest under it.
              ⋯ hover button + right-click → DbMenu (Snapshot / Duplicate / Export).
              One database today (tenant Baserow app); E6 will list several here. */}
          {!isMultiBase && dbInfo && (
            <div
              className="flex items-center border-b border-line text-fg-2 hover:bg-surface transition-colors group"
              onContextMenu={(e) => { e.preventDefault(); setDbMenuState({ anchor: e.currentTarget }); }}
            >
              <button
                onClick={() => setDbExpanded(e => !e)}
                className="flex items-center gap-1.5 flex-1 min-w-0 text-left pl-2.5 py-2">
                {dbExpanded
                  ? <ChevronDown size={14} className="flex-shrink-0 text-fg-faint" />
                  : <ChevronRight size={14} className="flex-shrink-0 text-fg-faint" />}
                <Database size={14} className="flex-shrink-0" style={{ color: ACCENT, opacity: 0.8 }} />
                {/* T237: matches the app sidebar section headers (text-xs font-medium). */}
                <span className="truncate text-xs font-medium">{dbInfo.name}</span>
              </button>
              <button
                onClick={(e) => { e.stopPropagation(); setDbMenuState({ anchor: e.currentTarget }); }}
                title="Base options"
                className="flex-shrink-0 p-1 mr-1.5 rounded-lg text-fg-faint opacity-0 group-hover:opacity-100 [@media(hover:none)]:opacity-100 hover:bg-surface-2 hover:text-fg-2 transition-colors">
                <MoreVertical size={14} />
              </button>
            </div>
          )}

          {/* Search + table list — collapse with the database node (single-base) */}
          {!isMultiBase && (!dbInfo || dbExpanded) && (
          <>
          {/* Search + Sort */}
          <div className="px-2 py-2 border-b border-line">
            <div className="flex items-center gap-1.5">
              <div className="relative flex-1">
                <Search size={12} className="absolute left-2 top-1/2 -translate-y-1/2 text-fg-faint pointer-events-none" />
                <input
                  type="text"
                  value={search}
                  onChange={e => setSearch(e.target.value)}
                  placeholder="Search tables…"
                  className="w-full pl-6 pr-2 py-1.5 text-xs border border-line rounded-lg bg-surface text-fg outline-none"
                />
              </div>
              {mayBuild && tables && tables.length > 1 && (
                <button
                  onClick={handleSortAZ}
                  title="Sort A→Z"
                  className="flex-shrink-0 p-1.5 rounded-lg text-fg-faint hover:bg-surface-2 hover:text-fg-2 transition-colors">
                  <ArrowDownAZ size={14} />
                </button>
              )}
                  {accessBtn}
            </div>
          </div>

          {/* Table list */}
          <div className="flex-1 overflow-y-auto py-1 px-1" style={dbInfo ? { paddingLeft: 4 } : undefined}>   {/* T237: tighter nesting indent */}
            {/* New-table inline input (S3) */}
            {creating && (
              <div className="px-1 py-0.5 mb-0.5">
                <InlineNameInput initial="" placeholder="New table name…"
                  onCommit={createTable} onCancel={() => setCreating(false)} />
              </div>
            )}

            {tables === null ? (
              <div className="flex justify-center pt-6"><Spinner /></div>
            ) : error ? (
              <p className="text-xs text-red-500 px-3 py-2">{error}</p>
            ) : filteredTables.length === 0 ? (
              !creating && (
                <p className="text-xs text-fg-faint px-3 py-4 text-center">
                  {search ? 'No matching tables' : 'No tables found'}
                </p>
              )
            ) : (
              renderRows(filteredTables)
            )}
            {/* + New table — last item in the scrollable list, same UX pattern as
                the + column at the end of the column strip: the add action lives at
                the END of the list, never in a sticky footer. Only visible when the
                DB node is expanded (this block is already gated by dbExpanded). */}
            {canEdit && tables !== null && !error && !creating && (
              <NewTableRow onNew={() => { setCreating(true); setMenuState(null); setMutErr(null); }}
                           onFromFile={onNewFromFile ? () => { setMenuState(null); setMutErr(null); onNewFromFile(null); } : null} />
            )}
          </div>
          </>
          )}

          {/* Mutation error line (S3) */}
          {mutErr && <p className="text-xs text-red-500 px-3 py-1.5 border-t border-line">{mutErr}</p>}

          {/* + Add database (owner) — create a new base or connect an existing
              unassigned one. Shown only when the operator-set limit leaves a free
              slot (max_databases > current bases); covers single- and multi-base. */}
          {canAddDatabase && (
            <div className="px-2 py-0.5 border-t border-line">
              <button onClick={() => setShowAddDb(true)}
                className="w-full flex items-center gap-1.5 px-2 py-1.5 text-xs rounded-lg text-fg-faint hover:text-fg-2 hover:bg-surface-2 transition-colors">
                <Plus size={14} style={{ color: ACCENT }} />
                <span className="flex-1 text-left">Add database</span>
                <span className="text-2xs text-fg-faint">{bases.length}/{maxDatabases}</span>
              </button>
            </div>
          )}

          {/* T1049: deleted tables are recoverable while Baserow's trash entry
              is still pending. Sits in the shared footer, not under a base
              node - a trashed table has no base node to hang under any more.
              Owner-only, matching the owner-only endpoints. */}
          {mayBuild && <TrashedTablesButton onRestored={onTableRestored} />}

          {/* Footer: table count */}
          {tables !== null && (
            <div className="px-3 py-1.5 border-t border-line text-xs text-fg-faint">
              {tables.length} table{tables.length !== 1 ? 's' : ''}
            </div>
          )}
        </div>
  </>);
}

// T2440: "+ New table" and, beside it, "From file" -- a table built from a
// spreadsheet's columns and rows in one go. One row component for both the
// single-base list and each base of a multi-base tree.
function NewTableRow({ onNew, onFromFile }) {
  return (
    <div className="flex items-center gap-1 mt-0.5">
      <button onClick={onNew}
        className="flex-1 min-w-0 flex items-center gap-1.5 px-2 py-1.5 text-xs text-fg-faint hover:text-fg-2 hover:bg-surface-2 rounded-lg transition-colors">
        <Plus size={14} style={{ color: ACCENT }} />
        <span>New table</span>
      </button>
      {onFromFile && (
        <button onClick={onFromFile} title="New table from a CSV or Excel file" data-new-table-from-file
          className="flex-shrink-0 flex items-center gap-1 px-2 py-1.5 text-xs text-fg-faint hover:text-fg-2 hover:bg-surface-2 rounded-lg transition-colors">
          <FileSpreadsheet size={14} />
          <span>From file</span>
        </button>
      )}
    </div>
  );
}
