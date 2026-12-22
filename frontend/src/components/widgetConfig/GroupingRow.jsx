// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/GroupingRow.jsx
// T1031 S15: the grouping row and the field picker, extracted from
// GroupSortTabs so the pivot's grouping tab is the SAME control, not a
// look-alike (the maintainer 2026-08-17: "w grupowaniu mamy już kontrolki — reuse
// it"). GroupRow is presentational: the dnd wrapper in GroupSortTabs owns
// the sortable ref/handle, the pivot renders it with a single level and no
// handle. Every affordance -- direction toggle, Expanded/Collapsed, the
// hover trash -- behaves identically in both panels because it IS the same
// markup.
import { GripVertical, Search, Trash2, X, EyeOff } from 'lucide-react';

// T1093 S2: groupDirLabel lived here and called itself "one vocabulary across
// every panel", but three panels kept drifted private copies of its type sets.
// The vocabulary now lives in utils/sortDirLabels (dirLabel) and every panel
// imports it -- including the two that never had labels at all. Callers that
// used groupDirLabel import dirLabel directly; no alias is kept, because two
// names for one rule is how the drift started.

export function GroupRow({
  innerRef = null, style = undefined, dragHandleProps = null,
  idx = 0, label, hidden = false,
  dirLabel, dirActive = false, onToggleDesc,
  collapsed = false, onToggleCollapsed,
  onRemove,
}) {
  return (
    <div ref={innerRef} style={style} className="flex items-center gap-2 px-2 py-1.5 rounded-lg border border-line bg-surface group">
      {dragHandleProps ? (
        <span {...dragHandleProps} className="cursor-grab text-fg-faint hover:text-fg-muted shrink-0" style={{ lineHeight: 0 }}>
          <GripVertical size={12} />
        </span>
      ) : (
        // Single-level grouping (pivot): nothing to reorder, but the row keeps
        // its geometry so the two panels line up pixel for pixel.
        <span className="shrink-0" style={{ width: 12 }} />
      )}
      <span className="text-xs text-fg-faint shrink-0 w-4 text-center font-mono">{idx + 1}</span>
      <span className="text-xs text-fg-2 font-medium flex-1 truncate">{label}</span>
      {/* T778: the field is grouped on but not shown as a column -- say so, or the
          designer reads the empty grid column as a broken grouping. */}
      {hidden && (
        <span title="Hidden column in this view — its value shows in the group header" className="text-fg-faint shrink-0" style={{ lineHeight: 0 }}>
          <EyeOff size={12} />
        </span>
      )}
      {onToggleDesc && (
        <button
          type="button"
          onClick={onToggleDesc}
          className={'text-xs px-1.5 py-0.5 rounded-lg border transition-colors ' + (dirActive ? 'border-accent/60 bg-accent-bg text-accent' : 'border-line text-fg-faint hover:border-line-2 hover:text-fg-muted')}>
          {dirLabel}
        </button>
      )}
      {onToggleCollapsed && (
        <button
          type="button"
          title={collapsed ? 'Default: collapsed — click to change' : 'Default: expanded — click to change'}
          onClick={onToggleCollapsed}
          className={'text-xs px-1.5 py-0.5 rounded-lg border transition-colors ' + (collapsed ? 'border-accent/60 bg-accent-bg text-accent' : 'border-line text-fg-faint hover:border-line-2 hover:text-fg-muted')}>
          {collapsed ? 'Collapsed' : 'Expanded'}
        </button>
      )}
      <button type="button" onClick={onRemove} className="text-fg-faint hover:text-red-400 shrink-0 opacity-0 group-hover:opacity-100 [@media(hover:none)]:opacity-100 transition-opacity" style={{ lineHeight: 0 }}>
        <Trash2 size={12} />
      </button>
    </div>
  );
}

// The "Add grouping field" dropdown: search box + list, with the hidden-column
// note the grouping tab already showed. `fields` is [{id, label, hidden}].
export function FieldPickerPanel({ fields, search, onSearch, onPick, onClose, placeholder = 'Search fields…', emptyText = 'No fields available' }) {
  return (
    <div className="border border-line rounded-lg overflow-hidden bg-surface shadow-sm">
      <div className="flex items-center gap-2 px-2 py-1.5 border-b border-line">
        <Search size={12} className="text-fg-faint shrink-0" />
        <input autoFocus value={search} onChange={e => onSearch(e.target.value)}
          placeholder={placeholder} className="flex-1 text-xs outline-none bg-transparent text-fg-2" />
        <button type="button" onClick={onClose} className="text-fg-faint hover:text-fg-2" style={{ lineHeight: 0 }}>
          <X size={12} />
        </button>
      </div>
      <div className="max-h-44 overflow-y-auto">
        {fields.map(f => (
          <button key={f.id} type="button"
            onClick={() => onPick(f)}
            className="w-full text-left px-3 py-1.5 text-xs hover:bg-accent-bg text-fg-2 transition-colors flex items-center gap-2">
            <span className="flex-1 truncate">{f.label}</span>
            {f.hidden && (
              <span title="Hidden column in this view — its value shows in the group header" className="flex items-center gap-1 text-fg-faint shrink-0">
                <EyeOff size={12} /> hidden
              </span>
            )}
          </button>
        ))}
        {fields.length === 0 && (
          <p className="px-3 py-2 text-xs text-fg-faint">{emptyText}</p>
        )}
      </div>
    </div>
  );
}
