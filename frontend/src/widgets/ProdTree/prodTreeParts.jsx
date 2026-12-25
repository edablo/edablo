// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/ProdTree/prodTreeParts.jsx -- T2250: the small pieces every view of the
// production tree draws an element with: its picture, its name (a button that opens
// the record where a layout is picked) and its written status badge. Lifted out of
// index.jsx unchanged so the By-operation view (WorkView.jsx) draws an element with
// the SAME parts as the Simple and Advanced views instead of a second copy.
import { useState, useRef } from 'react';
import useEscapeKey from '../../hooks/useEscapeKey';
import { AlertTriangle, Play, Check, Clock, Truck, PackageCheck, LayoutList, UserRound, ChevronDown, RotateCcw } from 'lucide-react';
import SmartPortal from '../../components/SmartPortal';
import { MenuSurface, MenuItem, MenuSeparator } from '../../components/MenuPrimitives';
import { PT_PERSON_WORD_KEYS } from './prodTreeModel';
import { useTranslation } from 'react-i18next';
import { imageProxyUrl, attachmentThumbUrl } from '../../utils/attachmentThumb';
import { useFileLinks } from '../../hooks/useFileLinks';   // T2615
import useThumbGate from '../../utils/thumbGate';
import SvgIcon from '../../components/IconPicker/SvgIcon';
import { isPictureFile } from '../../utils/pictureFile';   // T2536

// T2250 round 4: how an operation is MARKED wherever it is named -- the coloured stripe of
// T2243 ('color'), its icon in neutral ink ('icon', the default: no coloured pallets on the
// hall yet) or its icon in its colour ('iconColor'). `op.marker` / `op.icon` / `op.color`
// are resolved once in index.jsx (ops), so every view draws the same mark from one place.
export function OpMark({ op, size = 14, stripe = 'h-4' }) {
  if (!op) return null;
  if (op.marker === 'color') return <span data-pt-mark-op="color" className={'w-1.5 rounded-full shrink-0 ' + stripe} style={{ background: op.color }} />;
  return (
    <SvgIcon id={op.icon} size={size} data-pt-mark-op={op.marker} data-pt-mark-icon={op.icon}
      className={'shrink-0 inline-flex ' + (op.marker === 'iconColor' ? '' : 'text-fg-muted')}
      style={op.marker === 'iconColor' ? { color: op.color } : undefined} />
  );
}

// The hidden set of the operations' icons: paper reads each icon's drawing from here
// (IconPicker/iconNode.js) even when the operation is not on screen at print time.
export function IconSprite({ ops }) {
  if (!ops.some(o => o.marker !== 'color')) return null;
  return <span hidden aria-hidden="true" data-pt-icon-sprite>{[...new Set(ops.map(o => o.icon))].map(id => <SvgIcon key={id} id={id} size={24} data-pt-mark-icon={id} />)}</span>;
}

export const THUMB_PX = 36;               // round 3: the assembly's picture next to its name
export const ROW_THUMB_PX = 28;           // round 4: the same picture on a row of the list behind a count
const THUMB_PREVIEW_PX = 320;             // ...and the larger one on hover / click
const BADGE_MAX_PX = 320;                 // round 7: wide enough for "waits for: Wiercenie i gwintowanie (1.2.1)" uncut
export const READY_FRAME = 'border-2 border-dashed border-accent bg-accent-tint/10 text-fg';
export const READY_INK = 'text-accent';

// Round 3 (the maintainer: "nie wiem, co to jest 1.4, 1.5"): a small picture of the assembly.
// The same thumbnail path the cards use -- /api/thumbnail for a small box, admitted
// through the shared gate so a tree of forty cards does not fire forty requests at
// once. Hover shows the larger picture. Round 4: the picture is NOT a control of its
// own any more -- a click on it is a click on the name it stands next to (open the
// record), so the pinned preview is gone; hover is the preview. No file -> nothing
// at all; `spacer` only keeps a column of lines aligned. `px` = the box size.
export function AssemblyThumb({ file, spacer = false, px = THUMB_PX }) {
  useFileLinks();   // T2615
  const isImage = isPictureFile(file);
  const small = file ? (isImage ? imageProxyUrl(file, px) : attachmentThumbUrl(file)) : null;
  const big = file ? (isImage ? imageProxyUrl(file, THUMB_PREVIEW_PX) : small) : null;
  // The gate returns [ready, onSettled]; the slot it hands out comes back only through
  // onSettled, so it must be wired to BOTH onLoad and onError -- otherwise six tree
  // pictures hold all six slots and every other thumbnail on the page waits forever.
  const [ready, onSettled] = useThumbGate(small);
  const ref = useRef(null);
  const [show, setShow] = useState(false);
  const [broken, setBroken] = useState(false);
  if (!small || broken) return spacer ? <span className="shrink-0" style={{ width: px }} /> : null;
  return (
    <>
      <span ref={ref} data-pt-thumb="1" onMouseEnter={() => setShow(true)} onMouseLeave={() => setShow(false)}
        className="shrink-0 rounded-lg border border-line bg-surface overflow-hidden flex items-center justify-center"
        style={{ width: px, height: px }}>
        {ready && <img src={small} alt="" decoding="async" className="w-full h-full object-contain dark:brightness-90"
          onLoad={onSettled} onError={() => { onSettled(); setBroken(true); }} />}
      </span>
      {show && (
        <SmartPortal anchor={ref} onClose={() => setShow(false)} placement="right-start">
          <MenuSurface data-pt-thumb-preview="1" style={{ padding: 4, pointerEvents: 'none' }}>
            <img src={big} alt="" className="block object-contain dark:brightness-90" style={{ maxWidth: THUMB_PREVIEW_PX, maxHeight: THUMB_PREVIEW_PX }} />
          </MenuSurface>
        </SmartPortal>
      )}
    </>
  );
}

// Round 4: the NAME (with its picture) of an assembly. Where records can be opened it
// is a button of its own -- separate from the chevron, which alone expands.
export function AssemblyName({ id, label, file, hasThumbs, onOpen, clamp = false, spacer = false, className = '' }) {
  const { t } = useTranslation('common');
  const inner = (
    <>
      {hasThumbs && <AssemblyThumb file={file} spacer={spacer} />}
      <span className={clamp ? 'min-w-0 line-clamp-2 break-words leading-tight' : 'truncate'} data-pt-group-label title={label}>{label}</span>
    </>
  );
  const cls = 'flex items-center gap-1 min-w-0 text-left ' + className;
  if (!onOpen || !id) return <span className={cls}>{inner}</span>;
  return (
    <button type="button" data-tap data-pt-open={id} onClick={() => onOpen(id)} title={t('tree.openRecord')}
      className={cls + ' cursor-pointer rounded-lg hover:bg-surface-2 hover:underline'}>{inner}</button>
  );
}

// Round 5 (the maintainer could not tell a red hollow circle from a green one): the status is
// WRITTEN, on a tinted badge with its own icon -- never colour alone. Same words as the
// Simple view. `done` is deliberately the quiet one; what still needs work stands out.
// `ready` is dark ink on the tint (coloured text on it is too thin for 11 px); the
// colour lives in the tint, the dashed border and the icon. delivered / ordered / not
// ordered = the rows of an ORDER operation: neutral statements, never a call to act.
// T2323: the word of each kind is i18n (common prodTree.badge.<kind>, badgeWord below).
export const BADGE = {
  done:     { Icon: Check,         cls: 'bg-surface-2 text-fg-muted border-transparent' },
  ready:    { Icon: Play,          cls: 'bg-accent-tint/10 text-fg border-accent border-dashed font-semibold', iconCls: READY_INK },
  delivered: { Icon: Check,        cls: 'bg-surface-2 text-fg-muted border-transparent' },
  ordered:  { Icon: Truck,         cls: 'bg-surface text-fg border-line-2 font-medium' },
  completed: { Icon: Truck,        cls: 'bg-surface text-fg border-line-2 font-medium' },
  check:    { Icon: PackageCheck,  cls: 'bg-surface text-fg border-line-2 font-semibold' },
  problem:  { Icon: AlertTriangle, cls: 'bg-danger-bg text-fg border-danger font-semibold', iconCls: 'text-danger' },
  notordered: { Icon: Clock,       cls: 'bg-surface text-fg-2 border-line-2 font-medium' },
  waiting:  { Icon: Clock,         cls: 'bg-surface text-fg-2 border-line-2 font-medium' },
};
/** The written word of a badge kind (an unknown kind reads as waiting, like the badge). */
export const badgeWord = (t, kind) => t('prodTree.badge.' + (BADGE[kind] ? kind : 'waiting'));
/** T2323: the words of an order's parts (prodTreeModel.orderWords' `say`). */
export const orderSay = t => (kind, count) => t('prodTree.order.' + kind, { count });
// Round 6: `text` replaces the bare word where there is a REASON to give -- a waiting
// row says "waits for: <operation>", never just "waiting".
export function StatusBadge({ kind, text = '' }) {
  const { t } = useTranslation('common');
  const b = BADGE[kind] || BADGE.waiting;
  const say = text || badgeWord(t, kind);
  return (
    <span data-pt-badge={BADGE[kind] ? kind : 'waiting'} title={say} style={{ maxWidth: BADGE_MAX_PX }}
      className={'shrink-0 inline-flex items-center gap-1 rounded-lg border px-1.5 h-5 text-2xs leading-none whitespace-nowrap ' + b.cls}>
      <b.Icon size={12} className={'shrink-0 ' + (b.iconCls || '')} /><span className="min-w-0 truncate">{say}</span>
    </span>
  );
}

// Sticky (R3.2 / R5.4): the strip sits ABOVE the widget's scroll area and an Auto widget on a
// page fills the viewport with the view scrolling inside (index.jsx, useHeightCap fullBleed) --
// a CSS sticky bar could not outlive the widget's overflow-hidden box once the PAGE scrolled.
// T2250 round 5 (the maintainer, variant A): ONE bar on top of EVERY view -- "Everything" plus one tab
// per operation in the order of work. Two lines per tab: the operation (its marker + name)
// and its counters. The setup's Counters list says which, in what order, with what icon and
// label (the label is the tooltip; the maintainer's addendum: any company, so no wording is fixed
// here -- the defaults live in prodTreeModel PT_COUNTERS). Can start / waiting are written
// even at zero (a fixed column reads faster); in order and ticked too early only when > 0.
// An order never "can start" (Q4), so its tab has no start counter; its main number
// (data-pt-optab-count) is what still waits for it. The strip WRAPS (no sideways scroll --
// the phone comes first). `hideDone` drops an operation with nothing left to do, never the
// open one. `allLabel` = the first tab's name (setup; default "Everything").
const ALWAYS = new Set(['start', 'waiting', 'done', 'pct']);
function counterValue(key, c) {
  if (!c) return 0;
  return key === 'done' ? c.done + '/' + c.total : key === 'pct' ? c.pct + '%' : c[key] || 0;
}
function TabCounters({ c, list, order, main }) {
  const { t } = useTranslation('common');
  const parts = list.filter(k => !(order && k.key === 'start'))
    .map(k => ({ k, n: counterValue(k.key, c) }))
    .filter(x => ALWAYS.has(x.k.key) || x.n > 0);
  if (!parts.length) return null;
  return (
    <span data-pt-optab-counters className="flex flex-wrap items-center gap-x-2 text-2xs tabular-nums leading-none">
      {parts.map(({ k, n }) => {
        const ink = k.key === 'start' ? (n > 0 ? 'text-success font-semibold' : 'text-fg-faint')
          : k.key === 'check' ? 'text-warn font-semibold' : (n === 0 ? 'text-fg-faint' : 'text-fg-2');
        return (
          <span key={k.key} data-pt-optab-counter={k.key} {...(k.key === main ? { 'data-pt-optab-count': n } : {})}
            title={k.label + ': ' + n + (k.key === 'check' && n > 0 ? ' — ' + t('prodTree.counterListHint') : '')} className={'inline-flex items-center gap-0.5 ' + ink + (k.key === 'check' && n > 0 ? ' underline decoration-dotted' : '')}>
            <SvgIcon id={k.icon} size={12} className="shrink-0 inline-flex" />{n}
          </span>
        );
      })}
    </span>
  );
}
// T2271: `onWarn(key)` -- a click on the warning counter (ticked too early) of a tab picks that
// operation AND the "problem" status tab, so the element behind the triangle is listed.
export function OperationTabs({ ops, counts, list, allLabel = '', active = '', onPick, hideDone = true, onWarn = null }) {
  const { t } = useTranslation('common');
  const shop = ops.filter(o => !o.order);
  const sum = k => shop.reduce((n, o) => n + (counts?.get(o.key)?.[k] || 0), 0);
  const all = { start: sum('start'), waiting: sum('waiting'), inOrder: sum('inOrder'), check: sum('check'), done: sum('done'), total: sum('total') };
  all.pct = all.total ? Math.round((all.done / all.total) * 100) : 0;
  const tabs = ops.map(o => ({ o, c: counts?.get(o.key) || null }))
    .filter(({ o, c }) => !hideDone || o.key === active || (c && c.start + c.waiting > 0));
  const tab = (key, label, op, c, order) => {
    const on = active === key;
    const tip = label + (c ? ' — ' + list.filter(k => !(order && k.key === 'start')).map(k => k.label + ' ' + counterValue(k.key, c)).join(' · ') : '');
    return (
      <button key={key || 'all'} type="button" role="tab" aria-selected={on} data-tap data-pt-optab={key || 'all'} title={tip}
        onClick={(e) => { if (onWarn && e.target.closest && e.target.closest('[data-pt-optab-counter="check"]')) onWarn(key); else onPick(key); }}
        className={'flex flex-col items-start gap-1 px-2.5 pt-1.5 pb-1 min-h-11 text-xs font-medium border-b-2 text-left cursor-pointer '
          + (on ? 'border-accent' : 'border-transparent hover:border-line')}>
        <span className={'flex items-center gap-1.5 whitespace-nowrap ' + (on ? 'text-accent' : 'text-fg-2')}>{op && <OpMark op={op} size={14} stripe="h-3.5" />}{label}</span>
        <TabCounters c={c} list={list} order={order} main={order ? 'waiting' : 'start'} />
      </button>
    );
  };
  return (
    <div data-toolbar data-pt-optabs="1" role="tablist" aria-label={t('prodTree.operationAria')} className="flex flex-wrap items-end px-1 border-b border-line bg-surface shrink-0">
      {tab('', allLabel || t('prodTree.everything'), null, all, false)}
      {tabs.map(({ o, c }) => tab(o.key, o.label, o, c, !!o.order))}
    </div>
  );
}

// T2271 (the maintainer 2026-11-23): the legend was passive -- it is now the STATUS TABS, drawn with
// the same framed marks the chips use (so the tab still explains what a frame means) plus the
// number of element x operation pairs in that state for the chosen operation and person.
// `labels` = the setup's own words per key (typeConfig.statusLabels), defaults in the model.
const STATUS_MARK = {
  all:     { cls: 'border border-line bg-surface text-fg-faint', Icon: LayoutList },
  start:   { cls: 'border-2 border-dashed border-accent bg-accent-tint/10 ' + READY_INK, Icon: Play },
  waiting: { cls: 'border border-line bg-surface text-fg-faint', Icon: Clock },
  ordered: { cls: 'border border-line bg-surface text-fg-faint', Icon: Truck },
  check:   { cls: 'border border-line bg-surface text-fg-faint', Icon: PackageCheck },
  problem: { cls: 'border border-danger bg-danger-bg text-danger', Icon: AlertTriangle },
  done:    { cls: 'border border-line opacity-60 text-fg-faint', Icon: Check },
};
export function StatusTabs({ tabs, counts, active, onPick, labels = null }) {
  const { t: tr } = useTranslation('common');
  return (
    <div data-toolbar data-pt-statustabs="1" role="tablist" aria-label={tr('prodTree.statusAria')} className="flex flex-wrap items-center gap-1 px-2 py-1 border-b border-line shrink-0 text-2xs">
      {tabs.map(t => {
        const m = STATUS_MARK[t.key] || STATUS_MARK.all; const on = active === t.key;
        const n = counts ? counts[t.key] || 0 : 0;
        const label = (labels && typeof labels[t.key] === 'string' && labels[t.key].trim()) || tr('prodTree.tab.' + t.key);   // T2323: the designer's words win, the default is translated
        return (
          <button key={t.key} type="button" role="tab" aria-selected={on} data-tap data-pt-status-tab={t.key} data-pt-status-count={n} onClick={() => onPick(t.key)}
            title={label + ': ' + n + (t.key === 'problem' ? ' (' + tr('prodTree.tabProblemHint') + ')' : '')}
            className={'inline-flex items-center gap-1 rounded-lg h-7 px-1.5 whitespace-nowrap cursor-pointer border '
              + (on ? 'border-accent bg-accent-bg text-fg font-semibold' : 'border-transparent text-fg-2 hover:bg-surface-2') + (n === 0 && !on ? ' opacity-60' : '')}>
            <span className={'inline-flex items-center justify-center w-6 h-4 rounded-lg ' + m.cls}><m.Icon size={12} /></span>
            {label}<span className="tabular-nums text-fg-muted">{n}</span>
          </button>
        );
      })}
    </div>
  );
}

// T2271: who an in-house operation is assigned to, on a row -- small, beside the contractor.
export function PersonChip({ names }) {
  if (!names) return null;
  return (
    <span data-pt-person title={names} className="shrink-0 inline-flex items-center gap-0.5 rounded-lg border border-line px-1 h-5 text-2xs text-fg-2 max-w-40 min-w-0">
      <UserRound size={12} className="shrink-0 text-fg-muted" /><span className="truncate">{names}</span>
    </span>
  );
}

// T2271 round 2: the PERSON filter as a chip in the widget's top filter row, beside the
// designer's dropdowns ("Status projektu") and drawn like them (UserDropdownBar's pill: grey
// at rest, accent while it filters, a reset arrow). Options: Me, the people A-Z, Unassigned;
// nothing picked = everyone. The words are the setup's (personLabels), translated defaults otherwise.
export function PersonFilterChip({ who, onPick, people, nameOf, meKnown, words = null }) {
  const { t } = useTranslation('common');
  const [open, setOpen] = useState(false);
  const btn = useRef(null);
  useEscapeKey(() => setOpen(false), open);
  const w = {};   // T2323: the setup's words (personLabels) win; the defaults are translated
  for (const k of PT_PERSON_WORD_KEYS) w[k] = (words && typeof words[k] === 'string' && words[k].trim()) ? words[k].trim() : t('prodTree.person.' + k);
  const on = who && who !== 'all';
  const picked = !on ? '' : who === 'me' ? w.me : who === 'none' ? w.none : nameOf(who);
  const meBad = who === 'me' && !meKnown;
  const pick = (v) => { onPick(v); setOpen(false); };
  return (
    <span className="relative shrink-0" data-pt-person-filter="1" data-pt-person-who={on ? who : ''}>
      <button ref={btn} type="button" onClick={() => setOpen(o => !o)}
        title={meBad ? t('prodTree.person.meMissing') : w.filter + (picked ? ': ' + picked : '')}
        className={'flex items-center gap-1 px-2.5 py-1 text-xs rounded-lg border transition-colors '
          + (meBad ? 'border-danger text-danger' : on ? 'border-accent/60 bg-accent-bg text-accent-strong' : 'border-line text-fg-2 hover:border-line-2 hover:bg-canvas')}>
        <UserRound size={12} className="shrink-0" />
        <span className="max-w-[260px] truncate">{w.filter + (picked ? ': ' + picked : '')}</span>
        <ChevronDown size={12} className={open ? 'rotate-180 transition-transform' : 'transition-transform'} />
        {on && (
          <span onClick={(e) => { e.stopPropagation(); onPick('all'); }} title={t('prodTree.person.reset')} data-pt-person-reset
            className="shrink-0 flex items-center text-fg-faint hover:text-accent" style={{ lineHeight: 0 }}>
            <RotateCcw size={12} />
          </span>
        )}
      </button>
      {open && (
        <SmartPortal anchor={btn} placement="bottom-start" onClose={() => setOpen(false)}>
          <MenuSurface data-pt-person-menu="1" style={{ minWidth: 220, maxHeight: 360, overflowY: 'auto' }}>
            <MenuItem data-pt-person-opt="me" active={who === 'me'} onClick={() => pick('me')}
              description={meKnown ? null : t('prodTree.person.meMissingShort')}>{w.me}</MenuItem>
            <MenuSeparator />
            {people.map(p => <MenuItem key={p.id} data-pt-person-opt={p.id} active={who === p.id} onClick={() => pick(p.id)}>{p.name}</MenuItem>)}
            {people.length > 0 && <MenuSeparator />}
            <MenuItem data-pt-person-opt="none" active={who === 'none'} onClick={() => pick('none')}>{w.none}</MenuItem>
          </MenuSurface>
        </SmartPortal>
      )}
    </span>
  );
}
