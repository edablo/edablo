// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/ProdTree/WorkView.jsx -- T2250: the production tree's third view, "By operation"
// ("Co moge robic"). A worker who does ONE operation today picks it and sees, for every
// project in scope, each element that still needs it: "can start" first, then what each
// of the rest waits for. With no operation picked it is "what can start now" over every
// shop operation. The list itself comes from prodTreeModel.workList -- the same tree,
// the same rowBlockers, the same order as the Simple and Advanced views; this file only
// draws it, with the same parts (prodTreeParts.jsx).
//
// A line: picture + number/name (opens the record where a layout is picked) | the
// operation (only when the filter is blank: then a line says WHICH step can start) |
// the operation's contractor (the operation's own link field) | its order number and
// status when the row has them | the badge. The data-quality hint (an assembly's first
// step ticked while parts below are not done) is a small warning icon with a tooltip;
// it blocks nothing.
import { ChevronRight, ChevronDown, AlertTriangle } from 'lucide-react';
import { AssemblyName, StatusBadge, OpMark, PersonChip } from './prodTreeParts';
import { ptNodeId } from './prodTreeModel';
import { useTranslation } from 'react-i18next';

// What an order line says (round 8 states of the node the row sits in).
const ORDER_KIND = { problem: 'problem', check: 'check', completed: 'completed', ordered: 'ordered', none: 'notordered' };

export default function WorkView({ work, tree, opByKey, rowOf, labelOf, thumbOf, onOpen, waitsText, waitsBare, extraOf, showOp, closed, onToggleProject, namesOf = null }) {
  const { t } = useTranslation('common');
  // "waits for: Spawanie -> Ciecie na wymiar (1.4.1.1)": the element's own blocker and,
  // when that one cannot start either, what IT waits for. "(can start)" when it can.
  // T2323: the chained part comes bare (waitsBare) -- no translated prefix is cut off a string.
  const waitLine = (it) => {
    const a = waitsText(it.blockers);
    const own = it.blockers.find(b => b.own);
    if (!own) return a;
    if (it.then.length) return a + ' → ' + waitsBare(it.then);
    return opByKey.get(own.op)?.order ? a : a + ' ' + t('prodTree.canStartParen');
  };
  const n0 = (it) => !!opByKey.get(it.op)?.order;   // an order pair reads "delivered" when done
  const badgeOf = (it) => {
    if (it.state === 'start') return { kind: 'ready', text: '' };   // the badge's own word
    if (it.state === 'done') return { kind: n0(it) ? 'delivered' : 'done', text: '' };   // T2271: the Done / Problem tabs list finished pairs too
    if (it.state === 'order') {
      const n = tree.nodes.get(ptNodeId(tree.groupOfRow.get(it.rowId), it.op));
      return { kind: ORDER_KIND[n?.rowState?.[it.rowId]] || 'notordered', text: '' };
    }
    return { kind: 'waiting', text: waitLine(it) };
  };
  if (!work.projects.length) return null;
  return (
    <div className="px-2.5 py-1.5 space-y-1" data-pt-work="1">
      {work.projects.map(g => {
        const open = !closed.has(g.project);
        const Chevron = open ? ChevronDown : ChevronRight;
        return (
          <div key={g.project || '-'} data-pt-project={g.project}>
            <button type="button" data-tap onClick={() => onToggleProject(g.project)} data-pt-project-head
              className="w-full flex items-center gap-2 rounded-lg px-2 min-h-8 py-1 text-xs text-left cursor-pointer hover:bg-surface-2">
              <Chevron size={14} className="shrink-0 text-fg-faint" />
              <span className="font-semibold text-fg">{g.project || t('prodTree.noProject')}</span>
              <span data-pt-project-counts className="text-fg-2">
                {g.start > 0 && <span className="font-semibold text-accent">{t('prodTree.nCanStart', { count: g.start })}</span>}
                {g.start > 0 && g.waiting > 0 && <span className="text-fg-faint"> · </span>}
                {g.waiting > 0 && <span>{t('prodTree.nWaiting', { count: g.waiting })}</span>}
                {g.start === 0 && g.waiting === 0 && <span>{g.items.length}</span>}
              </span>
            </button>
            {open && (
              <div className="pl-6 pb-1">
                {g.items.map(it => {
                  const op = opByKey.get(it.op);
                  const row = rowOf(it.rowId);
                  const x = extraOf(row, op);
                  const b = badgeOf(it);
                  const warn = it.warn.length ? it.warn.map(w => t('prodTree.doneTooEarly', { op: opByKey.get(w.op)?.label || w.op, what: waitsBare(w.blockers) })).join('; ') : '';
                  return (
                    <div key={it.rowId + '|' + it.op} data-pt-work-row={it.rowId} data-pt-work-op={it.op} data-pt-work-state={it.state}
                      className={'flex items-center gap-2 px-1 text-2xs text-fg-2 ' + (thumbOf ? 'min-h-10' : 'min-h-7')}>
                      <AssemblyName id={it.rowId} label={labelOf(row, it.rowId)} file={thumbOf ? thumbOf(it.rowId) : null} hasThumbs={!!thumbOf}
                        onOpen={onOpen} spacer className="w-64 shrink-0 gap-2 px-1 h-full text-fg" />
                      {showOp && op && (
                        <span data-pt-work-opname className="shrink-0 inline-flex items-center gap-1 w-40 min-w-0">
                          <OpMark op={op} />
                          <span className="min-w-0 truncate" title={op.label}>{op.label}</span>
                        </span>
                      )}
                      <span data-pt-work-who className="shrink-0 w-28 min-w-0 truncate" title={x.who}>{x.who}</span>
                      {namesOf && <span className="shrink-0 w-32 min-w-0 flex"><PersonChip names={namesOf(it.rowId, it.op)} /></span>}
                      <span data-pt-work-order className="shrink-0 w-48 min-w-0 truncate text-fg-muted" title={x.order}>{x.order}</span>
                      <StatusBadge kind={b.kind} text={b.text} />
                      {warn && (
                        <span data-pt-work-warn title={warn} className="shrink-0 inline-flex text-warn"><AlertTriangle size={14} /></span>
                      )}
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
