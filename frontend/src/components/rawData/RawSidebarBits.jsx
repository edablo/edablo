// SPDX-License-Identifier: AGPL-3.0-or-later
// components/rawData/RawSidebarBits.jsx
// T81 S2: the small self-contained Raw Data pieces relocated 1:1 from
// RawDataPage.jsx -- the inline create/rename input, the database and table
// context menus, the (sortable) table list row, the Type X-ray legend and the
// CopyId badge. All props-driven; state stays in RawDataPage.
import { useState, useRef } from 'react';
import { sevColor } from '../../utils/healthSeverity';
import { ACCENT } from '../../constants';
import useEscapeKey from '../../hooks/useEscapeKey';
import { useSortable } from '@dnd-kit/sortable';
import { CSS } from '@dnd-kit/utilities';
import {
  Database, ChevronRight, ChevronLeft, Pencil, Trash2, Copy, Workflow,
  AlignJustify, MoreVertical, GripVertical, Crosshair, Check, Unlink, Shield, Lock,
} from 'lucide-react';
import { useTableAccess, roleLabel } from '../../state/tableAccess';   // T2139
import { FieldTypeIcon } from '../../utils/fieldTypeIcon';
import ConfirmDelete from '../ConfirmDelete';

// ── Inline name input (create / rename) ─────────────────────────
// Self-contained so commit fires EXACTLY once: Enter / blur / click-outside
// commit, Escape cancels. The doneRef guard stops the unmount-triggered blur
// from double-firing after an Enter/Escape (locally-controlled input pattern).
function InlineNameInput({ initial, placeholder, onCommit, onCancel }) {
  const [val, setVal] = useState(initial || '');
  const doneRef = useRef(false);
  const finish = (commit) => {
    if (doneRef.current) return;
    doneRef.current = true;
    if (commit) onCommit(val); else onCancel();
  };
  return (
    <input
      autoFocus
      value={val}
      placeholder={placeholder}
      onChange={e => setVal(e.target.value)}
      onKeyDown={e => {
        if (e.key === 'Enter')  { e.preventDefault(); finish(true); }
        else if (e.key === 'Escape') { e.preventDefault(); finish(false); }
      }}
      onBlur={() => finish(true)}
      className="w-full px-2 py-1.5 text-sm rounded-lg bg-surface text-fg outline-none border"
      style={{ borderColor: ACCENT }}
    />
  );
}

// ── Database node context menu (⋯ hover on the DB accordion) ──────────────
// T30/T31.3: Duplicate base + Snapshot are REAL owner actions now (Duplicate =
// native Baserow clone job gated on a free database slot; Snapshot = the
// existing tenant-wide create — since T38-S6 one snapshot atomically covers
// every base, so a per-base variant is unnecessary). Export stays "soon".
// T1145: Detach — the inverse of "Connect existing" in AddDatabaseModal, and
// the only row here that is absent rather than disabled when it cannot apply:
// the PRIMARY base has no detach at all (it carries the tenant's users table),
// so offering it greyed out would advertise an action that can never exist for
// that node. It is the app's ONE click-twice control (ConfirmDelete), not a
// bespoke confirm — a detach is reversible, but it does pull a whole base out
// of the panel, so it earns the same gesture as a delete.
// Non-owners (no handlers passed) keep the original all-disabled shell.
function DbMenu({ onClose, onDuplicate, onSnapshot, onDetach, canDuplicate = false, duplicateHint = '' }) {
  useEscapeKey(onClose, true);
  const itemCls = 'w-full flex items-center gap-2 px-2.5 py-1.5 text-sm text-fg-2 rounded-lg hover:bg-surface-2 text-left';
  const soon = (icon, label, hint, badge) => (
    <div key={label} title={hint || ''}
      className="flex items-center gap-2 px-2.5 py-1.5 text-sm rounded-lg cursor-not-allowed select-none"
      style={{ color: 'var(--fg-faint)' }}>
      {icon}
      <span className="flex-1">{label}</span>
      <span className="text-2xs font-semibold px-1.5 py-0.5 rounded-lg"
        style={{ background: 'var(--surface-2)', color: 'var(--fg-faint)', letterSpacing: '0.03em' }}>
        {badge}
      </span>
    </div>
  );
  return (
    <div style={{ background: 'var(--surface)', border: '1px solid var(--line)', borderRadius: 'calc(8px * var(--radius-factor, 1))',
                  boxShadow: 'var(--shadow-menu)', padding: 4, minWidth: 170 }}>
      {onDuplicate && canDuplicate ? (
        <button onClick={onDuplicate} className={itemCls}>
          <Copy size={14} /> <span className="flex-1">Duplicate base</span>
        </button>
      ) : soon(<Copy size={14} />, 'Duplicate base',
               onDuplicate ? duplicateHint : '', onDuplicate ? 'off' : 'soon')}
      {onSnapshot ? (
        <button onClick={onSnapshot} className={itemCls}>
          <Workflow size={14} /> <span className="flex-1">Snapshot</span>
        </button>
      ) : soon(<Workflow size={14} />, 'Snapshot', '', 'soon')}
      {soon(<AlignJustify size={14} />, 'Export', '', 'soon')}
      {onDetach && (
        <ConfirmDelete
          variant="row"
          icon={Unlink}
          size={14}
          label="Detach base"
          confirmLabel="Click again to detach"
          title="Remove this base from the panel — the base and its data are kept and can be re-connected by id"
          onConfirm={onDetach}
          style={{ padding: '6px 10px', borderRadius: 'calc(8px * var(--radius-factor, 1))' }}
        />
      )}
    </div>
  );
}

// ── Table row context menu (S3; S4: Delete is owner-only, Rename follows
//    the schema-edit grant — the menu itself only renders for canEdit) ──
function RawTableMenu({ onRename, onDuplicate, onDelete, canDelete, onAccess, onClose }) {
  useEscapeKey(onClose, true);   // Escape; SmartPortal handles click-outside
  return (
    <div style={{ background: 'var(--surface)', border: '1px solid var(--line)', borderRadius: 'calc(8px * var(--radius-factor, 1))',
                  boxShadow: 'var(--shadow-menu)', padding: 4, minWidth: 150 }}>
      <button onClick={onRename}
        className="w-full flex items-center gap-2 px-2.5 py-1.5 text-sm text-fg-2 rounded-lg hover:bg-surface-2 text-left">
        <Pencil size={14} /> Rename
      </button>
      <button onClick={onDuplicate}
        className="w-full flex items-center gap-2 px-2.5 py-1.5 text-sm text-fg-2 rounded-lg hover:bg-surface-2 text-left">
        <Copy size={14} /> Duplicate
      </button>
      {onAccess && (
        <button onClick={onAccess}
          className="w-full flex items-center gap-2 px-2.5 py-1.5 text-sm text-fg-2 rounded-lg hover:bg-surface-2 text-left">
          <Shield size={14} /> Who can see this table
        </button>
      )}
      {canDelete && (
        <button onClick={onDelete}
          className="w-full flex items-center gap-2 px-2.5 py-1.5 text-sm rounded-lg hover:bg-surface-2 text-left"
          style={{ color: '#dc2626' }}>
          <Trash2 size={14} /> Delete
        </button>
      )}
    </div>
  );
}

// ── Table list item ─────────────────────────────────────────────
function TableListItem({ table, active, renaming, showActions, onClick, onMenu, onRenameCommit, onRenameCancel, dragHandleProps, issues = null }) {
  const _acc = useTableAccess();                                   // T2139 (before the early return: hooks)
  const _access = (_acc.tables || {})[String(table.id)] || [];
  if (renaming) {
    return (
      <div className="px-1 py-0.5">
        <InlineNameInput initial={table.name} onCommit={onRenameCommit} onCancel={onRenameCancel} />
      </div>
    );
  }
  // T237: the selection accent mirrors the app sidebar (SidebarNav sub-items) --
  // a 2px left rule only, no tinted block, so nothing eats horizontal space next
  // to the name. The rule is present in BOTH states (transparent when idle) so
  // selecting a table never shifts the label sideways.
  const baseStyle = { borderLeft: `2px solid ${active ? 'var(--accent)' : 'transparent'}` };
  const outerStyle = { ...baseStyle, ...(dragHandleProps?.style || {}) };
  // T235 health dot: colour = highest severity present. error = a reference to
  // a field we can name (same signal as the T179 header triangle); warn = the
  // dependency is broken but Baserow no longer knows the target's name (only
  // seen on count/rollup fields). Literal status colours, like the Backlog
  // status dot -- deliberately NOT the tenant accent (see Styl in INSTRUKCJA).
  const _errN  = issues?.error || 0;
  const _warnN = issues?.warn  || 0;
  const _dotColor = _errN > 0 ? sevColor('error') : _warnN > 0 ? sevColor('warn') : null;   // T1149: shared with the header triangle and the Topbar pill
  const _dotTitle = [
    _errN  ? `${_errN} broken field${_errN !== 1 ? 's' : ''}` : null,
    _warnN ? `${_warnN} unresolved reference${_warnN !== 1 ? 's' : ''}` : null,
  ].filter(Boolean).join(' · ');
  return (
    <div
      ref={dragHandleProps?.setNodeRef}
      style={outerStyle}
      className={`group flex items-center rounded-r-lg hover:bg-surface-2 ${dragHandleProps?.isDragging ? 'opacity-50' : ''}`}
      onContextMenu={showActions ? (e => { e.preventDefault(); onMenu(table, e.currentTarget); }) : undefined}
    >
      {dragHandleProps && (
        <button
          {...dragHandleProps.listeners}
          {...dragHandleProps.attributes}
          tabIndex={-1}
          className={`flex-shrink-0 pl-1 pr-0.5 py-1.5 cursor-grab active:cursor-grabbing transition-opacity ${active ? 'opacity-40 hover:opacity-70' : 'opacity-0 group-hover:opacity-40 hover:!opacity-70'}`}
          onClick={e => e.stopPropagation()}
        >
          <GripVertical size={14} />
        </button>
      )}
      <button
        onClick={onClick}
        data-table-id={table.id}
        className={`flex-1 min-w-0 text-left flex items-center gap-1.5 ${dragHandleProps ? 'pl-1 pr-2' : 'px-2'} py-1.5 text-xs transition-colors ${active ? 'font-semibold' : 'text-fg-2'}`}
        style={active ? { color: ACCENT } : undefined}
      >
        <Database size={14} className="flex-shrink-0" style={{ opacity: active ? 1 : 0.5 }} />
        {/* Native tooltip ONLY when the name is really clipped by `truncate` --
            measured on hover (scrollWidth > clientWidth), so names that fit stay
            tooltip-free. No state/ref needed: the check runs on the node itself. */}
        <span
          className="truncate flex-1"
          onMouseEnter={e => {
            const el = e.currentTarget;
            if (el.scrollWidth > el.clientWidth) el.title = table.name;
            else el.removeAttribute('title');
          }}
        >{table.name}</span>
        {/* T235: health dot -- a table carrying broken references is visible
            from the list, so finding one no longer means opening all 26. Dot
            (not a number) keeps a long list scannable; the counts live in the
            tooltip and the full detail in the table's Dependencies view. */}
        {/* T2139: the table is limited to some roles -- the lock says so in the
            list, the tooltip names them (the maintainer: see it without opening anything). */}
        {_access.length > 0 && (
          <span data-access-lock title={'Visible only to: ' + ['owner', ..._access.filter(r => r !== 'owner')].map(r => roleLabel(_acc, r)).join(', ')}
                className="flex-shrink-0 inline-flex" style={{ color: ACCENT, opacity: 0.8 }}>
            <Lock size={12} />
          </span>
        )}
        {_dotColor && (
          <span
            title={`${_dotTitle} — open this table's Dependencies for detail`}
            className="flex-shrink-0 w-1.5 h-1.5 rounded-full"
            style={{ background: _dotColor }}
          />
        )}
      </button>
      {showActions && (
        <button
          onClick={e => { e.stopPropagation(); onMenu(table, e.currentTarget); }}
          title="Table actions"
          className={`flex-shrink-0 p-1 mr-0.5 rounded-lg transition-opacity ${active ? 'opacity-60 hover:opacity-100' : 'text-fg-faint opacity-0 group-hover:opacity-100 [@media(hover:none)]:opacity-100'}`}
          style={active ? { color: ACCENT } : undefined}
        >
          <MoreVertical size={14} />
        </button>
      )}
    </div>
  );
}

function SortableTableListItem(props) {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({ id: props.table.id });
  const style = { transform: CSS.Transform.toString(transform), transition };
  return (
    <TableListItem
      {...props}
      dragHandleProps={{ listeners, attributes, setNodeRef, style, isDragging }}
    />
  );
}

// ── Type X-ray legend (Raw Data) ────────────────────────────────
// "Color all" at the top → all headers coloured by type.
// Click a type row → only that type coloured, rest neutral grey.
// ◀ [Crosshair] ▶  per row → scroll to prev/next column of that type.
// Active mode highlighted in orange. No scroll — grows top-to-bottom.
function TypeColorLegend({ buckets, mode, onSetMode, navIdx, onNavigate, onClose }) {
  useEscapeKey(onClose, true);
  const allOn = mode === 'all';
  return (
    <div data-dropdown-keep="true"
      style={{ background: 'var(--surface)', border: '1px solid var(--line)', borderRadius: 'calc(8px * var(--radius-factor, 1))',
               boxShadow: 'var(--shadow-menu)', padding: 4, minWidth: 230,
               maxHeight: 'calc(100vh - 160px)', overflowY: 'auto' }}>
      <div className="px-2 py-1 text-2xs font-semibold uppercase tracking-wide text-fg-faint select-none">
        Field type colours
      </div>
      {/* Color all / clear */}
      <button
        onClick={() => onSetMode(allOn ? null : 'all')}
        className={'w-full flex items-center gap-2 px-2 py-1 text-sm rounded-lg text-left hover:bg-surface-2 ' +
          (allOn ? 'text-accent font-medium' : 'text-fg-2')}>
        <span className="inline-flex items-center justify-center w-3.5 h-3.5 rounded-lg flex-shrink-0"
          style={{ background: 'linear-gradient(135deg,#6366f1 0%,#22c55e 50%,#f59e0b 100%)', border: '1px solid var(--line)' }} />
        <span className="flex-1">Colour all types</span>
        {allOn && <span className="text-2xs text-accent font-semibold flex-shrink-0">ON</span>}
      </button>
      <div className="my-1 border-t border-line" />
      {/* Per-type rows */}
      {buckets.map(b => {
        const on = mode === b.uidt;
        return (
          <div key={b.uidt}
            className="flex items-center gap-1.5 px-2 py-1 rounded-lg hover:bg-surface-2">
            <button
              onClick={() => onSetMode(on ? null : b.uidt)}
              className={'flex items-center gap-1.5 flex-1 min-w-0 text-left ' +
                (on ? 'text-accent font-medium' : 'text-fg-2 text-sm')}>
              <span className="inline-flex items-center justify-center w-3.5 h-3.5 rounded-lg flex-shrink-0"
                style={{ background: b.tint || 'var(--surface-2)', border: '1px solid var(--line)' }}>
                <FieldTypeIcon uidt={b.uidt} size={12} style={{ color: 'var(--fg-muted)' }} />
              </span>
              <span className="truncate text-sm">{b.label}</span>
              <span className="text-2xs text-fg-faint tabular-nums ml-1 flex-shrink-0">{b.count}</span>
            </button>
            <div className="flex items-center gap-0.5 flex-shrink-0">
              <button onClick={(e) => { e.stopPropagation(); onNavigate(b.uidt, -1); }}
                title="Previous column of this type"
                className="p-0.5 rounded-lg hover:bg-surface-2 text-fg-faint hover:text-fg-2">
                <ChevronLeft size={12} />
              </button>
              <Crosshair size={12} className="text-fg-faint mx-0.5 flex-shrink-0" />
              <button onClick={(e) => { e.stopPropagation(); onNavigate(b.uidt, +1); }}
                title="Next column of this type"
                className="p-0.5 rounded-lg hover:bg-surface-2 text-fg-faint hover:text-fg-2">
                <ChevronRight size={12} />
              </button>
            </div>
          </div>
        );
      })}
    </div>
  );
}

// ── Header ID badge: copy a Baserow ID (database app or table) ──
// Both numbers are already in client state — dbInfo.id (from /api/raw/database,
// = core_application.id) and activeId (the selected table's Baserow id). Pure
// display, no backend. Click copies the RAW number (handy for SQL /
// database_table_{id} / field_XXXX lookups); a brief lucide Check confirms.
// Neutral mono grey, never the accent block (subtle-accent rule).
function CopyId({ label, value }) {
  const [copied, setCopied] = useState(false);
  if (value == null) return null;
  const onCopy = () => {
    try {
      navigator.clipboard?.writeText(String(value));
      setCopied(true);
      setTimeout(() => setCopied(false), 1200);
    } catch { /* clipboard unavailable — silent no-op */ }
  };
  return (
    <button
      onClick={onCopy}
      title={`Copy ${label} ID (${value}) to clipboard`}
      className="inline-flex items-center gap-1 font-mono text-2xs leading-none text-fg-faint hover:text-fg-2 transition-colors">
      <span>{label} {value}</span>
      {copied && <Check size={12} style={{ color: ACCENT }} />}
    </button>
  );
}

export { InlineNameInput, DbMenu, RawTableMenu, TableListItem, SortableTableListItem, TypeColorLegend, CopyId };
