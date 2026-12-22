// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/ProdTree/prodTreeHooks.js -- T2243 round 7: the parts of the Production tree
// widget that are whole on their own, lifted out of the component so it stays readable.
// Each takes what it reads as arguments and hands back only what the render needs:
//   useProdTreeWords  -- "waits for: ..." / "can start" / the chip tooltip, in words (T2323: i18n,
//                        common prodTree.*; logic on codes, text only on the way out);
//   useProdTreePrint  -- what goes to paper (the outline of what is on screen);
//   useTreeViewport   -- the opened branch scrolled into view, and "Fit to width".
import { useCallback, useEffect, useMemo, useState } from 'react';
import { readJSON, writeJSON } from '../../utils/storage';
import useWidgetUserFilters from '../../hooks/useWidgetUserFilters';
import { evalNode } from '../../utils/conditionEval';
import { fieldOptionsMap } from '../../utils/fieldOptionsMap';
import { EMPTY_LIST } from '../../utils/stableEmpty';
import usePrintState from '../../hooks/usePrintState';
import { cellText } from '../../utils/cellText';
import { iconNodeOf } from '../../components/IconPicker/iconNode';
import { nodeBlockers, orderWords, workList, counterList, operationCounts, groupsWithOp, groupRowText, rowBlockers, simpleRowsOf, statusTabOf, nodePasses, itemState, statusMatches, statusCounts, linkIds, personMatches, groupsWhere } from './prodTreeModel';
import { useAuth } from '../../context/AuthContext';
import { getBrLinkOptionIndex } from '../../api/baserow';
import { collatorCompare } from '../../utils/sortingFns';
import { badgeWord, orderSay } from './prodTreeParts';
import { useTranslation } from 'react-i18next';

const WAITS_SHOWN = 3;      // how many reasons one "waits for:" names before "+N"
const FIT_MIN_ZOOM = 0.25;  // "Fit to width" never shrinks the tree past a quarter

export function useProdTreeWords({ tree, rowsById, labelF, rowLabel, opByKey }) {
    const { t } = useTranslation('common');
    // Round 6: "waits for: <operation>" in words. An operation of the element itself is
    // named bare; a blocker that sits in another row says whose it is, by the SHORT name
    // (the first name field -- "1.2.1", not the whole title): "Spawanie (1.2.1)".
    const shortOf = useCallback((id) => {
      const r = rowsById.get(String(id));
      return r ? ((labelF ? cellText(r[labelF.title]) : '').trim() || rowLabel(r)) : '';
    }, [rowsById, labelF, rowLabel]);
    // T2323: the blockers WITHOUT the "waits for:" words ("Spawanie (1.2.1), Frezowanie"), so a
    // caller that chains two of them never has to cut a translated prefix off a string.
    const waitsBare = useCallback((list) => {
      const seen = new Set(); const w = [];
      for (const b of list) {
        const whose = b.own ? '' : (b.rows && b.rows.length > 1 ? t('prodTree.parts', { count: b.rows.length }) : shortOf(b.rows && b.rows.length ? b.rows[0] : (b.row ?? b.group)));
        const s = (opByKey.get(b.op)?.label || b.op) + (whose ? ' (' + whose + ')' : '');
        if (!seen.has(s)) { seen.add(s); w.push(s); }
      }
      return w.length ? w.slice(0, WAITS_SHOWN).join(', ') + (w.length > WAITS_SHOWN ? ' +' + (w.length - WAITS_SHOWN) : '') : '';
    }, [opByKey, shortOf, t]);
    const waitsText = useCallback((list) => { const s = waitsBare(list); return s ? t('prodTree.waitsFor', { what: s }) : ''; }, [waitsBare, t]);
    // One line for a node: "2 can start · waits for: Frezowanie, Wiercenie i gwintowanie" -- '' when
    // every open element can start (T2323: decided on the blockers, never by comparing words).
    const waitReasonOf = useCallback((n) => {
      if (!tree || n.status === 'done') return '';
      if (n.order) {   // an order says where it stands, never "can start" and never a reason
        return [...orderWords(n, true, orderSay(t)), n.unmapped && n.unmapped.length ? t('prodTree.order.unmapped', { values: n.unmapped.join(', ') }) : ''].filter(Boolean).join(' · ');
      }
      const b = nodeBlockers(tree, n.id);
      const waits = waitsText(b.waits);
      if (!waits) return '';
      return (b.canStart > 0 ? t('prodTree.nCanStart', { count: b.canStart }) + ' · ' : '') + waits;
    }, [tree, waitsText, t]);
    const reasonOf = useCallback((n) => {
      if (!tree || n.status === 'done') return '';
      return waitReasonOf(n) || (n.order ? '' : t('prodTree.canStart'));
    }, [tree, waitReasonOf, t]);
    const tipOf = useCallback((n) => {
      const who = n.group ? shortOf(n.group) : '';
      const why = reasonOf(n);
      const name = (opByKey.get(n.op)?.label || n.op) + (who ? ' ' + who : '');
      return t(n.order ? 'prodTree.tipDelivered' : 'prodTree.tipDone', { name, done: n.done, total: n.total }) + (why ? ' · ' + why : '');
    }, [opByKey, shortOf, reasonOf, t]);
  return { waitsText, waitsBare, reasonOf, waitReasonOf, tipOf };
}

// T2250 round 4: paper marks an operation the way the screen does -- the colour stripe, or
// the icon (its drawing as data, iconNodeOf) in grey or in the operation's colour.
function markOf(o) {
  return { color: o.color, marker: o.marker || 'icon', ...(o.marker === 'color' ? {} : { icon: iconNodeOf(o.icon) }) };
}

// Round 6: an element on paper -- its name and its state in the screen's words.
const elementLine = (it, depth, t) => ({ depth, label: it.label + ' — ' + (it.text || badgeWord(t, it.status)), more: 0, chips: [] });

export function useProdTreePrint({ wid, tableId, tree, view, opRows, opByKey, openOps, openSet, kidsOf, roots, title, titleMode, workPrint = null, pick = '', rs = null, pass = null }) {
    const { t } = useTranslation('common');
    // Paper gets the OUTLINE of what is on screen (open branches only), already
    // counted: the painter draws it without a second query (pdf_prodtree.py).
    usePrintState(wid, () => {
      if (!tableId || !tree) return null;
      const out = [];
      if (view === 'work' && workPrint) {   // T2250: the work list, already in lines (index.jsx builds it from what is on screen)
        return { kind: 'view', viewType: 'prodtree', tableId, prodtree: { groups: workPrint, summary: tree.summary }, title: titleMode !== 'off' ? (title || '') : '' };
      }
      if (view === 'simple') {   // paper follows the screen: one line per operation, opened ones with their assemblies
        for (const r of opRows) {
          const o = opByKey.get(r.op);
          out.push({ depth: 0, label: o.label, more: 0, chips: [{ label: '', ...markOf(o), done: r.done, total: r.total, status: r.status }] });
          if (!openOps.has(r.op)) continue;
          const keep = it => !pass || pass(it.id, r.op);   // T2271: the status tab + person, as on screen
          if (rs && rs.mode === 'elements') {   // R6.1: the elements themselves, as on screen
            for (const nid of r.nodes) for (const it of rs.itemsOf(tree.nodes.get(nid)).filter(keep)) out.push(elementLine(it, 1, t));
            continue;
          }
          for (const nid of r.nodes) {
            const n = tree.nodes.get(nid);
            if (pass && !n.rowIds.some(id => pass(id, n.op))) continue;
            const name = n.group ? tree.groups.get(n.group).label : t('prodTree.loose');
            const w = rs ? rs.words(n.total) : { before: '', after: '' };   // R6.1: the group line in the screen's words
            out.push({ depth: 1, label: [w.before, name, w.after].filter(Boolean).join(' '), more: 0, chips: [{ label: '', ...markOf(o), done: n.done, total: n.total, status: n.status }] });
            if (rs && rs.openNodes.has(nid)) for (const it of rs.itemsOf(n).filter(keep)) out.push(elementLine(it, 2, t));
          }
        }
        return { kind: 'view', viewType: 'prodtree', tableId, prodtree: { groups: out, summary: tree.summary }, title: titleMode !== 'off' ? (title || '') : '' };
      }
      const walk = id => {
        const g = tree.groups.get(id);
        out.push({ depth: g.depth, label: g.id ? g.label : t('prodTree.loose'),
          more: (g.children.length && !openSet.has(id)) ? g.roll.groups : 0,
          chips: g.nodes.filter(nid => (!pick || tree.nodes.get(nid).op === pick) && nodePasses(tree.nodes.get(nid), pass)).map(nid => { const n = tree.nodes.get(nid); const o = opByKey.get(n.op); const w = n.order && n.status !== 'done' ? orderWords(n, false, orderSay(t)) : [];
            return { label: o.label + (w.length ? ' (' + w.join(', ') + ')' : ''), ...markOf(o), done: n.done, total: n.total, status: n.status }; }) });
        if (openSet.has(id)) kidsOf(g).forEach(walk);
      };
      roots.forEach(walk);
      return { kind: 'view', viewType: 'prodtree', tableId, prodtree: { groups: out, summary: tree.summary }, title: titleMode !== 'off' ? (title || '') : '' };
    });
}

// `justOpened` is a ref the toggle writes the id of a branch it has just opened into.
export function useTreeViewport({ canvasRef, justOpened, expanded, isSimple, isOutline, visibleCount, full, tree }) {
  const [fit, setFit] = useState(false);
  const [zoom, setZoom] = useState(1);
    // Round 7: a branch that has just been opened is scrolled into view -- first the whole
    // branch (so its new children show), then its own card (so the thing clicked stays).
    useEffect(() => {
      const id = justOpened.current; justOpened.current = null;
      const host = canvasRef.current;
      if (!id || !host) return;
      const q = attr => [...host.querySelectorAll('[' + attr + ']')].find(el => el.getAttribute(attr) === String(id));
      const branch = q('data-pt-branch'); const cardEl = q('data-pt-group');
      if (branch) branch.scrollIntoView({ block: 'nearest', inline: 'nearest' });
      if (cardEl) cardEl.scrollIntoView({ block: 'nearest', inline: 'nearest' });
    }, [expanded, canvasRef, justOpened]);
    // Fit to width: natural width = drawn width / current zoom, so the measure does not
    // depend on the zoom it sets and settles in one step; re-measured when the box or the
    // tree changes.
    useEffect(() => {
      const el = canvasRef.current;
      if (!fit || isSimple || !el || !el.parentElement) { setZoom(1); return undefined; }
      const measure = () => {
        const z0 = Number(el.style.zoom) || 1;
        const natural = el.getBoundingClientRect().width / z0;
        const avail = el.parentElement.clientWidth;
        if (!natural || !avail) return;
        const z = Math.max(FIT_MIN_ZOOM, Math.min(1, Math.floor((avail / natural) * 100) / 100));
        setZoom(prev => (Math.abs(prev - z) > 0.005 ? z : prev));
      };
      measure();
      const ro = new ResizeObserver(measure);
      ro.observe(el.parentElement);
      return () => ro.disconnect();
    }, [fit, isSimple, isOutline, visibleCount, full, tree, canvasRef]);
  return { fit, setFit, zoom };
}

// T2271 round 2: what the viewer last picked (status tab, person, operation tab, view) is kept
// PER USER and per widget in this browser -- two people sharing a workshop PC each get their
// own. The key carries the account id; a value saved before round 2 under the bare per-widget
// key is still read once (then the next pick writes the per-user key).
export function ptUserKey(prefix, wid, user) {
  if (!wid) return null;
  const uid = user && (user.id ?? user.email);
  return prefix + wid + (uid != null && uid !== '' ? '_u' + uid : '');
}
export function ptRead(key, prefix, wid) {
  if (!key) return null;
  const v = readJSON(key);
  return v != null ? v : (wid ? readJSON(prefix + wid) : null);
}

// T2250: the By-operation work list -- which operation the viewer does today (their own
// pick held while the designer's default it was made against stands, the {v, base} rule),
// which projects are folded, the list itself (prodTreeModel.workList over the SAME tree),
// what a line says beside the element, and what goes to paper.
// T2250: the operation picked on the bar ('' = everything). Same {v, base} rule as the view:
// the viewer's pick holds while the designer's default it was made against stands. Round 5:
// ONE pick for every view (the bar is the same everywhere); the storage key stays the one
// round 3 used, so a pick made in By operation survives the upgrade.
// `setOpenOps`: the Simple view opens the picked operation's line; `reach`: the groups the
// Advanced view keeps for it (groupsWithOp -- the branches that lead to it), null = all.
export function usePickedOperation({ wid, workOperation, opByKey, tree, setOpenOps }) {
  const { user } = useAuth() || {};
  const OP_KEY = ptUserKey('edablo_pt_workop_', wid, user);   // round 2: per user
  const [userOp, setUserOp] = useState(null);
  useEffect(() => {
    const st = ptRead(OP_KEY, 'edablo_pt_workop_', wid);
    setUserOp(st && typeof st === 'object' && st.base === workOperation && typeof st.v === 'string' ? st.v : null);
  }, [OP_KEY, wid, workOperation]);
  const want = userOp ?? workOperation;
  const pick = want && opByKey.has(want) ? want : '';
  const setPick = (v) => { setUserOp(v); if (OP_KEY) writeJSON(OP_KEY, { v, base: workOperation }); };
  useEffect(() => { if (pick) setOpenOps(prev => (prev.has(pick) ? prev : new Set(prev).add(pick))); }, [pick, setOpenOps]);
  const reach = useMemo(() => groupsWithOp(tree, pick), [tree, pick]);
  return { pick, setPick, reach };
}

// T2271: the STATUS TAB (All / can start / waiting / ordered / to check / problem / done) --
// it replaced "Only what can start" (round 7), one tab for every view, remembered per widget
// with the {v, base} rule: the viewer's choice holds while the designer's default it was made
// against stands. Default = can start (typeConfig.defaultStatus).
export function useStatusTab(wid, defaultStatus) {
  const base = statusTabOf(defaultStatus);
  const { user: me } = useAuth() || {};
  const KEY = ptUserKey('edablo_pt_status_', wid, me);   // round 2: per user
  const [user, setUser] = useState(null);
  useEffect(() => { const st = ptRead(KEY, 'edablo_pt_status_', wid); setUser(st && typeof st === 'object' && st.base === base ? statusTabOf(st.v, base) : null); }, [KEY, wid, base]);
  const status = user ?? base;
  const setStatus = useCallback((v) => { const nv = statusTabOf(v, base); setUser(nv); if (KEY) writeJSON(KEY, { v: nv, base }); }, [KEY, base]);
  return [status, setStatus];
}

// T2271: the PERSON filter. who = 'all' | 'me' | 'none' | a people-table row id. 'me' is the
// viewer's own row in the tenant's declared people table (/api/auth/me `person`, matched on the
// login e-mail by the server) -- unknown = matches nothing, and the chip says why, rather than
// quietly showing everyone. Round 2: the people on offer are EVERY candidate of the operations'
// person field (the link-options endpoint, so the field's picker filter -- e.g. "Czy pracuje" --
// decides who is listed, T2059), A-Z; nobody needs to be assigned yet for the list to fill.
export const PT_WHO_ALL = 'all';
export function usePersonFilter({ wid, ops, rowsById, tableId }) {
  const { user } = useAuth() || {};
  const meId = user && user.person && user.person.rowId != null ? String(user.person.rowId) : null;
  const KEY = ptUserKey('edablo_pt_who_', wid, user);
  const [who, setWhoState] = useState(PT_WHO_ALL);
  useEffect(() => { const st = ptRead(KEY, 'edablo_pt_who_', wid); setWhoState(typeof st === 'string' && st ? st : PT_WHO_ALL); }, [KEY, wid]);
  const setWho = useCallback((v) => { const nv = v || PT_WHO_ALL; setWhoState(nv); if (KEY) writeJSON(KEY, nv); }, [KEY]);
  const personOps = useMemo(() => ops.filter(o => o.personTitle), [ops]);
  const candField = personOps.length ? personOps[0].personId : null;
  const [cands, setCands] = useState(null);
  useEffect(() => {
    if (!tableId || !candField) { setCands(null); return undefined; }
    let live = true;
    getBrLinkOptionIndex(tableId, candField)
      .then(list => { if (live) setCands((Array.isArray(list) ? list : []).map(r => ({ id: String(r.id), name: String(r.label || ('#' + r.id)) }))); })
      .catch(() => { if (live) setCands([]); });
    return () => { live = false; };
  }, [tableId, candField]);
  // A person already picked but no longer a candidate (left the company, filter changed) keeps
  // their name on the chip, from the rows, so the filter never reads as a bare id.
  const assigned = useMemo(() => {
    const by = new Map();
    for (const r of rowsById.values()) for (const o of personOps) {
      const v = r[o.personTitle];
      for (const x of Array.isArray(v) ? v : []) if (x && x.id != null && !by.has(String(x.id))) by.set(String(x.id), String(x.value ?? x.name ?? ('#' + x.id)));
    }
    return by;
  }, [rowsById, personOps]);
  const people = useMemo(() => {
    const list = cands ?? [...assigned].map(([id, name]) => ({ id, name }));
    return [...list].sort((a, b) => collatorCompare(a.name, b.name));
  }, [cands, assigned]);
  const nameOf = useCallback(id => (people.find(p => p.id === String(id)) || {}).name || assigned.get(String(id)) || ('#' + id), [people, assigned]);
  const resolved = who === PT_WHO_ALL ? '' : who === 'me' ? (meId || '\u0000nobody') : who;
  const opBy = useMemo(() => new Map(ops.map(o => [o.key, o])), [ops]);
  const keep = useMemo(() => !resolved ? null : (id, opKey) => {
    const o = opBy.get(opKey); const r = rowsById.get(String(id));
    return personMatches(resolved, o && o.personTitle && r ? linkIds(r[o.personTitle]) : [], !!(o && o.personTitle));
  }, [resolved, opBy, rowsById]);
  // Names on a row: the person(s) of one element x operation, for the chip next to the contractor.
  const namesOf = useCallback((id, opKey) => {
    const o = opBy.get(opKey); const r = rowsById.get(String(id));
    if (!o || !o.personTitle || !r) return '';
    const v = r[o.personTitle];
    return (Array.isArray(v) ? v : []).map(x => String(x?.value ?? x?.name ?? '')).filter(Boolean).join(', ');
  }, [opBy, rowsById]);
  return { who, setWho, keep, people, nameOf, meKnown: !!meId, hasPersonOps: personOps.length > 0, namesOf };
}

// T2271: what the status tab + the operation tab + the person filter let through, as ONE
// predicate over element x operation (null = everything), the counts per status tab (for the
// chosen operation and person), and the groups that keep their place in the tree.
export function useTreeFilter({ tree, status, pick, keep }) {
  const cache = useMemo(() => (tree ? new Map() : null), [tree]);   // itemState is asked many times per render; a new tree = a new cache
  const stateOf = useCallback((id, op) => {
    const k = id + '|' + op;
    if (!cache.has(k)) cache.set(k, itemState(tree, id, op));
    return cache.get(k);
  }, [tree, cache]);
  const pass = useMemo(() => {
    if (!tree || (status === 'all' && !pick && !keep)) return null;
    return (id, op) => (!pick || op === pick) && (!keep || keep(id, op)) && statusMatches(stateOf(id, op), status);
  }, [tree, status, pick, keep, stateOf]);
  const statusCount = useMemo(() => (tree ? statusCounts(tree, (id, op) => (!pick || op === pick) && (!keep || keep(id, op))) : null), [tree, pick, keep]);
  const passGroups = useMemo(() => groupsWhere(tree, pass), [tree, pass]);
  return { pass, statusCount, passGroups };
}

export function useWorkList({ status = 'all', keep = null, workOp, tree, isWork, projectF, rowsById, labelF, ops, opByKey, rowLabel, waitsText }) {
  const { t } = useTranslation('common');
  const [closedProjects, setClosedProjects] = useState(() => new Set());
  const toggleProject = useCallback((p) => setClosedProjects(prev => { const b = new Set(prev); if (b.has(p)) b.delete(p); else b.add(p); return b; }), []);
  // T2250: the work list -- every project in scope, one operation (or what can start now).
  const work = useMemo(() => {
    if (!tree || !isWork) return null;
    // T2271: the list = every element x operation the status tab (and the person) admits.
    return workList(tree, {
      op: workOp, status, keep,
      projectOf: id => (projectF ? cellText(rowsById.get(String(id))?.[projectF.title]) : ''),
      sortOf: id => { const r = rowsById.get(String(id)); return r && labelF ? cellText(r[labelF.title]) : String(id); },
    });
  }, [status, keep, tree, isWork, workOp, projectF, rowsById, labelF]);
  const workExtra = useCallback((r, op) => {
    if (!r || !op) return { who: '', order: '' };
    const who = cellText(r[op.fieldTitle]);
    const no = op.lineNoTitle ? cellText(r[op.lineNoTitle]).replace(/[.\s]+$/, '') : '';
    const st = op.lineStatusTitle ? cellText(r[op.lineStatusTitle]) : '';
    return { who, order: [no, st].filter(Boolean).join(' · ') };
  }, []);
  // T2250: what the work list puts on paper -- one line per project with its counts, the
  // open projects' elements below it, each with its operation and what it says on screen.
  const workPrint = useMemo(() => {
    if (!work) return null;
    const out = [];
    for (const g of work.projects) {
      out.push({ depth: 0, label: (g.project || t('prodTree.noProject')) + ' — ' + [g.start ? t('prodTree.nCanStart', { count: g.start }) : '', g.waiting ? t('prodTree.nWaiting', { count: g.waiting }) : ''].filter(Boolean).join(', '), more: 0, chips: [] });
      if (closedProjects.has(g.project)) continue;
      for (const it of g.items) {
        const o = opByKey.get(it.op); const r = rowsById.get(String(it.rowId));
        const why = it.state === 'start' ? t('prodTree.canStart') : it.state === 'order' ? t('prodTree.order.word') : it.state === 'done' ? badgeWord(t, 'done') : waitsText(it.blockers);
        out.push({ depth: 1, label: (r ? rowLabel(r) : '#' + it.rowId) + ' — ' + why, more: 0, chips: o ? [{ label: o.label, ...markOf(o), done: 0, total: 1, status: it.state === 'start' ? 'ready' : 'waiting' }] : [] });
      }
    }
    return out;
  }, [work, closedProjects, opByKey, rowsById, rowLabel, waitsText, t]);
  return { closedProjects, setClosedProjects, toggleProject, work, workExtra, workPrint };
}

// T2250: the curated user filters (tabs + dropdowns -- the "Status projektu" dropdown of the
// BOM page), through the shared hook every view uses. Applied CLIENT-side like the tree and
// the matrix (T1393 / T1404): the production tree is folded from the rows the viewer sees, so
// paper and screen close over the same set. A condition on a field missing from THIS viewer's
// schema is dropped (T1081 guard), never read as "false". Returns the field ids the fetch must
// carry, the rows to fold, and the props of WidgetUserFilterBar.
export function useProdTreeUserFilters({ config, widgetId, actionWidgetId, pageId, tableId, onTypeConfigChange, rows, schema, schemaMap }) {
  const wid = actionWidgetId || widgetId;   // T1435: viewer state is filed under the action widget's id, as in every caller
  const {
    userTabs = EMPTY_LIST, userDropdowns = EMPTY_LIST, allTab = null, defaultTabId = null, filterPersistence = 'remember',
    userTabsEnabled = true, allowSavedFilters = false, userDropdownsEnabled = true,
  } = config;
  const {
    visibleUserTabs, visibleUserDropdowns, activeTabId, setActiveTabId,
    dropdownValues, setDropdownValues, defaultDropValues, onReorderTabs,
    onReorderDropdowns, userFilterTree, userFilterFieldIds, saved,
  } = useWidgetUserFilters({
    userTabs, userDropdowns, userTabsEnabled, userDropdownsEnabled,
    widgetKey: wid, defaultTabId, filterPersistence, onTypeConfigChange, allowSavedFilters,
  });
  const fieldOptions = useMemo(() => fieldOptionsMap(schema), [schema]);
  const leafOverride = useCallback((c) => (c?.field && !schemaMap[c.field]) ? null : undefined, [schemaMap]);
  const visibleRows = useMemo(() => {
    if (!rows || !userFilterTree) return rows;
    return rows.filter(r => evalNode(userFilterTree, r, schemaMap, { leafOverride }) !== false);
  }, [rows, userFilterTree, schemaMap, leafOverride]);
  const filterBarProps = {
    visibleUserTabs, visibleUserDropdowns, userTabsEnabled, userDropdownsEnabled, allTab, onReorderTabs, onReorderDropdowns,
    activeTabId, setActiveTabId, dropdownValues, setDropdownValues, defaultDropValues, fieldOptions, tableId, pageId, wid, saved,
  };
  return { userFilterFieldIds, visibleRows, filterBarProps };
}

// T2250 round 2 (R2.1): the counters per operation, counted in elements -- one setting for
// the page and the record card (typeConfig.counters; round 5: they drive the operation bar,
// countersPlace / tilesSort are no longer read -- the tiles are gone). Shop work is "in order" when the row carries the operation's order
// number or order status (the "Numer / Status zamowienia <op>" fields found by name).
export function useProdTreeCounters({ tree, opByKey, rowsById, countersCfg, keep = null }) {
  const counts = useMemo(() => (tree ? operationCounts(tree, {
    inOrder: (id, k) => {
      const o = opByKey.get(k); const r = rowsById.get(String(id)); if (!o || !r) return false;
      return !!((o.lineNoTitle && cellText(r[o.lineNoTitle]).trim()) || (o.lineStatusTitle && cellText(r[o.lineStatusTitle]).trim()));
    },
    keep,   // T2271: the tab counters recount for the chosen person
  }) : null), [tree, opByKey, rowsById, keep]);
  const { t } = useTranslation('common');
  // T2323: a label the designer wrote stays as written; a default one is translated.
  const shownCounters = useMemo(() => counterList(countersCfg).filter(c => c.on).map(c => (c.custom ? c : { ...c, label: t('prodTree.counter.' + c.key) })), [countersCfg, t]);
  return { counts, shownCounters };
}

// T2250 round 2: the Simple view's assemblies of one operation -- the same status order as
// operationRows, and inside one status by name with numeric collation, so with the project
// code in front of the name (labelLeadFieldId) the projects do not interleave.
const PT_NODE_RANK = { ready: 0, progress: 1, waiting: 2, done: 3 };
export function sortOpRowNodes(tree, rows, labelOf) {
  const cmp = new Intl.Collator(undefined, { numeric: true, sensitivity: 'base' });
  const key = nid => labelOf(tree.nodes.get(nid).group);
  const rank = nid => PT_NODE_RANK[tree.nodes.get(nid).status];
  return rows.map(r => ({ ...r, nodes: [...r.nodes].sort((a, b) => (rank(a) - rank(b)) || cmp.compare(key(a), key(b))) }));
}

// What needs a hand first in a list of elements: can start / a problem, a delivery to check, a
// row to tick; then what is not ordered, then what is on its way.
export const ITEM_RANK = { ready: 0, problem: 0, check: 1, completed: 2, notordered: 3, waiting: 3, ordered: 4, done: 9, delivered: 9 };

export function useElementItems({ rowsById, opByKey, rowLabel, thumbOf, tree, waitsText, doneValue }) {
  const { t } = useTranslation('common');
  // Round 6: the elements behind a node, each answering for itself -- the list a chip opens,
  // and (Simple view) what an opened group line or the "list elements" mode shows inline.
  return useCallback((n) => {
    const byId = rowsById;
    const done = new Set(n.doneIds);
    const op = opByKey.get(n.op);
    // Round 6: each row answers for ITSELF -- it can start when nothing of its own (or,
    // for the assembly's own row, nothing below it) is unfinished; otherwise the badge
    // names what it waits for.
    // What the outgoing order says about itself, for the row's tooltip (optional fields).
    const orderTip = (id) => {
      const r = byId.get(id); if (!r || !op) return '';
      const no = op.orderNoTitle ? cellText(r[op.orderNoTitle]) : ''; const st = op.orderStatusTitle ? cellText(r[op.orderStatusTitle]) : '';
      const hint = n.rowState[id] === 'completed' ? t('prodTree.order.completedHint', { done: doneValue || t('prodTree.order.doneWord') }) : '';
      return [no ? t('prodTree.order.number', { no }) : '', st, hint].filter(Boolean).join(' · ');
    };
    const ORDER_KIND = { problem: 'problem', check: 'check', completed: 'completed', ordered: 'ordered', none: 'notordered' };
    const state = (id) => {
      if (n.order) return { status: done.has(id) ? 'delivered' : (ORDER_KIND[n.rowState[id]] || 'notordered'), text: '', tip: orderTip(id) };
      if (done.has(id)) return { status: 'done', text: '' };
      const why = waitsText(rowBlockers(tree, id, n.op));
      return why ? { status: 'waiting', text: why } : { status: 'ready', text: '' };
    };
    return n.rowIds.map(id => ({ id, label: byId.has(id) ? rowLabel(byId.get(id)) : '#' + id, done: done.has(id), ...state(id), file: thumbOf ? thumbOf(id) : null }))
      .sort((a, b) => (ITEM_RANK[a.status] - ITEM_RANK[b.status]) || collatorCompare(a.label, b.label));
  }, [rowsById, opByKey, rowLabel, thumbOf, tree, waitsText, doneValue, t]);
}

// T2250 round 6 (R6.1): how the Simple view's opened operation reads -- `group` (default): one
// line per assembly, marked as a group in the setup's words, opening in place onto its
// elements; `elements`: the elements themselves. Which groups are open lives here.
const PT_GROUP_ICON = 'Layers';   // the default mark of a group line (setup: groupIcon)
export function useSimpleRows({ simpleRows, groupText, elementWord, elementsWord, groupIcon, itemsOf }) {
  const { t } = useTranslation('common');
  const [openNodes, setOpenNodes] = useState(() => new Set());
  const toggleNode = useCallback((nid) => setOpenNodes(prev => { const b = new Set(prev); if (b.has(nid)) b.delete(nid); else b.add(nid); return b; }), []);
  const mode = simpleRowsOf(simpleRows);
  // T2323: words(count) = the group line's text. The setup's template / words win; the defaults
  // are translated, the element word through the plural (element / elementy / elementow).
  const words = useCallback((count) => {
    const tpl = typeof groupText === 'string' && groupText.trim() ? groupText : t('prodTree.groupText');
    const def = t('prodTree.elements', { count });
    return groupRowText(tpl, count, String(elementWord || '').trim() || def, String(elementsWord || '').trim() || def);
  }, [groupText, elementWord, elementsWord, t]);
  return useMemo(() => ({ mode, words, icon: groupIcon || PT_GROUP_ICON, itemsOf, openNodes, toggleNode }),
    [mode, words, groupIcon, itemsOf, openNodes, toggleNode]);
}
