// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/ProdTree/index.jsx
// T2243: Production tree -- a BOM's operations as a dependency tree. The progress
// bars answer "how many"; this answers "what can move": an operation of an assembly
// in which at least one element can be started NOW gets a dashed frame in the tenant
// accent with a Play icon (round 7; it was a red warning frame on the whole-step
// bottleneck before). Orders are never marked that way -- they say where the order stands.
//
// A VIEW TYPE. On a record card's linked widget the host record (a project) scopes the
// rows through scopeRowIds, like the chart and the pivot; since T2250 also on a page's
// data widget, over the whole table (every project), where the third view -- By
// operation, WorkView.jsx -- lists what can be done for one operation, grouped by
// project (projectFieldId), and the user filters (the "Status projektu" dropdown)
// narrow the rows client-side. One fetch, narrowed to the columns the model reads; the
// whole tree is folded in the browser by prodTreeModel.js (pure, tested headless).
//
// typeConfig keys: parentFieldId (self-link), typeFieldId + assemblyValue (which
//   rows are assemblies; blank = "a row with children"), labelFieldId + label2FieldId
//   (+ labelFallbackFieldId when the second is empty), thumbFieldId (round 3: a small
//   picture of the assembly from an attachment field), recordLayoutId (round 4: a
//   click on a name / picture / listed row opens that record in THIS layout; blank =
//   nothing is clickable, never a default), doneValue
//   (blank = any status counts), operations [{id,label,fieldId,statusFieldId,
//   parallel,hue,color}], defaultView ('simple' | 'advanced'; round 2: Simple is one
//   row per operation with a bar, Advanced is the assembly tree), layout ('chart' |
//   'outline', the Advanced view's drawing), startDepth, clickToRecords
//   (a click on an operation lists the rows behind its count, done or not; round 6:
//   each row says what IT waits for -- rowBlockers in the model),
//   plus the CommonFields chrome. operations[].order (round 7) marks a purchase: such
//   a step is never marked "can start". orderStates (round 8) = which values of the
//   outgoing order's status mean not ordered / ordered / to check / completed / problem
//   ({notOrdered,ordered,toCheck,completed,problem}: [values]); a bucket left out takes
//   the northwind default, an unknown value reads "not ordered" and is named in the tooltip.

import { useState, useMemo, useContext, useRef, useCallback, useEffect } from 'react';
import { ChevronRight, ChevronDown, AlertTriangle, Play, Check, Truck, PackageCheck, ChevronsDownUp, ChevronsUpDown, Network, Maximize2, X, ZoomOut } from 'lucide-react';
import { toWhereString, andWhereStrings } from '../../components/FilterControl/utils';
import { usePageSSE } from '../../hooks/usePageSSE';
import { PageIdContext } from '../../context/PageIdContext';
import WidgetHeader from '../../components/WidgetHeader';
import ViewSwitcher from '../../components/ViewSwitcher';
import { HEADING_SIZE } from '../../utils/textSizes';
import useSchemaThenRows from '../../hooks/useSchemaThenRows';
import WidgetUserFilterBar from '../../components/WidgetUserFilterBar';
import { useHeightCap } from '../useHeightCap';
import { cellText } from '../../utils/cellText';
import { collatorCompare } from '../../utils/sortingFns';
import { operationColor, PROD_TREE_START_DEPTH } from './operationColor';
import { EMPTY_LIST, EMPTY_OBJECT } from '../../utils/stableEmpty';
import { SetupIssueStrip, ViewState } from '../../components/WidgetStates';
import SmartPortal from '../../components/SmartPortal';
import { MenuSurface, MenuLabel } from '../../components/MenuPrimitives';
import Segmented from '../../components/Segmented';
import portal from '../../utils/portal';
import useEscapeKey from '../../hooks/useEscapeKey';
import { writeJSON } from '../../utils/storage';
import { useAuth } from '../../context/AuthContext';
import { Z } from '../../constants';
import useOpenRecord from '../../hooks/useOpenRecord';   // the only sender of edablo:open-record (it stamps the nesting depth)
import { useElementItems, useSimpleRows, ITEM_RANK, useProdTreeWords, useProdTreePrint, useTreeViewport, useWorkList, useProdTreeUserFilters, useProdTreeCounters, usePickedOperation, useStatusTab, usePersonFilter, useTreeFilter, PT_WHO_ALL, sortOpRowNodes, ptUserKey, ptRead } from './prodTreeHooks';
import WorkView from './WorkView';   // T2250: the By-operation view
import { AssemblyThumb, AssemblyName, StatusBadge, READY_FRAME, READY_INK, ROW_THUMB_PX, OperationTabs, OpMark, IconSprite, StatusTabs, PersonChip, PersonFilterChip, orderSay } from './prodTreeParts';
import { evalNode, conditionFieldIds } from '../../utils/conditionEval';
import SvgIcon from '../../components/IconPicker/SvgIcon';
import { orderGate, personFieldByName, PT_STATUS_TABS, nodePasses } from './prodTreeModel';   // T2250 round 6
import { orderNoFieldByName, buildProdTree, operationStages, cellPresent, cellDone, cellName, openToDepth, operationRows, assemblyLabel, firstAttachment, isOrderOperation, orderFieldsByName, orderStateOf, orderWords, operationIcon, markerOf } from './prodTreeModel';
import { useTranslation } from 'react-i18next';

const rid = row => row?.Id ?? row?.id;
// Geometry of the tree, named so the render asks for a role (the Tree's T1495 rule).
const CARD_W_PX = 196;         // a group card in the chart layout: one column of chips, always this wide
const OUTLINE_INDENT_PX = 18;  // one nesting level in the outline layout
const ROWS_POPOVER_MIN_PX = 420;   // room for a name AND "waits for: <operation>" on one line
const ROWS_POPOVER_MAX_PX = 320;   // the list behind a count scrolls past this height
// T2323: every word the widget writes itself is i18n (common prodTree.*); the code keeps keys
// and decides on codes / states, the text is produced only on the way out.
const VIEW_VALUES_LIST = ['simple', 'advanced', 'work'];   // T2250: + the work list (labels: prodTree.view.<value>)
const VIEW_VALUES = new Set(VIEW_VALUES_LIST);
// A node / line status -> its tooltip phrase (progress reads as waiting).
const statusTitle = (t, s) => t('prodTree.statusTitle.' + (s === 'done' || s === 'ready' ? s : 'waiting'));
// Round 7, the final shape of the states (the maintainer, corrections 2 + 3):
//   SHOP operations have TWO marked states -- "can start" (a Play icon and a dashed frame
//   in the TENANT ACCENT, orange on northwind; never red, never a warning triangle: it is an
//   action, not an alarm) and "done" (greyed, with a tick). There is no "in progress":
//   a step that is neither is plain, whether or not some of its rows are finished.
//   ORDER operations are never "can start". They say where the order stands, from fields
//   the BOM already has. Round 8: delivered = the ROW is ticked done; for the rest the
//   status of the outgoing order decides -- problem (the red warning: red is for real
//   problems) / to check / ordered / not ordered -- through a mapping kept in the config
//   (typeConfig.orderStates, northwind values by default; prodTreeModel.orderStateOf).
// T2272: a skipped assembly says prodTree.notApplicable instead of "No operations" (typeConfig.skipLabel overrides).


// Round 8: what an order node says next to its count, most pressing first -- each with
// its own icon, the problem one in red.
function OrderMarks({ n, className = '' }) {
  const { t } = useTranslation('common');
  if (!n.order || n.status === 'done' || !(n.problem || n.check || n.ordered)) return null;
  return (
    <span data-pt-chip-ordered className={'inline-flex flex-wrap items-center gap-x-2 text-fg-muted ' + className}>
      {n.problem > 0 && <span data-pt-mark="problem" className="inline-flex items-center gap-1 whitespace-nowrap text-fg font-semibold"><AlertTriangle size={12} className="shrink-0 text-danger" />{t('prodTree.order.problem', { count: n.problem })}</span>}
      {n.check > 0 && <span data-pt-mark="check" className="inline-flex items-center gap-1 whitespace-nowrap text-fg"><PackageCheck size={12} className="shrink-0" />{t('prodTree.order.check', { count: n.check })}</span>}
      {n.ordered > 0 && <span data-pt-mark="ordered" className="inline-flex items-center gap-1 whitespace-nowrap"><Truck size={12} className="shrink-0" />{t('prodTree.order.ordered', { count: n.ordered })}</span>}
    </span>
  );
}
function OpChip({ node, op, onClick, block = false, tip = '' }) {
  const { t } = useTranslation('common');
  const s = node.status;
  const frame = s === 'ready' ? READY_FRAME
    : s === 'done' ? 'border border-line text-fg-faint opacity-60'
    : 'border border-line text-fg-2';
  const Tag = onClick ? 'button' : 'span';
  return (
    <Tag {...(onClick ? { type: 'button', onClick: (e) => onClick(e.currentTarget), 'data-tap': true } : {})}
      data-pt-node={node.id} data-pt-status={s} data-pt-order={node.order ? '1' : '0'} data-pt-op-label={op.label} data-pt-done={node.done} data-pt-total={node.total} data-pt-ordered={node.ordered || 0}
      title={tip || (t('prodTree.tipDone', { name: op.label, done: node.done, total: node.total }) + ' · ' + statusTitle(t, s))}
      className={(block ? 'flex flex-wrap w-full ' : 'inline-flex ') + 'items-center gap-x-1 rounded-lg pl-1 pr-1.5 min-h-6 py-0.5 text-2xs leading-tight ' + frame + (onClick ? ' cursor-pointer hover:bg-surface-2' : '')}>
      <OpMark op={op} />
      {/* Round 7: the whole name, always -- it wraps inside a card and runs on in the outline. */}
      <span data-pt-chip-label className={'text-left ' + (block ? 'flex-1 min-w-0 break-words' : 'whitespace-nowrap')}>{op.label}</span>
      <span className="font-semibold tabular-nums whitespace-nowrap">{node.done}/{node.total}</span>
      {s === 'done' && <Check size={12} className="shrink-0" />}
      {s === 'ready' && <Play size={12} className={'shrink-0 ' + READY_INK} />}
      {/* "42/231 · 1 problem · 3 to check · 12 ordered": on its own line inside a card, after the count in the outline. */}
      <OrderMarks n={node} className={block ? 'basis-full pl-2.5' : ''} />
    </Tag>
  );
}

function GroupCard({ g, tree, opByKey, open, onToggle, onNode, looseLabel, outline, thumbOf, onOpen, tipOf, pass = null, pick = '', skipLabel = '' }) {
  const { t } = useTranslation('common');
  // T2272: an assembly the setup skips (its own row matches "Skip rows where") is a greyed
  // container that says why it has no operation; its sub-assemblies render as usual.
  const skippedNote = g.skipped ? <span data-pt-skipped className="text-2xs text-fg-faint italic">{skipLabel || t('prodTree.notApplicable')}</span> : null;
  const hasKids = g.children.length > 0;
  const closed = hasKids && !open;
  const parts = closed ? g.roll.parts : 0;   // round 7: distinct PARTS of the whole branch that can start shop work (orders not counted)
  const Chevron = open ? ChevronDown : ChevronRight;
  // Round 2 (the maintainer): no "›" between chips -- it read as "expand" and nothing expanded.
  // The order is the position: one column in a card, always the operation list's order.
  const chips = g.nodes.filter(nid => nodePasses(tree.nodes.get(nid), pass) && (!pick || tree.nodes.get(nid).op === pick)).map((nid) => {   // R5.2: the picked operation's chips only; T2271: + status tab / person
    const n = tree.nodes.get(nid);
    return <OpChip key={nid} block={!outline} node={n} op={opByKey.get(n.op)} tip={tipOf ? tipOf(n) : ''} onClick={onNode ? (el) => onNode(g, n, el) : null} />;
  });
  // What a closed card hides, in words. Round 7 (the maintainer): ONE number and nothing else --
  // how many parts in the branch can start work; no badge at all when there is none.
  // (The sub-assembly count is gone: it counted nested ones and matched nothing he saw.)
  // Dark ink on the tint, like the "can start" badge.
  const more = parts > 0 && (
    <span data-pt-more className="shrink-0 rounded-lg px-1.5 h-5 inline-flex items-center gap-1 text-2xs font-medium whitespace-nowrap bg-accent-tint/10 text-fg border border-dashed border-accent"
      title={t('prodTree.partsCanStartTip', { count: parts })}>
      <Play size={12} className={'shrink-0 ' + READY_INK} />{t('prodTree.partsCanStart', { count: parts })}
    </span>
  );
  // Round 4: two hit areas. The chevron expands / collapses; the name and the picture
  // open the assembly's record.
  const head = (
    <div data-pt-group={g.id || 'loose'} className={'flex items-center gap-1 min-w-0 text-xs font-semibold text-fg ' + (outline ? '' : 'w-full')}>
      {hasKids
        ? <button type="button" data-tap data-pt-toggle onClick={() => onToggle(g.id)} title={open ? t('tree.collapse') : t('tree.expand')}
            className="shrink-0 h-6 w-5 flex items-center justify-center rounded-lg text-fg-faint hover:bg-surface-2 cursor-pointer"><Chevron size={14} /></button>
        : <span className="w-5 shrink-0" />}
      <AssemblyName id={g.id} label={g.id ? g.label : looseLabel} file={thumbOf && g.id ? thumbOf(g.id) : null} hasThumbs={!!thumbOf && !!g.id}
        onOpen={onOpen} clamp={!outline} spacer={!!outline} className="flex-1" />
      {outline && more}
    </div>
  );
  if (outline) {
    return (
      <div className="flex items-center gap-2 py-1 border-b border-line min-w-0" style={{ paddingLeft: g.depth * OUTLINE_INDENT_PX }}>
        <div className="w-64 shrink-0 min-w-0 flex">{head}</div>
        <div className={'flex flex-wrap items-center gap-1 min-w-0' + (g.skipped ? ' opacity-60' : '')}>{chips.length ? chips : (skippedNote || <span className="text-2xs text-fg-faint">{t('prodTree.noOperations')}</span>)}</div>
      </div>
    );
  }
  return (
    <div data-pt-card data-pt-card-skipped={g.skipped ? '1' : undefined}
      className={'rounded-xl border px-1.5 py-1 space-y-1 shrink-0 ' + (g.skipped ? 'border-dashed border-line bg-surface-2 opacity-60' : 'border-line bg-surface')} style={{ width: CARD_W_PX }}>
      {head}
      {skippedNote && <div className="pl-5">{skippedNote}</div>}
      {more && <div className="pl-5">{more}</div>}
      {chips.length > 0 && <div className="flex flex-col gap-0.5">{chips}</div>}
    </div>
  );
}

// The chart layout: a card, a stem, then the children side by side under one rail.
// Round 7 (the tree was cut off on BOTH sides on the maintainer's screen and its left part could
// not be scrolled to): a centred child WIDER than its column overflows to the left, where
// no scrollbar reaches. So nothing here may ever be narrower than what it holds -- every
// level is `w-max` (its own max-content, asked for outright instead of inferred through
// nested column flexboxes, which engines do not size alike) and the branch is a one-column
// GRID, whose track is the widest item by definition. The canvas starts at the left edge.
function ChartBranch({ gid, ctx }) {
  const g = ctx.tree.groups.get(gid);
  const open = ctx.openSet.has(gid);
  const kids = open ? ctx.kidsOf(g) : EMPTY_LIST;
  return (
    <div className="grid justify-items-center w-max shrink-0" data-pt-branch={gid || 'loose'}>
      <GroupCard g={g} tree={ctx.tree} opByKey={ctx.opByKey} open={open} onToggle={ctx.toggle} onNode={ctx.onNode} looseLabel={ctx.looseLabel} thumbOf={ctx.thumbOf} onOpen={ctx.onOpen} tipOf={ctx.tipOf} pass={ctx.pass} pick={ctx.pick} skipLabel={ctx.skipLabel} />
      {kids.length > 0 && (
        <>
          <div className="w-px h-3 bg-line-2" />
          <div className="flex items-start w-max">
            {kids.map((k, i) => (
              <div key={k} className="relative grid justify-items-center w-max px-1 shrink-0">
                {kids.length > 1 && <div className="absolute top-0 h-px bg-line-2" style={{ left: i === 0 ? '50%' : 0, right: i === kids.length - 1 ? '50%' : 0 }} />}
                <div className="w-px h-3 bg-line-2" />
                <ChartBranch gid={k} ctx={ctx} />
              </div>
            ))}
          </div>
        </>
      )}
    </div>
  );
}

function OutlineBranch({ gid, ctx }) {
  const g = ctx.tree.groups.get(gid);
  const open = ctx.openSet.has(gid);
  return (
    <>
      <GroupCard outline g={g} tree={ctx.tree} opByKey={ctx.opByKey} open={open} onToggle={ctx.toggle} onNode={ctx.onNode} looseLabel={ctx.looseLabel} thumbOf={ctx.thumbOf} onOpen={ctx.onOpen} tipOf={ctx.tipOf} pass={ctx.pass} pick={ctx.pick} skipLabel={ctx.skipLabel} />
      {open && ctx.kidsOf(g).map(k => <OutlineBranch key={k} gid={k} ctx={ctx} />)}
    </>
  );
}

// Round 2: the SIMPLE view -- every operation on its own line, in the order of work,
// with a bar. A click opens the assemblies behind the line, each saying how far it is
// and what it still waits for; a click on an assembly lists its rows (the same list
// the chips of the tree open).
// One ELEMENT (a BOM row) on a line: its picture, its name (opens the record where a layout is
// picked) and its own written state -- the popover behind a chip and the Simple view's opened
// groups / "list elements" mode draw it with this, so the three cannot drift (round 6).
function ElementLine({ it, onOpen, thumbOf, px = 'px-3', who = '' }) {
  const { t } = useTranslation('common');
  const Row = onOpen ? 'button' : 'div';
  return (
    <Row {...(onOpen ? { type: 'button', 'data-tap': true, onClick: () => onOpen(it.id), title: t('tree.openRecord') } : {})}
      data-pt-row={it.id} data-pt-row-done={it.done ? '1' : '0'} data-pt-row-status={it.status} {...(it.tip ? { title: it.tip, 'data-pt-row-tip': it.tip } : {})}
      className={'w-full flex items-center gap-2 ' + px + ' py-1 text-xs text-left ' + (it.done ? 'text-fg-faint' : 'text-fg font-medium') + (onOpen ? ' cursor-pointer hover:bg-surface-2' : '')}>
      {thumbOf && <AssemblyThumb file={it.file} spacer px={ROW_THUMB_PX} />}
      <span className="flex-1 min-w-0 truncate" data-pt-row-label>{it.label}</span>
      <PersonChip names={who} />
      <StatusBadge kind={it.status} text={it.text} />
    </Row>
  );
}

// rs (round 6) = how the opened lines read: { mode: 'group' | 'elements', text / one / many (the
// group line's words), icon, itemsOf(node), openNodes, toggleNode }. `clickable` = the setup's
// "A click on an operation lists its records".
function SimpleView({ tree, rowsList, opByKey, openOps, onToggleOp, clickable, groupName, thumbOf, onOpen, waitReasonOf, tipOf, pass, rs, namesOf }) {
  const { t } = useTranslation('common');
  // The REASON only -- the state itself is the badge next to it (round 5). Round 6: the
  // reason is the sum of what each unfinished ELEMENT of the line waits for.
  // A line that can start says more only when some of its elements still wait.
  // An order line says where its orders stand in the badge itself; no reason follows.
  const orderBadge = (n) => {
    if (n.status === 'done') return { kind: 'delivered', text: '' };
    const w = orderWords(n, true, orderSay(t));
    const kind = n.problem > 0 ? 'problem' : n.check > 0 ? 'check' : n.ordered > 0 ? 'ordered' : 'notordered';
    return { kind, text: kind === 'notordered' ? '' : w.join(' · ') };
  };
  // T2323: '' when every open element can start -- decided on the blockers (waitReasonOf), never
  // by comparing the reason with a word, which breaks the day the word is translated.
  const waitText = (n) => ((n.status === 'done' || n.order) ? '' : waitReasonOf(n));
  return (
    <div className="px-2.5 py-1.5 space-y-0.5" data-pt-simple="1">
      {rowsList.map(r => {
        const op = opByKey.get(r.op); const open = openOps.has(r.op);
        const Chevron = open ? ChevronDown : ChevronRight;
        const frame = r.status === 'ready' ? READY_FRAME
          : r.status === 'done' ? 'border border-transparent text-fg-faint hover:bg-surface-2'
          : 'border border-transparent text-fg hover:bg-surface-2';
        const pct = r.total > 0 ? Math.round((r.done / r.total) * 100) : 0;
        return (
          <div key={r.op}>
            <button type="button" data-tap onClick={() => onToggleOp(r.op)} data-pt-oprow={r.op} data-pt-status={r.status}
              title={op.label + ' — ' + t('prodTree.ofTotal', { done: r.done, total: r.total }) + (r.order && r.status !== 'done' ? '' : ' · ' + statusTitle(t, r.status)) + (r.ready ? ' (' + t('prodTree.assemblies', { count: r.ready }) + ')' : '')}
              className={'w-full flex items-center gap-2 rounded-lg px-2 min-h-8 py-1 text-xs cursor-pointer ' + frame}>
              <Chevron size={14} className="shrink-0 text-fg-faint" />
              <OpMark op={op} />
              <span className="w-28 sm:w-48 shrink-0 break-words leading-tight text-left font-medium">{op.label}</span>
              <span className="flex-1 min-w-12 h-2 rounded-full bg-surface-2 overflow-hidden">
                <span className={'block h-full rounded-full' + (op.marker === 'color' ? '' : ' bg-fg-muted')} style={{ width: pct + '%', ...(op.marker === 'color' ? { background: op.color } : {}) }} />
              </span>
              <span data-pt-op-ordered className="shrink-0 text-2xs"><OrderMarks n={r} /></span>
              {/* R5.3: done of total lives HERE only -- the bar on top carries the "what can I do" counters. */}
              <span className="w-16 shrink-0 text-right font-semibold tabular-nums" data-pt-opcount>{r.done}/{r.total}</span>
              <span className="w-4 shrink-0 flex justify-center">
                {r.status === 'done' && <Check size={14} />}
                {r.status === 'ready' && <Play size={14} className={READY_INK} />}
              </span>
            </button>
            {open && rs.mode === 'elements' && (() => {
              // R6.1 "list elements": the elements themselves under the operation, no groups --
              // each line is ONE BOM row with its own state, so nothing reads as an assembly.
              const items = r.nodes.flatMap(nid => rs.itemsOf(tree.nodes.get(nid))).filter(it => !pass || pass(it.id, r.op))
                .sort((a, b) => (ITEM_RANK[a.status] - ITEM_RANK[b.status]) || collatorCompare(a.label, b.label));
              return <div className="pl-7 pb-1" data-pt-elements={r.op}>{items.map(it => <ElementLine key={it.id} it={it} onOpen={onOpen} thumbOf={thumbOf} who={namesOf(it.id, r.op)} />)}</div>;
            })()}
            {open && rs.mode !== 'elements' && (
              <div className="pl-7 pb-1">
                {r.nodes.filter(nid => nodePasses(tree.nodes.get(nid), pass)).map(nid => {
                  const n = tree.nodes.get(nid);
                  // R6.1: the line is a GROUP of elements, and says so -- an icon, "in <name> ·
                  // N elements" (setup words) -- and it opens in place onto its elements. Two
                  // hit areas still: the name / picture opens the assembly's record; the chevron,
                  // the count and the state open the elements.
                  const canOpen = !!rs.itemsOf && clickable;
                  const isOpen = canOpen && rs.openNodes.has(nid);
                  const Rest = canOpen ? 'button' : 'div';
                  const words = rs.words(n.total);
                  const toggleHere = canOpen ? { type: 'button', 'data-tap': true, 'data-pt-group-toggle': nid, 'aria-expanded': isOpen, onClick: () => rs.toggleNode(nid) } : {};
                  const GChevron = isOpen ? ChevronDown : ChevronRight;
                  return (
                    <div key={nid}>
                      <div data-pt-node={n.id} data-pt-status={n.status} data-pt-group-line={n.group || 'loose'} title={tipOf(n)}
                        className={'flex flex-wrap items-center gap-x-2 gap-y-0.5 px-1 py-0.5 text-2xs ' + (thumbOf ? 'min-h-10 ' : 'min-h-7 ') + (n.status === 'done' ? 'text-fg-faint' : 'text-fg-2')}>
                        <span className="flex items-center gap-1 min-w-0 max-w-full sm:w-80 shrink-0">
                          {canOpen
                            ? <button {...toggleHere} data-tap title={isOpen ? t('prodTree.hideElements') : t('prodTree.showElements')} className="shrink-0 h-7 w-5 flex items-center justify-center rounded-lg text-fg-faint hover:bg-surface-2 cursor-pointer"><GChevron size={14} /></button>
                            : <span className="w-5 shrink-0" />}
                          <SvgIcon id={rs.icon} size={14} className="shrink-0 inline-flex text-fg-muted" data-pt-group-icon={rs.icon} />
                          {words.before && <span className="shrink-0 whitespace-nowrap" data-pt-group-before>{words.before}</span>}
                          <AssemblyName id={n.group} label={groupName(n.group)} file={thumbOf && n.group ? thumbOf(n.group) : null} hasThumbs={!!thumbOf}
                            onOpen={onOpen} spacer className="min-w-0 gap-2 px-1" />
                          {words.after && <span className="shrink-0 whitespace-nowrap" data-pt-group-after>{words.after}</span>}
                        </span>
                        <Rest {...toggleHere} className={'flex-1 min-w-0 flex items-center gap-2 rounded-lg px-1 min-h-7 text-left ' + (canOpen ? 'cursor-pointer hover:bg-surface-2' : '')}>
                          <span className="w-12 shrink-0 font-semibold tabular-nums" data-pt-count>{n.done}/{n.total}</span>
                          {n.order ? <StatusBadge {...orderBadge(n)} /> : <StatusBadge kind={n.status === 'progress' ? 'waiting' : n.status} />}
                          {waitText(n) && <span className="min-w-0 truncate text-fg-2" data-pt-wait>{waitText(n)}</span>}
                        </Rest>
                      </div>
                      {isOpen && <div className="pl-7" data-pt-group-elements={nid}>{rs.itemsOf(n).filter(it => !pass || pass(it.id, n.op)).map(it => <ElementLine key={it.id} it={it} onOpen={onOpen} thumbOf={thumbOf} who={namesOf(it.id, n.op)} />)}</div>}
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}

// Round 7: is the operation an order, and which fields say where the order stands.
// The setup's own picks win (sentFieldId / orderStatusFieldId / orderNoFieldId); with
// none, "<field> sent" and "Order status <field>" are found by name (words: typeConfig.orderWords).
function orderInfoOf(o, schema, schemaMap, words) {
  const title = schemaMap[o.fieldId].title;
  const order = isOrderOperation(o, o.label || title) || isOrderOperation(o, title);
  if (!order) return { order: false };
  const byName = orderFieldsByName(schema, title, words);
  const f = id => schemaMap[id] || null;
  const sentF = f(o.sentFieldId) || f(byName.sentId); const stF = f(o.orderStatusFieldId) || f(byName.statusId); const noF = f(o.orderNoFieldId);
  return { order: true, sentTitle: sentF?.title || null, orderStatusTitle: stF?.title || null, orderNoTitle: noF?.title || null,
    extraIds: [sentF, stF, noF].filter(Boolean).map(x => x.id) };
}
// T2250: what a line of the work list says beside the element -- the operation's order
// number and the order's status, found BY NAME next to the operation's field ("Order
// number <field>", "Order status <field>"), the setup's own picks winning for an
// order operation. No new field and no setup step: on a table without them the line
// simply has the contractor only.
function lineInfoOf(o, schema, schemaMap, words) {
  const title = schemaMap[o.fieldId].title;
  const f = id => schemaMap[id] || null;
  const noF = f(o.orderNoFieldId) || f(orderNoFieldByName(schema, title, words));
  const stF = f(o.orderStatusFieldId) || f(orderFieldsByName(schema, title, words).statusId);
  return { lineNoTitle: noF?.title || null, lineStatusTitle: stF?.title || null, lineIds: [noF, stF].filter(Boolean).map(x => x.id) };
}

export default function ProdTreeWidget({ config = EMPTY_OBJECT, widgetId = null, actionWidgetId = null, extraFilters = '', onHeightChange = null, fullBleed = false, viewNav = null, scopeRowIds = null, onTypeConfigChange = null }) {
  const { t: tc } = useTranslation('common');   // T2295: chrome labels
  const {
    tableId, parentFieldId = '', typeFieldId = '', assemblyValue = '', labelLeadFieldId = '', labelFieldId = '', label2FieldId = '', labelFallbackFieldId = '', thumbFieldId = '', doneValue = '',
    operations = EMPTY_LIST, orderStates = null, defaultView = 'simple', layout = 'chart', startDepth = PROD_TREE_START_DEPTH, clickToRecords = true, filters,
    title = '', titleMode = 'visible', titleIcon = null, headingSize = 'sm', align = 'left',
    description = '', descriptionMode = 'visible', descriptionIcon = null,
    // T2250: the work list's project grouping + its default operation; round 2: the counters (which, in what order, where) and the tiles on top.
    projectFieldId = '', workOperation = '', counters: countersCfg = null, tilesHideZero = true, allTabLabel = '',
    // T2271: the status tab the view opens on, the setup's words for the tabs, and the person-field name prefix.
    defaultStatus = 'start', statusLabels = null, personPrefix = '', personLabels = null,
    // T2250 round 6: rows the counting skips, order states that mean done / do not count, and how a Simple line of a group reads.
    skipRowsWhere = null, skipLabel = '', skipMode = 'grey', orderDoneStates = EMPTY_LIST, orderIgnoreStates = EMPTY_LIST,
    simpleRows: simpleRowsCfg = 'group', groupText = '', elementWord = '', elementsWord = '', groupIcon = '',   // R5: countersPlace / tilesSort are no longer read (the bar replaced the tiles)
  } = config;
  const pageId = useContext(PageIdContext);
  const wid = actionWidgetId || widgetId;
  const { lastEvent } = usePageSSE(pageId, tableId ? [tableId] : []);
  const [schema, setSchema] = useState([]);
  const [rows, setRows] = useState(null);
  const [err, setErr] = useState(null);
  const [expanded, setExpanded] = useState(null);   // null = untouched -> derived from startDepth
  const rootRef = useRef(null);
  const scrollRef = useRef(null);
  // Round 2: Simple / Advanced. The designer's default decides; the viewer's own choice
  // is remembered per widget in this browser and holds only while the default it was
  // made against is still the default (the Tree's {v, base} rule for the row height).
  const baseView = VIEW_VALUES.has(defaultView) ? defaultView : 'simple';
  const { user: viewer } = useAuth() || {};
  const VIEW_KEY = ptUserKey('edablo_pt_view_', wid, viewer);   // T2271 round 2: per user
  const [userView, setUserView] = useState(null);
  useEffect(() => {
    const st = ptRead(VIEW_KEY, 'edablo_pt_view_', wid);
    setUserView(st && typeof st === 'object' && st.base === baseView && VIEW_VALUES.has(st.v) ? st.v : null);
  }, [VIEW_KEY, wid, baseView]);
  const view = userView ?? baseView;
  const pickView = (v) => { setUserView(v); if (VIEW_KEY) writeJSON(VIEW_KEY, { v, base: baseView }); };
  const [openOps, setOpenOps] = useState(() => new Set());   // simple view: operations whose assemblies are shown
  const toggleOp = useCallback((k) => setOpenOps(prev => { const b = new Set(prev); if (b.has(k)) b.delete(k); else b.add(k); return b; }), []);
  const [full, setFull] = useState(false);                   // the whole page instead of the card section
  const [rowsOf, setRowsOf] = useState(null);                // the list behind a count: { anchor, title, items: [{id, label, done, file}] }

  const schemaMap = useMemo(() => Object.fromEntries((schema || []).map(f => [f.id, f])), [schema]);
  const parentF = schemaMap[parentFieldId] || null;
  const typeF = schemaMap[typeFieldId] || null;
  const labelF = schemaMap[labelFieldId] || schema.find(f => f.primary) || null;
  const label2F = schemaMap[label2FieldId] || null;   // a second part of the name (number + name on a BOM)
  const labelFbF = schemaMap[labelFallbackFieldId] || null;   // round 3: stands in when the second part is empty
  const labelLeadF = schemaMap[labelLeadFieldId] || null;     // T2250 round 2: a field in FRONT of the name (e.g. the project code)
  const thumbF = schemaMap[thumbFieldId] || null;             // round 3: the assembly's picture
  const projectF = schemaMap[projectFieldId] || null;         // T2250: the project code (By operation groups the list by it)
  // Operations whose fields this viewer's schema carries (a role-masked column drops the operation, not the widget).
  const ops = useMemo(() => {
    const live = (Array.isArray(operations) ? operations : []).filter(o => o && schemaMap[o.fieldId]);
    const stages = operationStages(live);
    return live.map((o, i) => ({
      key: String(o.id || o.fieldId), label: o.label || schemaMap[o.fieldId].title, stage: stages[i], color: operationColor(o),
      icon: operationIcon({ icon: o.icon, label: o.label || schemaMap[o.fieldId].title }), marker: markerOf(config.opMarker),   // T2250 round 4: 'icon' (default) | 'color' | 'iconColor'
      fieldTitle: schemaMap[o.fieldId].title, statusTitle: schemaMap[o.statusFieldId]?.title || null,
      ...orderInfoOf(o, schema, schemaMap, config.orderWords),
      ...lineInfoOf(o, schema, schemaMap, config.orderWords),
      // T2271: the operation's PERSON field -- the setup's pick, else "<prefix><operation>" by name.
      personTitle: (schemaMap[o.personFieldId] || schemaMap[personFieldByName(schema, schemaMap[o.fieldId].title, personPrefix)] || schemaMap[personFieldByName(schema, o.label, personPrefix)] || null)?.title || null,
      personId: (schemaMap[o.personFieldId] || schemaMap[personFieldByName(schema, schemaMap[o.fieldId].title, personPrefix)] || schemaMap[personFieldByName(schema, o.label, personPrefix)] || null)?.id || null,
    }));
  }, [operations, schema, schemaMap, config.opMarker, config.orderWords, personPrefix]);
  const opByKey = useMemo(() => new Map(ops.map(o => [o.key, o])), [ops]);

  const setupIssue = !tableId ? tc('prodTree.setup.table')
    : !schema.length ? null
    : !parentF ? tc('prodTree.setup.parent')
    : !ops.length ? tc('prodTree.setup.ops')
    : null;
  const devWhere = useMemo(() => andWhereStrings([toWhereString(filters || null), extraFilters]), [filters, extraFilters]);
  // T2250: curated user filters (the Status projektu dropdown) -- applied client-side, see useProdTreeUserFilters.
  const { userFilterFieldIds, visibleRows, filterBarProps } = useProdTreeUserFilters({ config, widgetId, actionWidgetId, pageId, tableId, onTypeConfigChange, rows, schema, schemaMap });
  // The order-state columns are known only once the schema is in (they may be found by
  // name), so the list grows by them after the first load and the rows are fetched again
  // WITH them -- a column left out is silently never asked for (KL-684).
  const wantFieldIds = useMemo(() => [parentFieldId, typeFieldId, labelLeadFieldId, labelFieldId, label2FieldId, labelFallbackFieldId, thumbFieldId, projectFieldId,
    ...(Array.isArray(operations) ? operations : []).flatMap(o => [o?.fieldId, o?.statusFieldId]), ...ops.flatMap(o => [...(o.extraIds || []), ...(o.lineIds || []), o.personId]),
    ...userFilterFieldIds, ...conditionFieldIds(skipRowsWhere)].filter(Boolean),
  [parentFieldId, typeFieldId, labelLeadFieldId, labelFieldId, label2FieldId, labelFallbackFieldId, thumbFieldId, projectFieldId, operations, ops, userFilterFieldIds, skipRowsWhere]);
  useSchemaThenRows({ tableId, pageId, wid, wantFieldIds, where: devWhere, lastEvent, setSchema, setRows, setErr, scopeRowIds });

  const rowLabel = useCallback(r => assemblyLabel(labelF ? cellText(r[labelF.title]) : '', label2F ? cellText(r[label2F.title]) : '', labelFbF ? cellText(r[labelFbF.title]) : '', labelLeadF ? cellText(r[labelLeadF.title]) : '') || ('#' + rid(r)), [labelF, label2F, labelFbF, labelLeadF]);
  const rowsById = useMemo(() => new Map((visibleRows || []).map(r => [String(rid(r)), r])), [visibleRows]);
  const thumbOf = useMemo(() => (thumbF ? (gid => firstAttachment(rowsById.get(String(gid))?.[thumbF.title])) : null), [thumbF, rowsById]);

  // Round 4: a click opens the BOM record -- in the layout picked in THIS widget's setup
  // ("Open records with", typeConfig.recordLayoutId) and in no other. The maintainer's decision
  // of 2026-11-20 (T2243 Q10), restating T1410 / T927: NEVER a default. A fallback to
  // the table's pin / default layout shipped for one build (0e0d994c4) and was withdrawn.
  // With nothing picked the names and rows are plain text -- no affordance that would
  // lead to "no layout selected" (T1464); the setup says so next to the picker.
  const openLayoutId = config.recordLayoutId || null;
  const openRec = useOpenRecord();
  const onOpen = useMemo(() => (!tableId || !openLayoutId) ? null : (rowId) => {
    setRowsOf(null); setFull(false);   // the record card opens UNDER the full page and beside the list -- get both out of the way
    openRec({ tableId, rowId, pageId, widgetId: wid, layoutId: openLayoutId });
  }, [tableId, openLayoutId, openRec, pageId, wid]);
  const tree = useMemo(() => {
    if (!visibleRows || !parentF || !ops.length) return null;
    const want = String(assemblyValue || '').trim().toLowerCase();
    // Round 6: "Skip rows where" (a condition like a widget filter; a field this viewer cannot
    // see drops its leaf, never reads false) and the two order-status lists (orderGate).
    const skipLeaf = c => ((c?.field && !schemaMap[c.field]) ? null : undefined);
    const skipRow = skipRowsWhere && skipRowsWhere.conditions?.length ? (r => evalNode(skipRowsWhere, r, schemaMap, { leafOverride: skipLeaf }) === true) : null;
    const gateOn = (orderDoneStates?.length || orderIgnoreStates?.length) > 0;
    const statusList = v => (Array.isArray(v) ? v.map(cellName) : cellName(v));
    return buildProdTree(visibleRows, {
      skipRow,
      // T2272: 'hide' = a skipped assembly is no card, its children move up a level ('grey' = default).
      skipHide: skipMode === 'hide',
      idOf: rid,
      parentsOf: r => { const v = r[parentF.title]; return (Array.isArray(v) ? v : v == null ? [] : [v]).map(x => (x && typeof x === 'object' ? x.id : x)).filter(x => x != null); },
      isAssembly: (typeF && want) ? (r => cellName(r[typeF.title]).trim().toLowerCase() === want) : null,
      labelOf: rowLabel,
      ops: ops.map(o => ({ key: o.key, stage: o.stage, order: o.order, sent: o.sentTitle ? (r => cellPresent(r[o.sentTitle])) : null,
        // Round 8: the outgoing order's status decides (a lookup can hold several orders -> several values).
        orderState: o.orderStatusTitle ? (r => { const v = r[o.orderStatusTitle]; return orderStateOf(Array.isArray(v) ? v.map(cellName) : cellName(v), orderStates); }) : null,
        present: (gateOn && o.order && o.orderStatusTitle)
          ? (r => cellPresent(r[o.fieldTitle]) && orderGate(statusList(r[o.orderStatusTitle]), orderDoneStates, orderIgnoreStates) !== 'ignore')
          : (r => cellPresent(r[o.fieldTitle])),
        done: (gateOn && o.order && o.orderStatusTitle)
          ? (r => (!!o.statusTitle && cellDone(r[o.statusTitle], doneValue)) || orderGate(statusList(r[o.orderStatusTitle]), orderDoneStates, orderIgnoreStates) === 'done')
          : (r => !!o.statusTitle && cellDone(r[o.statusTitle], doneValue)) })),
    });
  }, [visibleRows, parentF, typeF, rowLabel, ops, assemblyValue, doneValue, orderStates, skipRowsWhere, skipMode, schemaMap, orderDoneStates, orderIgnoreStates]);

  const openSet = useMemo(() => expanded || (tree ? openToDepth(tree, Math.max(0, Number(startDepth) || 0)) : new Set()), [expanded, tree, startDepth]);
  const justOpened = useRef(null);   // round 7: the branch to bring into view once it has been drawn
  const toggle = useCallback((id) => {
    justOpened.current = openSet.has(id) ? null : id;
    setExpanded(prev => { const b = new Set(prev ?? openSet); if (b.has(id)) b.delete(id); else b.add(id); return b; });
  }, [openSet]);
  const setAll = (open) => setExpanded(open && tree ? new Set([...tree.groups.values()].filter(g => g.id && g.children.length).map(g => g.id)) : new Set());
  // T2271: the STATUS TAB replaced "Only what can start" (round 7) -- one choice for every view.
  const [status, setStatus] = useStatusTab(wid, defaultStatus);
  const { pick, setPick, reach } = usePickedOperation({ wid, workOperation, opByKey, tree, setOpenOps });   // R5.2: one pick for every view
  const { who, setWho, keep, people, nameOf, meKnown, hasPersonOps, namesOf } = usePersonFilter({ wid, ops, rowsById, tableId });
  const { pass, statusCount, passGroups } = useTreeFilter({ tree, status, pick, keep });
  const alive = useCallback(gid => (!passGroups || passGroups.has(gid)) && (!reach || reach.has(gid)), [passGroups, reach]);
  const kidsOf = useCallback((g) => g.children.filter(alive).sort((a, b) => collatorCompare(String(tree.groups.get(a).label), String(tree.groups.get(b).label))), [tree, alive]);
  const canvasRef = useRef(null);   // round 7: the tree itself -- zoomed by "Fit to width", searched for the branch just opened

  const { waitsText, waitsBare, waitReasonOf, tipOf } = useProdTreeWords({ tree, rowsById, labelF, rowLabel, opByKey });

  const looseLabel = tc('prodTree.loose');
  const groupLabel = useCallback(gid => (gid && tree ? tree.groups.get(gid)?.label || '' : looseLabel), [tree, looseLabel]);
  const { counts, shownCounters } = useProdTreeCounters({ tree, opByKey, rowsById, countersCfg, keep });

  // A click on an operation lists the rows behind its count, finished or not -- from
  // the rows this widget already holds, so it costs no request. (The chart's drill
  // panel was tried first: it always draws a chart header and needs its own column
  // setup, neither of which means anything for "which 2 of these 5 are not done".)
  const itemsOf = useElementItems({ rowsById, opByKey, rowLabel, thumbOf, tree, waitsText, doneValue });   // round 6: the elements behind a node
  const onNode = useMemo(() => (!clickToRecords || !visibleRows) ? null : (g, n, el) => {
    const op = opByKey.get(n.op);
    setRowsOf({ anchor: el, op: n.op, title: (g.id ? groupLabel(g.id) + ' · ' : '') + (op ? op.label : '') + ' — ' + tc('prodTree.ofTotal', { done: n.done, total: n.total }), items: itemsOf(n) });
  }, [clickToRecords, visibleRows, opByKey, groupLabel, itemsOf, tc]);
  // T2271: the person dropdown -- everyone, me, nobody, then everyone assigned somewhere in these rows.

  // R6.1: how the Simple view's opened lines read -- groups (default) that open in place, or the elements themselves.
  const simpleRs = useSimpleRows({ simpleRows: simpleRowsCfg, groupText, elementWord, elementsWord, groupIcon, itemsOf });
  const { openNodes, mode: simpleMode } = simpleRs;
  const opRows = useMemo(() => (tree ? sortOpRowNodes(tree, operationRows(tree, ops.map(o => o.key)).filter(r => (!pick || r.op === pick) && r.nodes.some(nid => nodePasses(tree.nodes.get(nid), pass))), groupLabel) : EMPTY_LIST), [tree, ops, pass, pick, groupLabel]);
  const roots = useMemo(() => (tree ? tree.roots.filter(alive) : EMPTY_LIST), [tree, alive]);
  const visibleCount = useMemo(() => {
    if (!tree) return 0; let n = 0;
    const walk = id => { n += 1; if (openSet.has(id)) kidsOf(tree.groups.get(id)).forEach(walk); };
    roots.forEach(walk); return n;
  }, [tree, openSet, roots, kidsOf]);
  const isOutline = layout === 'outline';
  const isSimple = view === 'simple';
  const isWork = view === 'work';
  const isTree = !isSimple && !isWork;   // the Advanced view: the only one that zooms
  const { fit, setFit, zoom } = useTreeViewport({ canvasRef, justOpened, expanded, isSimple: !isTree, isOutline, visibleCount, full, tree });
  const { closedProjects, setClosedProjects, toggleProject, work, workExtra, workPrint } = useWorkList({
    status, keep, workOp: pick, tree, isWork, projectF, rowsById, labelF, ops, opByKey, rowLabel, waitsText,
  });
  const { scrollCapPx, overflowY } = useHeightCap({
    config, onHeightChange, rootRef, scrollRef, contentKey: [visibleCount, layout, view, openOps.size, openNodes.size, simpleMode, status, who, zoom,
      pick, closedProjects.size, work ? work.items : 0].join(':'), ready: rows != null, defaultAuto: true,
    // R3.2 / R5.4: on a PAGE every view (Auto) fills the viewport and scrolls inside, so the bar stays on top; on a record card only By operation does (a card scrolls itself).
    fullBleed: fullBleed || ((isWork || scopeRowIds == null) && config.autoHeight !== false),
  });

  useProdTreePrint({ wid, tableId, tree, view, opRows, opByKey, openOps, openSet, kidsOf, roots, title, titleMode, workPrint, pick, rs: simpleRs, pass });

  const hasHeader = (titleMode !== 'off' && title) || (descriptionMode !== 'off' && description);
  const ctx = { tree, opByKey, openSet, toggle, onNode, kidsOf, thumbOf, onOpen, tipOf, pass, pick, looseLabel, skipLabel };
  useEscapeKey(() => setFull(false), full && !rowsOf);
  const expandAll = (open) => (isWork ? setClosedProjects(open || !work ? new Set() : new Set(work.projects.map(g => g.project)))
    : isSimple ? setOpenOps(open ? new Set(opRows.map(r => r.op)) : new Set()) : setAll(open));
  const viewOptions = VIEW_VALUES_LIST.map(value => ({ value, label: tc('prodTree.view.' + value) }));
  const icoBtn = 'rounded-lg border border-line h-7 w-7 shrink-0 flex items-center justify-center text-fg-2 hover:bg-surface-2 cursor-pointer';
  const bar = tree && tree.nodes.size > 0 && (
    <div data-toolbar className="flex flex-wrap items-center gap-x-2 gap-y-1 px-2.5 py-1.5 border-b border-line shrink-0 text-xs text-fg-2">
      <Network size={14} className="text-fg-faint shrink-0" />
      {isWork && work ? (
        <span data-pt-summary className="min-w-0 truncate">
          <span className={work.start ? 'font-semibold ' + READY_INK : ''}>{tc('prodTree.canStartNow', { count: work.start })}</span>
          {pick !== '' && <span className="text-fg-faint"> · {tc('prodTree.nWaiting', { count: work.waiting })}</span>}
        </span>
      ) : (
        <span data-pt-summary className="min-w-0 truncate">
          <span className={tree.summary.ready ? 'font-semibold ' + READY_INK : ''}>{tc('prodTree.canStartNow', { count: tree.summary.ready })}</span>
          <span className="text-fg-faint"> · {tc('prodTree.stepsDone', { done: tree.summary.done, total: tree.summary.nodes })}</span>
        </span>
      )}
      <span className="flex-1" />
      <span data-pt-viewtoggle className="shrink-0"><Segmented size="sm" ariaLabel={tc('chrome.view')} value={view} onChange={pickView} options={viewOptions} /></span>
      {isTree && (
        <button type="button" onClick={() => setFit(v => !v)} title={fit ? tc('chrome.actualSize') : tc('chrome.fitToWidth')} data-pt-fit aria-pressed={fit}
          className={icoBtn + (fit ? ' bg-surface-2' : '')}><ZoomOut size={14} /></button>
      )}
      <button type="button" onClick={() => expandAll(true)} title={tc('tree.expandAll')} className={icoBtn}><ChevronsUpDown size={14} /></button>
      <button type="button" onClick={() => expandAll(false)} title={tc('tree.collapseAll')} className={icoBtn}><ChevronsDownUp size={14} /></button>
      {full
        ? <button type="button" onClick={() => setFull(false)} title={tc('chrome.closeFullPage')} data-pt-full-close className={icoBtn}><X size={14} /></button>
        : <button type="button" onClick={() => setFull(true)} title={tc('chrome.fullPage')} data-pt-full-open className={icoBtn}><Maximize2 size={14} /></button>}
    </div>
  );
  // R3.1: in By operation the operation is picked on TABS (the tile row stays in Simple / Advanced).
  const opTabs = tree && tree.nodes.size > 0 && <OperationTabs ops={hasPersonOps && who !== PT_WHO_ALL ? ops.filter(o => o.personTitle) : ops} counts={counts} list={shownCounters} allLabel={allTabLabel} active={pick} onPick={setPick} hideDone={tilesHideZero !== false}
    onWarn={(k) => { setPick(k); setStatus('problem'); }} />;
  // T2271: the legend became clickable status tabs (counts = element x operation pairs for the picked operation + person).
  const statusTabs = tree && tree.nodes.size > 0 && <StatusTabs tabs={PT_STATUS_TABS} counts={statusCount} active={status} onPick={setStatus} labels={statusLabels} />;   // R5.1: ONE bar on every view; a tab filters the open view (R5.2)
  const toolbar = bar && <>{bar}{opTabs}{statusTabs}</>;
  const body = rows == null && !setupIssue && !err ? <ViewState>{tc('viewState.loading')}</ViewState>
    : !tree ? (setupIssue || err ? null : <ViewState>{tc('viewState.noRecords')}</ViewState>)
    : tree.nodes.size === 0 ? <ViewState className="py-6">{tc('prodTree.noOperationsYet')}</ViewState>
    : isWork ? (work && work.projects.length
      ? <WorkView work={work} tree={tree} opByKey={opByKey} rowOf={id => rowsById.get(String(id))} labelOf={(r, id) => (r ? rowLabel(r) : '#' + id)}
          thumbOf={thumbOf} onOpen={onOpen} waitsText={waitsText} waitsBare={waitsBare} extraOf={workExtra} showOp={pick === ''} closed={closedProjects} onToggleProject={toggleProject} namesOf={namesOf} />
      : <ViewState className="py-6">{tc('prodTree.nothingForFilter')}</ViewState>)
    : (passGroups && passGroups.size === 0) ? <ViewState className="py-6">{tc('prodTree.nothingForFilter')}</ViewState>
    : isSimple ? <SimpleView tree={tree} rowsList={opRows} opByKey={opByKey} openOps={openOps} onToggleOp={toggleOp} clickable={!!onNode} groupName={groupLabel} thumbOf={thumbOf} onOpen={onOpen} waitReasonOf={waitReasonOf} tipOf={tipOf} pass={pass} rs={simpleRs} namesOf={namesOf}
      />
    // Round 7: the canvas is exactly as wide as the tree (w-max) and starts at the left
    // edge, so a tree wider than its box scrolls BOTH ways and nothing is cut off on the left.
    : isOutline ? <div ref={canvasRef} data-pt-canvas className="px-2.5 py-1 w-max" style={{ zoom }}>{roots.map(r => <OutlineBranch key={r || 'loose'} gid={r} ctx={ctx} />)}</div>
    : <div ref={canvasRef} data-pt-canvas className="p-3 flex items-start gap-3 w-max" style={{ zoom }}>{roots.map(r => <ChartBranch key={r || 'loose'} gid={r} ctx={ctx} />)}</div>;
  const rowsPopover = rowsOf && (
    <SmartPortal anchor={rowsOf.anchor} onClose={() => setRowsOf(null)} placement="bottom-start">
      <MenuSurface data-pt-rows="1" style={{ maxHeight: ROWS_POPOVER_MAX_PX, overflowY: 'auto', minWidth: ROWS_POPOVER_MIN_PX }}>
        <MenuLabel>{rowsOf.title}</MenuLabel>
        {rowsOf.items.map(it => <ElementLine key={it.id} it={it} onOpen={onOpen} thumbOf={thumbOf} who={namesOf(it.id, rowsOf.op)} />)}
      </MenuSurface>
    </SmartPortal>
  );
  return (
    <div ref={rootRef} className="h-full w-full min-w-0 flex flex-col overflow-hidden bg-surface" data-prodtree="1">
      {(hasHeader || (viewNav && viewNav.canSwitch)) && (
        <div data-toolbar className="px-2.5 pt-2 shrink-0 flex items-start gap-2">
          <div className="min-w-0 flex-1">
            {hasHeader && (
              <WidgetHeader title={title} titleMode={titleMode} titleIcon={titleIcon}
                description={description} descriptionMode={descriptionMode} descriptionIcon={descriptionIcon}
                align={align} titleClassName={'font-semibold text-fg leading-tight whitespace-pre-wrap ' + (HEADING_SIZE[headingSize] ?? 'text-sm')} />
            )}
          </div>
          {viewNav && viewNav.canSwitch && (
            <ViewSwitcher currentView={viewNav.currentView} availableViews={viewNav.availableViews} switchView={viewNav.switchView} />
          )}
        </div>
      )}
      {/* T2271 round 2: the person filter sits in the TOP filter row, beside the designer's dropdowns. */}
      <WidgetUserFilterBar {...filterBarProps} dropdownExtra={hasPersonOps && tree && tree.nodes.size > 0
        ? <PersonFilterChip who={who} onPick={setWho} people={people} nameOf={nameOf} meKnown={meKnown} words={personLabels} /> : null} />
      <SetupIssueStrip issue={setupIssue} error={err} icon={AlertTriangle} /><IconSprite ops={ops} />
      {!full && toolbar}
      <div ref={scrollRef} className="flex-1 min-h-0 min-w-0 overflow-x-auto" style={{ overflowY, maxHeight: scrollCapPx ?? undefined }}>
        {!full && rowsPopover}
        {/* While the full page is open the card keeps its place (and its height) but shows a note, not a second copy. */}
        {full ? <ViewState className="py-6">{tc('prodTree.shownOnFullPage')}</ViewState> : body}
      </div>
      {full && portal(
        <div className="fixed inset-0 bg-backdrop" style={{ zIndex: Z.dialog }} onMouseDown={() => setFull(false)} data-pt-full="1">
          <div className="absolute inset-4 rounded-2xl bg-surface shadow-modal flex flex-col overflow-hidden" onMouseDown={e => e.stopPropagation()}>
            {title && <div className="px-3 pt-2.5 text-sm font-semibold text-fg truncate">{title}</div>}
            {toolbar}
            <div className="flex-1 min-h-0 overflow-auto">{rowsPopover}{body}</div>
          </div>
        </div>
      )}
    </div>
  );
}
