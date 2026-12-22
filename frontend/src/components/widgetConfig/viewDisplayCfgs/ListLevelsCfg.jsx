// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/viewDisplayCfgs/ListLevelsCfg.jsx
// T17 S2/S4/S5 -- Levels builder for the `list` view type. Writes
// view.typeConfig.levels via the same `ch` channel CardContentCfg uses for
// photoFieldId / slot2Fields -- the flattened `levels` key round-trips into the
// v2 envelope through applyEnvelopePatch.
//
// T1130 -- this is a CHAPTER of the setup rail now (nav id `levels`), not a
// section appended below the root card config in ListDisplayCfg. Nothing about
// the model moved with it: same key, same `ch`, same chain rules. What changed
// is who answers "may this host configure a tree" -- it used to be the
// `enableLevels` prop threaded through ListDisplayCfg, and it is now the
// per-view nav lists (WidgetConfigPanel.NAV_VIEW_ITEMS.list,
// LinkedWidgetConfig.VIEW_NAV.list). A master-detail left list is in neither,
// so its rail greys the item; it stays flat for the same reason as before --
// that list IS the record selector, and a tree of foreign tables would have no
// right-pane contract.
//
// Model (DESIGN_list_levels.md S2):
//   levels = { enabled, maxDepth, hideEmptyBranches, chain: [...] }
//   chain[i] = { linkFieldId: "field_XXXX", tableId: <descent target>, card: {<CardContentCfg shape>} }
//   Level 0 = the list's table (rendered by the ROOT card config; NOT in chain).
//   chain[i] describes how to reach level i+1 and how to render its cards.
// Picker per level = link_row fields of that level's PARENT table; target ids
// read from the field payload's link_row_table_id (no new backend endpoint
// needed). The immediate back-link is hidden (anti U-turn). Chain is strictly
// top-down: add / remove at the tail only, no reorder (locked). REUSE
// CardContentCfg per level so there is one card editor. The chain rules
// themselves (picker filter / cascade truncate / add cap) live as pure
// functions in utils/levelsChain.js -- covered by test_levels_chain.cjs.
//
// T1126 -- two things about the SHAPE of this editor, neither of which touches
// the model:
//   S1: a level row collapses. Expanded it is a picker + a FilterControl
//       (T1114) + a whole CardContentCfg, so four levels is several screens
//       while the designer edits exactly one. Collapse is local state only --
//       nothing is written on toggle, and the collapsed header carries a
//       summary (link field, arrow, target table, condition count) so folding
//       a level compacts it instead of hiding it. Default: the tail is open,
//       everything above it is folded, and an explicit toggle wins over that.
//   S2: the levels deliberately have NO drag handle, and the breadcrumb above
//       the list is what says why. chain[i] is a descent STEP whose link field
//       belongs to the table the previous level landed on -- swapping two
//       levels aims a link field at a table that has no such field, so the
//       "reorder" would be a rebuild. Two sections higher, the card slot rows
//       ARE drag-sortable, because those are a SET of fields of one table.
//       Same visual language, different promise; the path has to be legible.
import { useEffect, useMemo, useState } from "react";
import { HelpTip, HelpNote } from "../../../help/HelpText";   // T1112: shared help registry
import { Trash2, ChevronDown, ChevronRight } from "lucide-react";
import { Toggle, F, useTables } from "../PanelPrimitives";
import SearchableSelect from "../../SearchableSelect";
import { getBrFields } from "../../../api/baserow";
import {
  pickerLinkFields, parentTableOf, prevTableOf, chainAfterLinkChange, canAddLevel,
  descentFilterActive,
} from "../../../utils/levelsChain";
import CardContentCfg from "./CardContentCfg";
import FilterControl from "../../FilterControl";   // T1114: per-level filter on the descent target
import { LayoutPicker } from "../MasterDetailConfig";   // T1579: the SAME picker MasterDetailConfig and LinkedWidgetConfig mount

// T1123: the caption of the enable row. T1130 un-exported it -- the greyed
// stand-in in ListDisplayCfg that used to share it is gone with the section.
const LEVELS_SECTION_LABEL = 'Levels (tree)';

// T1126 -- how many conditions the collapsed header reports. Groups nest, so a
// flat `conditions.length` would call a group of four "1 condition" and make
// the summary quietly wrong about how much is hidden underneath.
function countConditions(node) {
  if (!node || !Array.isArray(node.conditions)) return 0;
  return node.conditions.reduce(
    (n, c) => n + (c && Array.isArray(c.conditions) ? countConditions(c) : 1), 0);
}

// One chain level: a link-field picker over the parent table + (once a link is
// chosen) the per-level MiniatureCard editor scoped to chain[i].card.
function LevelRow({ index, level, parentTableId, prevTableId, isLast, expanded, tableNameOf, onToggle, onChangeLink, onChangeCard, onChangeFilter, onChangeLayout, onRemove }) {
  const [fields, setFields] = useState([]);
  useEffect(() => {
    let alive = true;
    if (!parentTableId) { setFields([]); return; }
    getBrFields(parentTableId).then(r => { if (alive) setFields(r?.fields ?? []); }).catch(() => { if (alive) setFields([]); });
    return () => { alive = false; };
  }, [parentTableId]);

  const selFid = level.linkFieldId || '';
  const linkFields = pickerLinkFields(fields, prevTableId, selFid);
  const linkOpts = [
    { value: '', label: '— pick a link field —' },
    ...linkFields.map(f => ({
      value: f.id,
      label: f.title + (f.link_row_table_id ? ' → ' + (tableNameOf(f.link_row_table_id) || ('#' + f.link_row_table_id)) : ''),
    })),
  ];

  const pick = (val) => {
    const f = linkFields.find(x => x.id === val);
    onChangeLink(index, val, f ? f.link_row_table_id : null);
  };

  const ready = !!level.linkFieldId && !!level.tableId;

  // T1126 -- the collapsed summary. The field title comes from the parent
  // table's schema, which this row already loads for the picker; before it
  // arrives the saved id is all there is, and a level that was never
  // configured says so rather than rendering an empty arrow.
  const selField = fields.find(f => f.id === selFid) || null;
  const targetName = level.tableId != null ? (tableNameOf(level.tableId) || ('#' + level.tableId)) : null;
  const summary = level.linkFieldId
    ? ((selField ? selField.title : 'link field') + (targetName ? ' → ' + targetName : ''))
    : 'not configured yet';
  const condCount = descentFilterActive(level) ? countConditions(level.filter) : 0;

  return (
    <div className={'rounded-lg border border-line bg-surface ' + (expanded ? 'p-2.5 space-y-2' : 'px-2.5 py-1.5')}>
      <div className="flex items-center justify-between gap-2">
        <button onClick={onToggle} title={expanded ? 'Collapse level' : 'Expand level'}
          className="flex items-center gap-1.5 min-w-0 flex-1 text-left">
          <span className="text-fg-faint hover:text-fg-muted flex-shrink-0">
            {expanded ? <ChevronDown size={12} /> : <ChevronRight size={12} />}
          </span>
          <span className="text-xs font-semibold text-fg flex-shrink-0">Level {index + 1}</span>
          {!expanded && <span className="text-xs text-fg-faint truncate">{summary}</span>}
          {!expanded && condCount > 0 && (
            <span className="text-2xs text-fg-faint border border-line rounded-lg px-1 py-px flex-shrink-0">
              filter {condCount}
            </span>
          )}
        </button>
        {isLast && (
          <button onClick={() => onRemove(index)} className="text-fg-faint hover:text-red-500 p-0.5 flex-shrink-0" title="Remove level">
            <Trash2 size={12} />
          </button>
        )}
      </div>
      {expanded && (
        <>
          <F label="Link field">
            <SearchableSelect value={selFid} onChange={pick} options={linkOpts} />
          </F>
          {ready && (
            <>
              {/* T1114: conditions on the DESCENT TARGET -- "under each project,
                  only the open orders". Scoped to level.tableId, which the picker
                  above already resolved. Deliberately NOT LinkedDimensionFilter:
                  that control speaks about records leaving an AGGREGATION, and a
                  tree has no totals to distort -- here a filtered-out child is
                  simply not listed. Same builder, different promise. */}
              <F label={`Filter ${tableNameOf(level.tableId) || 'linked records'}`}>
                <FilterControl tableId={level.tableId} value={level.filter || undefined}
                  onChange={(f) => onChangeFilter(index, f)} />
                <HelpTip id="list.levelFilter" />
              </F>
              {/* T1579 (decyzja opiekuna projektu 2026-09-07): the record layout is picked PER
                  LEVEL, next to the card and the filter, because all three are
                  keyed by the same descent target. A node at this level opens in
                  THIS layout; the widget's own `recordLayoutId` belongs to the
                  ROOT table and opening a child in it would be the mistake
                  ListView's comment has warned about since T17.
                  Nothing is picked = no affordance on that level (T1464's
                  contract, one level down), never a fallback: the table's
                  `default` flag is a normalizer artifact (T930) and the row-click
                  pin is deliberately LAST in "explicit > widget > pin". */}
              <F label={`Open ${tableNameOf(level.tableId) || 'linked records'} in`}>
                <LayoutPicker tableId={level.tableId} value={level.recordLayoutId}
                  onChange={(v) => onChangeLayout(index, v)} />
                <HelpTip id="list.levelLayout" />
              </F>
              <div>
                <span className="text-xs text-fg-faint">Card for {tableNameOf(level.tableId) || 'linked records'}</span>
                <CardContentCfg c={{ ...(level.card || {}), tableId: level.tableId }} ch={(p) => onChangeCard(index, p)} />
              </div>
            </>
          )}
        </>
      )}
    </div>
  );
}

function ListLevelsCfg({ c, ch }) {
  const rootTableId = c.tableId;
  const levels = c.levels && typeof c.levels === 'object' ? c.levels : null;
  const enabled = !!levels?.enabled;
  const maxDepth = levels?.maxDepth ?? 5;
  const hideEmpty = !!levels?.hideEmptyBranches;
  const chain = Array.isArray(levels?.chain) ? levels.chain : [];

  const tables = useTables();
  const tnameMap = useMemo(() => Object.fromEntries(tables.map(t => [String(t.value), t.label])), [tables]);
  const tableNameOf = (id) => (id == null ? null : (tnameMap[String(id)] ?? null));

  // T1126 -- collapse state, by index, PRESENTATION ONLY: it never reaches
  // `ch`, so folding a level cannot dirty the view. The map holds overrides;
  // with no override the tail is open and everything above it is folded,
  // which is where the designer's attention actually is after adding a level.
  const [openOverride, setOpenOverride] = useState({});
  const isOpen = (i) => (openOverride[i] === undefined ? i === chain.length - 1 : openOverride[i]);
  const toggleOpen = (i) => setOpenOverride(prev => ({ ...prev, [i]: !(prev[i] === undefined ? i === chain.length - 1 : prev[i]) }));

  // Always persist the full levels object with defaults so the key is
  // well-formed even on the first toggle.
  const writeLevels = (patch) => ch({ levels: { enabled: false, maxDepth: 5, hideEmptyBranches: false, chain: [], ...(levels || {}), ...patch } });
  const setEnabled = (v) => writeLevels({ enabled: v });
  const setHideEmpty = (v) => writeLevels({ hideEmptyBranches: v });
  // The chain only ever shrinks from the tail, so surviving levels keep their
  // index -- and their override. Overrides past the new tail are dropped, or a
  // re-added level would inherit a stale open/closed state from a level that
  // no longer exists.
  const setChain = (next) => {
    setOpenOverride(prev => {
      const kept = {};
      Object.keys(prev).forEach(k => { if (Number(k) < next.length) kept[k] = prev[k]; });
      return kept;
    });
    writeLevels({ chain: next });
  };

  const onChangeLink = (i, fid, targetTid) => setChain(chainAfterLinkChange(chain, i, fid, targetTid));
  const onChangeCard = (i, patch) =>
    setChain(chain.map((lvl, j) => (j === i ? { ...lvl, card: { ...(lvl.card || {}), ...patch } } : lvl)));
  // T1114: an empty tree is stored as null, not as {conditions:[]} -- the
  // renderer asks "is there a filter here" in three places, and one shape for
  // "no" keeps that question answerable without a special case.
  const onChangeFilter = (i, f) =>
    setChain(chain.map((lvl, j) => (j === i
      ? { ...lvl, filter: (f && Array.isArray(f.conditions) && f.conditions.length) ? f : null }
      : lvl)));
  // T1579: `undefined` from the picker means "nothing picked" -- stored as null,
  // the one shape the renderer asks about (levelLayoutOf), so "no layout here"
  // has a single answer rather than two that read the same.
  const onChangeLayout = (i, v) =>
    setChain(chain.map((lvl, j) => (j === i ? { ...lvl, recordLayoutId: v || null } : lvl)));
  const removeLevel = (i) => setChain(chain.slice(0, i));

  const canAdd = canAddLevel(chain, rootTableId, maxDepth);
  const atCap = chain.length >= maxDepth - 1;
  const addLevel = () => { if (canAdd) setChain([...chain, { linkFieldId: null, tableId: null, card: {} }]); };

  // T1123: was `return null`, i.e. the section vanished while the list had no
  // table yet -- the same absence-with-two-meanings this ticket is about, just
  // triggered by state instead of by host. Shown with the reason instead.
  // T1130: the reason is the same registry entry, on the surface a TAB BODY can
  // wear. SetupSectionUnavailable is a section HEADER stand-in (a rule, then a
  // greyed caption saying "a section ends above me") -- correct while this hung
  // below the card config, wrong as the first thing in its own chapter, where
  // the caption would only repeat the rail entry the reader just clicked.
  if (!rootTableId) return <div className="px-1 py-2"><HelpNote id="list.levelsNoTable" /></div>;

  // T1130: no `pt-3 border-t` any more -- the rule and the top padding said
  // "another section ends above me", which was true while this hung below the
  // card config and is a lie at the top of its own tab.
  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between">
        <span className="text-xs font-medium text-fg-muted uppercase tracking-wide">{LEVELS_SECTION_LABEL}<HelpTip id="list.levels" /></span>
        <Toggle checked={enabled} onChange={setEnabled} />
      </div>
      {enabled && (
        <div className="space-y-3">
          {chain.length === 0 && <p className="text-xs text-fg-faint italic">No levels yet — add the first link step.</p>}
          {/* T1126 S2 -- the path, spelled out. This is the answer to "why can I
              not drag these": the order is the chain of links, not a preference. */}
          {chain.length > 0 && (
            <div className="flex items-center gap-1 flex-wrap text-2xs"
              title="Each level descends through a link field of the level above it, so the order follows the chain and cannot be rearranged.">
              <span className="px-1.5 py-0.5 rounded-lg bg-canvas text-fg-muted">{tableNameOf(rootTableId) || 'this table'}</span>
              {chain.map((lvl, i) => (
                <span key={i} className="flex items-center gap-1 text-fg-faint">
                  <span>→</span>
                  <span className={'px-1.5 py-0.5 rounded-lg ' + (lvl.tableId != null ? 'bg-canvas text-fg-muted' : 'border border-dashed border-line')}>
                    {lvl.tableId != null ? (tableNameOf(lvl.tableId) || ('#' + lvl.tableId)) : '…'}
                  </span>
                </span>
              ))}
            </div>
          )}
          {chain.map((lvl, i) => (
            <LevelRow key={i} index={i} level={lvl}
              parentTableId={parentTableOf(chain, i, rootTableId)} prevTableId={prevTableOf(chain, i, rootTableId)}
              isLast={i === chain.length - 1} expanded={isOpen(i)} tableNameOf={tableNameOf}
              onToggle={() => toggleOpen(i)}
              onChangeLink={onChangeLink} onChangeCard={onChangeCard} onChangeFilter={onChangeFilter}
              onChangeLayout={onChangeLayout} onRemove={removeLevel} />
          ))}
          <button onClick={addLevel} disabled={!canAdd}
            className={'w-full text-xs rounded-lg border border-dashed border-line py-1.5 transition-colors ' +
              (canAdd ? 'text-fg-muted hover:border-accent/60 hover:text-fg' : 'text-fg-faint opacity-60 cursor-not-allowed')}>
            + Add level
          </button>
          {atCap && <p className="text-xs text-fg-faint italic">Maximum depth ({maxDepth}) reached.</p>}
          {chain.length > 0 && (
            <div className="flex items-center justify-between pt-1">
              <span className="text-xs text-fg-muted">Hide empty branches<HelpTip id="list.hideEmptyBranches" /></span>
              <Toggle checked={hideEmpty} onChange={setHideEmpty} />
            </div>
          )}
        </div>
      )}
    </div>
  );
}

export default ListLevelsCfg;
