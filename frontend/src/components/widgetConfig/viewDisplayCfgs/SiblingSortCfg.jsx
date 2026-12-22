// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/viewDisplayCfgs/SiblingSortCfg.jsx
// T1392: the Sort chapter for a widget that orders SIBLINGS inside a container
// rather than records in a list -- the tree (children under a parent) and, since
// T1463, the matrix (cards inside a cell). Deliberately NOT the generic SortTab -- that
// one edits an ARRAY of record sorts over a flat list, and a flat sort of a
// tree would tear parents from their children. In a tree, "sort" can only mean
// the order of SIBLINGS under each parent; the hierarchy itself is not a
// sortable thing. One field, one direction. Same split the chart makes with
// ChartSortCfg (categories, not records) and the pivot with PivotGroupingCfg.
//
// treeModel.flatten has taken a sortKey + comparator since T1308; the widget
// was simply handing it the label. This chapter hands it a field instead.
import { useEffect, useState } from "react";
import { F, Seg } from "../PanelPrimitives";
import SearchableSelect from "../../SearchableSelect";
import { getBrFields } from "../../../api/baserow";
import { dirLabels } from "../../../utils/sortDirLabels";   // T1093: direction labels come from ONE place

// T1463: it was called TreeSortCfg and the matrix fell through to the generic SortTab
// instead, which writes an ARRAY `setupSort` while Matrix/index.jsx reads sortFieldId /
// sortDir -- so the chapter existed, saved something, and changed nothing on screen.
// Same mechanism for both, only the words differ, and the words are the whole reason
// the tree needed its own chapter in the first place: they say what "sort" can mean here.
const COPY = {
  tree: {
    label: 'Siblings ordered by',
    note: 'Orders the rows under each parent. The hierarchy itself never moves -- a child stays under its parent whatever the order.',
  },
  matrix: {
    label: 'Cards inside a cell ordered by',
    note: 'Orders the cards within each cell. The axes never move -- a card stays in its row and column whatever the order.',
  },
};

function SiblingSortCfg({ c, ch, variant = 'tree' }) {
  const copy = COPY[variant] ?? COPY.tree;
  const [fields, setFields] = useState([]);
  useEffect(() => {
    let alive = true;
    if (!c.tableId) { setFields([]); return () => { alive = false; }; }
    getBrFields(c.tableId)
      .then((r) => { if (alive) setFields(r?.fields ?? []); })
      .catch(() => { if (alive) setFields([]); });
    return () => { alive = false; };
  }, [c.tableId]);

  if (!c.tableId) {
    return <div className="flex items-center justify-center h-20 text-xs text-fg-faint">Select a data source in the Data tab first</div>;
  }
  const sortField = fields.find((f) => String(f.id) === String(c.sortFieldId));
  const ord = dirLabels(sortField?.uidt || '');
  return (
    <div className="space-y-3">
      <F label={copy.label}>
        <SearchableSelect value={String(c.sortFieldId ?? '')} onChange={(v) => ch({ sortFieldId: v })}
          options={[{ value: '', label: 'Row label (default)' }, ...fields.map((f) => ({ value: f.id, label: f.title }))]}
          placeholder="Row label (default)" />
      </F>
      <F label="Order">
        <Seg value={c.sortDir || 'asc'} onChange={(v) => ch({ sortDir: v })}
          options={[{ value: 'asc', label: ord.asc }, { value: 'desc', label: ord.desc }]} />
      </F>
      <p className="text-xs text-fg-faint px-0.5 pt-1">{copy.note}</p>
    </div>
  );
}

export default SiblingSortCfg;
