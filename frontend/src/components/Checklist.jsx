// SPDX-License-Identifier: AGPL-3.0-or-later
// components/Checklist.jsx -- T701: the Checklist field on every surface.
//   ChecklistSummary  "3/5" + a small bar (table cell, single-line card slot)
//   ChecklistView     read-only list
//   ChecklistEditor   tick, edit, add, delete, reorder
// The value model and its parser live in utils/checklist.js.
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { DndContext, closestCenter } from '@dnd-kit/core';
import { SortableContext, verticalListSortingStrategy, useSortable, arrayMove } from '@dnd-kit/sortable';
import { CSS } from '@dnd-kit/utilities';
import { CheckSquare, Square, GripVertical, Plus, X, ListChecks } from 'lucide-react';
import useDndSensors from '../hooks/useDndSensors';
import { parseChecklist, serializeChecklist, checklistStats, linesToItems } from '../utils/checklist';

// Quick ticks travel as one write: the whole list is one cell, and two writes in
// flight could land in the wrong order.
const SAVE_MS = 600;

function Bar({ done, total }) {
  return (
    <span className="relative inline-block h-1.5 flex-1 min-w-[2rem] max-w-[8rem] rounded-full bg-surface-2 overflow-hidden" aria-hidden="true">
      <span className="absolute inset-y-0 left-0 rounded-full bg-accent" style={{ width: `${total ? (done / total) * 100 : 0}%` }} />
    </span>
  );
}

const Tick = ({ done }) => (done
  ? <CheckSquare size={16} className="text-accent" />
  : <Square size={16} className="text-fg-faint" />);

/** A text that is not a checklist: shown as it is, with a quiet note. */
function ForeignText({ value, textCls, children = null }) {
  const { t } = useTranslation('common');
  return (
    <div className={`${textCls} text-fg-2`} data-checklist-foreign="1">
      <div className="whitespace-pre-wrap break-words">{String(value)}</div>
      <div className="flex flex-wrap items-center gap-2 mt-1 text-2xs text-fg-faint">{t('checklist.notAList')}{children}</div>
    </div>
  );
}

export function ChecklistSummary({ value, textCls = 'text-xs' }) {
  const items = useMemo(() => parseChecklist(value), [value]);
  if (!items) return <span className={`${textCls} text-fg-2 truncate`}>{String(value)}</span>;
  if (!items.length) return null;
  const s = checklistStats(items);
  return (
    <span className={`${textCls} text-fg-2 inline-flex items-center gap-1.5 w-full min-w-0`} data-checklist-summary={s.label}>
      <span className="tabular-nums shrink-0">{s.label}</span><Bar {...s} />
    </span>
  );
}

export function ChecklistView({ value, textCls = 'text-sm' }) {
  const items = useMemo(() => parseChecklist(value), [value]);
  if (!items) return <ForeignText value={value} textCls={textCls} />;
  if (!items.length) return null;
  return (
    <div className={`${textCls} text-fg-2 flex flex-col gap-1 text-left whitespace-normal`} data-checklist="view">
      <ChecklistSummary value={value} />
      {items.map(i => (
        <div key={i.id} className="flex items-start gap-2">
          <span className="shrink-0 mt-0.5"><Tick done={i.done} /></span>
          <span className={'min-w-0 break-words' + (i.done ? ' line-through text-fg-faint' : '')}>{i.text}</span>
        </div>
      ))}
    </div>
  );
}

function ItemRow({ item, onToggle, onText, onLeave, onEnter, onDelete, t }) {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({ id: item.id });
  const ink = item.done ? ' line-through text-fg-faint' : ' text-fg-2';
  return (
    <div ref={setNodeRef} data-checklist-item={item.id} className="group/item flex items-start gap-1.5"
      style={{ transform: CSS.Translate.toString(transform), transition, opacity: isDragging ? 0.5 : 1 }}>
      <button type="button" {...attributes} {...listeners} title={t('checklist.move')} aria-label={t('checklist.move')}
        className="shrink-0 mt-0.5 text-fg-faint cursor-grab" style={{ touchAction: 'none' }}><GripVertical size={14} /></button>
      <button type="button" role="checkbox" aria-checked={item.done} aria-label={item.text} onClick={() => onToggle(item.id)}
        className="shrink-0 mt-0.5"><Tick done={item.done} /></button>
      {/* The invisible copy gives the box its height, so a long item wraps instead of being cut. */}
      <div className="relative flex-1 min-w-0 text-left">
        <div aria-hidden="true" className="invisible whitespace-pre-wrap break-words">{item.text || ' '}</div>
        <textarea value={item.text} rows={1} aria-label={t('checklist.itemText')}
          onChange={e => onText(item.id, e.target.value.replace(/\r?\n/g, ' '))} onBlur={onLeave}
          onKeyDown={e => { if (e.key === 'Enter') { e.preventDefault(); e.stopPropagation(); onEnter(); } }}
          className={'absolute inset-0 w-full h-full p-0 resize-none overflow-hidden bg-transparent border-0 focus:outline-none' + ink}
          style={{ font: 'inherit', lineHeight: 'inherit' }} />
      </div>
      <button type="button" onClick={() => onDelete(item.id)} title={t('checklist.delete')} aria-label={t('checklist.delete')}
        className="shrink-0 mt-0.5 text-fg-faint hover:text-danger opacity-0 group-hover/item:opacity-100 focus:opacity-100 [@media(hover:none)]:opacity-100"><X size={14} /></button>
    </div>
  );
}

/** onCommit(string) gets the whole stored value; every write goes through the caller,
 *  so undo, permissions and errors stay those of the surface it sits on. */
export function ChecklistEditor({ value, onCommit, textCls = 'text-sm', autoFocus = false, immediate = false }) {
  const { t } = useTranslation('common');
  const sensors = useDndSensors();
  const stored = useMemo(() => parseChecklist(value), [value]);
  const [local, setLocal] = useState(null);        // my list while it is newer than `value`
  const [adding, setAdding] = useState('');
  const [hideDone, setHideDone] = useState(false);
  const addRef = useRef(null);
  // What an unmount still has to save. A ref: the popover closes, or the record
  // changes, without a last render. `commit` is the one of the record being edited.
  const pending = useRef({ items: null, adding: '', timer: null, commit: null });
  const sent = useRef(null);                       // the last string I saved
  const items = local ?? stored ?? [];

  const flush = useCallback((leaving = false) => {
    const p = pending.current;
    clearTimeout(p.timer);
    let list = p.items;
    // A half-typed new item is saved only when the editor goes away, never by the timer.
    if (leaving && p.adding.trim()) {
      const base = list ?? p.base ?? [];
      list = [...base, ...linesToItems(p.adding, base)];
      p.adding = '';
    }
    p.items = null;
    if (list && p.commit) { sent.current = serializeChecklist(list); p.commit(sent.current); }
  }, []);

  useEffect(() => {
    const leave = () => flush(true);
    window.addEventListener('pagehide', leave);
    return () => { window.removeEventListener('pagehide', leave); leave(); };
  }, [flush]);

  // A value from outside (another person, the server's answer) wins, unless a
  // change of mine is still waiting to be saved. My own save coming back is not
  // "from outside": resetting on it would eat the space just typed after a word.
  useEffect(() => { if (!pending.current.items && value !== sent.current) setLocal(null); }, [value]);

  const change = (next, now = false) => {
    const p = pending.current;
    p.items = next; p.commit = onCommit;
    setLocal(next);
    clearTimeout(p.timer);
    const whole = next.every(i => i.text.trim());
    if (now || (immediate && whole)) flush();
    // An emptied item waits for the person to leave it: saving now would remove the row under the cursor.
    else if (whole) p.timer = setTimeout(flush, SAVE_MS);
  };
  const typeNew = (text) => { setAdding(text); Object.assign(pending.current, { adding: text, base: items, commit: onCommit }); };
  const addNew = () => {
    const more = linesToItems(adding, items);
    setAdding(''); pending.current.adding = '';
    if (more.length) change([...items, ...more]);
  };

  if (stored === null && !local) {
    return (
      <ForeignText value={value} textCls={textCls}>
        <button type="button" onClick={() => change(linesToItems(value), true)}
          className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded-lg border border-line text-fg-2 hover:bg-surface-2">
          <ListChecks size={12} />{t('checklist.convert')}
        </button>
      </ForeignText>
    );
  }
  const s = checklistStats(items);
  const shown = hideDone ? items.filter(i => !i.done) : items;
  return (
    <div className={`${textCls} flex flex-col gap-1`} data-checklist="editor">
      {s.total > 0 && (
        <div className="flex items-center gap-2 text-xs text-fg-2" data-checklist-summary={s.label}>
          <span className="tabular-nums">{s.label}</span><Bar {...s} />
          {s.done > 0 && (
            <button type="button" onClick={() => setHideDone(h => !h)} className="ml-auto text-2xs text-fg-muted hover:text-fg">
              {hideDone ? t('checklist.showDone') : t('checklist.hideDone')}
            </button>
          )}
        </div>
      )}
      <DndContext sensors={sensors} collisionDetection={closestCenter}
        onDragEnd={({ active, over }) => {
          if (!over || active.id === over.id) return;
          change(arrayMove(items, items.findIndex(i => i.id === active.id), items.findIndex(i => i.id === over.id)));
        }}>
        <SortableContext items={shown.map(i => i.id)} strategy={verticalListSortingStrategy}>
          {shown.map(i => (
            <ItemRow key={i.id} item={i} t={t}
              onToggle={id => change(items.map(x => (x.id === id ? { ...x, done: !x.done } : x)))}
              onText={(id, text) => change(items.map(x => (x.id === id ? { ...x, text } : x)))}
              onLeave={() => { if (pending.current.items) change(pending.current.items.filter(x => x.text.trim()), true); }}
              onEnter={() => addRef.current?.focus()}
              onDelete={id => change(items.filter(x => x.id !== id))} />
          ))}
        </SortableContext>
      </DndContext>
      <div className="flex items-start gap-1.5">
        <Plus size={14} className="shrink-0 mt-0.5 text-fg-faint" />
        <input ref={addRef} type="text" value={adding} autoFocus={autoFocus} placeholder={t('checklist.add')} aria-label={t('checklist.add')}
          onChange={e => typeNew(e.target.value)} onBlur={addNew}
          onPaste={e => {
            const text = e.clipboardData?.getData('text/plain') ?? '';
            if (!/\n/.test(text.trim())) return;      // one line: an ordinary paste
            e.preventDefault();
            change([...items, ...linesToItems(text, items)]);
          }}
          onKeyDown={e => { if (e.key === 'Enter') { e.preventDefault(); e.stopPropagation(); addNew(); } }}
          className="flex-1 min-w-0 bg-transparent border-0 p-0 text-fg-2 focus:outline-none" style={{ font: 'inherit' }} autoComplete="off" />
      </div>
    </div>
  );
}

/** The editor in a record's field box. Ticking is one click, so there is no
 *  click-to-activate step. Give it a `key` per record: the unmount then saves what
 *  is pending to ITS record before another one opens. An empty list clears the cell. */
export function ChecklistBox({ value, onCommit, textCls, minH, fixed }) {
  return (
    <div onMouseDown={e => e.stopPropagation()} style={{ minHeight: minH }}
      className={'rounded-lg px-1 py-1 border border-line bg-surface' + (fixed ? ' h-full overflow-auto' : '')}>
      <ChecklistEditor value={value} textCls={textCls} onCommit={v => onCommit(v || null)} />
    </div>
  );
}
