# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/export_tree.py -- T2151 (audit S-28a): a table's parent/child hierarchy
# (T2085) in the export matrix, for the PDF, CSV and XLSX alike.
#
# WHY THE SERVER WALKS THE TREE, when the Tree widget's print (T1395) ships the
# client's walk. The grid holds a window of rows and an export covers ALL filtered
# rows, so a client-side depth map cannot place the rest. And a linked view in a
# collapsed record section has no client at all (pdf_record_synth), so the record
# host would print flat while the page host printed a tree. One walk here serves
# both. What only the client knows travels as `hierarchy.open`: the ids it has open.
#
# The rules are hooks/useTableHierarchy.js + widgets/Tree/treeModel.js, kept honest
# by a shared fixture (backend/scripts/table_tree_cases.json, read by
# backend/scripts/test_export_tree.py and frontend/scripts/test_table_hierarchy.cjs):
#   * one parent per row: the first one wins;
#   * siblings keep the order of `order`, which is already the table's sort;
#   * a row whose parent is filtered out is a root;
#   * a row caught in a cycle is reachable from no root and is appended as a root,
#     because nothing may vanish from a printout.


def parent_ids(value):
    """A link cell -> its row ids as strings (treeModel.parentIdsOf)."""
    if value is None or value == '':
        return []
    items = value if isinstance(value, list) else [value]
    out = []
    for x in items:
        x = x.get('id') if isinstance(x, dict) else x
        if x is not None:
            out.append(str(x))
    return out


def ancestor_closure(rows, parent_title, row_id, fetch, max_rounds=64):
    """T2274: the rows a viewer filter dropped but a kept row still hangs under.

    rows: the rows already present (the hits). parent_title: the self-link's key in
    a row. fetch(ids) -> rows for those ids, under the SAME base rules as the hits
    (developer filter, scope, role strip) but WITHOUT the viewer's layer -- so a
    developer filter still cuts the tree exactly as before. One fetch per tree
    level, at most `max_rounds` (a cycle cannot loop: an id is asked for once).
    -> the fetched ancestor rows, in no particular order (the caller sorts)."""
    have = {str(row_id(r)) for r in rows}
    asked = set(have)
    out = []
    frontier = rows
    for _ in range(max_rounds):
        want = []
        for r in frontier:
            ps = parent_ids(r.get(parent_title))
            p = ps[0] if ps else None      # one parent per row, the first wins (walk)
            if p is not None and p not in asked:
                asked.add(p)
                want.append(p)
        if not want:
            break
        frontier = [r for r in (fetch(want) or []) if str(row_id(r)) not in have]
        for r in frontier:
            have.add(str(row_id(r)))
        out.extend(frontier)
    return out


def family_extend(body, rows, fmap, fid_int, row_id, fetch_base):
    """T2274, the export's half: -> (rows + the ancestors the viewer layer dropped,
    parent title or None, indexes of those fetched rows). fetch_base(base, ids) reads
    rows under the BASE WHERE (developer filter + scope), the screen's rule."""
    title, base = family_config(body, fmap, fid_int)
    if title is None or not rows:
        return rows, title, set()
    extra = ancestor_closure(rows, title, row_id, lambda want: fetch_base(base, want))
    return rows + extra, title, set(range(len(rows), len(rows) + len(extra)))


def family_order(order, rows, parent_title, row_id, is_hit):
    """T2274: `order` (row indexes, table order) cut to the hits plus every ancestor
    of a hit -- upward only, like widgets/Tree/treeModel.matchingIds. -> (kept
    order, set of path row ids = kept rows that are not hits themselves)."""
    by_id = {str(row_id(rows[i])): i for i in order}
    kept, path = set(), set()
    for i in order:
        if not is_hit(i):
            continue
        rid = str(row_id(rows[i]))
        kept.add(rid)
        seen = {rid}
        ps = parent_ids(rows[i].get(parent_title))
        p = ps[0] if ps else None
        while p is not None and p in by_id and p not in seen:
            seen.add(p)
            if p in kept:
                break               # the rest of this chain is already in
            kept.add(p)
            j = by_id[p]
            if not is_hit(j):
                path.add(p)
            pp = parent_ids(rows[j].get(parent_title))
            p = pp[0] if pp else None
    # A row may have been added as a path row and later turn out to be a hit itself.
    path = {p for p in path if not is_hit(by_id[p])}
    return [i for i in order if str(row_id(rows[i])) in kept], path


def walk(ids, first_parent, open_ids=None):
    """-> [{'id', 'depth', 'hasKids', 'outline'}] in reading order.

    ids: the rows in table order. first_parent: {id: parent id or None}.
    open_ids: the ids whose children show, or None for everything open."""
    known = set(ids)
    kids, roots = {}, []
    for i in ids:
        p = first_parent.get(i)
        if p is None or p == i or p not in known:
            roots.append(i)
        else:
            kids.setdefault(p, []).append(i)

    seen = set()
    def reach(i):
        stack = [i]
        while stack:
            n = stack.pop()
            if n not in seen:
                seen.add(n)
                stack.extend(kids.get(n, []))
    for r in roots:
        reach(r)
    for i in ids:                 # a cycle: its first row in table order becomes a root
        if i not in seen:
            roots.append(i)
            reach(i)
    rank = {i: n for n, i in enumerate(ids)}
    roots.sort(key=rank.get)

    out, counters = [], []
    def descend(level, depth, path):
        for i in level:
            if i in path:
                continue
            del counters[depth + 1:]
            while len(counters) <= depth:
                counters.append(0)
            counters[depth] += 1
            has = bool(kids.get(i))
            out.append({'id': i, 'depth': depth, 'hasKids': has,
                        'outline': '.'.join(str(c) for c in counters)})
            if has and (open_ids is None or i in open_ids):
                descend(kids[i], depth + 1, path | {i})
    descend(roots, 0, frozenset())
    return out


def lead_label(node, mode):
    """What the lead column says about a row (useTableHierarchy.treeLeadLabel)."""
    if mode == 'outline':
        return node['outline']
    if mode == 'none':
        return ''
    level = node['depth']
    if mode == 'letter':
        return (chr(64 + level // 26) if level >= 26 else '') + chr(65 + level % 26)
    return str(level + 1)


def _config(body, fmap, fid_int):
    h = body.get('hierarchy')
    if not isinstance(h, dict):
        return None, None
    fid = fid_int(str(h.get('parentFieldId') or ''))
    return (h, fid) if (fid is not None and fid in fmap) else (None, None)


def tree_fetch_fids(body, fmap, fid_int):
    """The parent field may not be a printed column; it still has to be fetched."""
    _h, fid = _config(body, fmap, fid_int)
    return [fid] if fid is not None else []


def family_config(body, fmap, fid_int):
    """T2274: -> (parent field title, base filter string) when the screen keeps the
    family of every kept row, else (None, None). `family` travels only when a viewer
    layer (tab, dropdown, search) is active; `baseFilters` is the WHERE without it."""
    h, fid = _config(body, fmap, fid_int)
    if h is None or not h.get('family'):
        return None, None
    return fmap[fid][0], str(h.get('baseFilters') or '')


def tree_plan(body, rows, order, fmap, fid_int, row_id, path_ids=frozenset()):
    """-> (row indexes to print, {rowid: node}, lead mode or None).

    path_ids (T2274): rows printed only because a kept row hangs under them -- the
    screen draws them muted, so the node says `path` and a FILE marks the level
    column, the only place a CSV can say it.

    `None` for the lead mode = no hierarchy here, the caller's own mode stands.
    A file always gets the level column, whatever the screen's lead column says:
    a CSV has no indent, so without it the structure is gone. On paper the indent
    carries it, so the screen's choice stands."""
    h, fid = _config(body, fmap, fid_int)
    if h is None:
        return order, {}, None
    title = fmap[fid][0]
    by_id = {str(row_id(rows[i])): i for i in order}
    first_parent = {}
    for rid, i in by_id.items():
        ps = parent_ids(rows[i].get(title))
        first_parent[rid] = ps[0] if ps else None
    raw_open = h.get('open')
    open_ids = {str(x) for x in raw_open} if isinstance(raw_open, list) else None
    nodes = walk(list(by_id), first_parent, open_ids)

    mode = str(h.get('lead') or 'level')
    is_file = 'format' in body
    if is_file and mode == 'none':
        mode = 'level'
    meta = {}
    for n in nodes:
        lead = lead_label(n, mode)
        if n['id'] in path_ids:
            n = dict(n, path=True)
            if is_file:
                lead = (lead + ' (path)').strip()
        meta[n['id']] = dict(n, lead=lead)
    wants_lead = is_file or (mode != 'none' and str(body.get('rowNumbers') or 'none') != 'none')
    return [by_id[n['id']] for n in nodes], meta, ('tree' if wants_lead else 'none')


def apply_lead_column(headers, col_models, export_rows, lead_mode):
    """Prepend a lead column matching the grid's leadColMode: 'index' = sequential
    row number over data rows, 'id' = the Baserow row id, 'tree' = the hierarchy's
    lead label. No-op otherwise.
    Mutates export_rows in place; returns updated (headers, col_models)."""
    if lead_mode not in ("index", "id", "tree"):
        return headers, col_models
    idx = 0
    for er in export_rows:
        kind = er.get("kind")
        if kind == "group":
            # Group header is a full-width spanned label: its text lives in cells[0]
            # and both the XLSX merge and the PDF SPAN start at the FIRST column,
            # keeping ONLY that leading cell's value. Append a trailing blank here
            # (instead of prepending one) so the label stays in column 1 and the span
            # shows it. Prepending would push the label under the lead column, the span
            # would then swallow it, and the group row would render blank -- the bug
            # this fixes (group titles missing in XLSX/PDF/CSV when '#' lead is on).
            er["cells"] = list(er["cells"]) + [""]
        else:
            if kind == "data":
                idx += 1
                if lead_mode == "tree":
                    lead = (er.get("tree") or {}).get("lead", "")
                else:
                    lead = (er.get("rowid") or "") if lead_mode == "id" else idx
            else:
                lead = ""
            er["cells"] = [lead] + list(er["cells"])
        if "chips" in er:
            er["chips"] = [None] + list(er["chips"] or [])
    hdr = {"id": "ID", "tree": "Level"}.get(lead_mode, "#")
    return [hdr] + headers, ["__rownum__"] + col_models
