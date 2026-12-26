// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Timer/EntryList.jsx -- T1377: the day's entries under the clock.
//
// Split out of index.jsx when the list stopped being a read-only strip: it now
// collapses repeated stretches of one task, corrects times in place and deletes
// single stretches, which is more behaviour than an orchestrator should carry
// inline.
//
// Two rules the shape depends on:
//   * a GROUP is a view over rows, never a row itself -- so a group of several
//     stretches offers no trash button. Deleting five rows from one press,
//     under a count badge, is not a gesture anyone asks for; each member keeps
//     its own trash once expanded. A group of ONE is just that row, and behaves
//     exactly as the flat list did before.
//   * the time editor writes what the person typed against the entry's OWN day
//     (isoFromHhmm), so correcting 11:57 to 09:15 cannot silently move a stretch
//     to today when the row is older.
import { memo, useState } from 'react';
import { Clock, ExternalLink, Play, Trash2, ChevronRight, Check, X } from 'lucide-react';
import { fmtElapsed, fmtSpan, hhmmLocal } from './timerModel';
import { useTranslation } from 'react-i18next';   // T1447
import RunningClock from './RunningClock';   // T1454: the tick belongs to the digits, not to the list

function TimeRange({ entry, live, canEdit, onCommit }) {
  const { t } = useTranslation('common');   // T1447
  const [edit, setEdit] = useState(null);   // {from, to} while editing
  if (!edit) {
    const text = hhmmLocal(entry.start) + (entry.end ? ' – ' + hhmmLocal(entry.end) : live ? ' – now' : ' – open');
    if (!canEdit) return <span className="tabular-nums">{text}</span>;
    return (
      <button type="button" data-tap title={t('timer.correctTimes')}
        onClick={ev => { ev.stopPropagation(); setEdit({ from: hhmmLocal(entry.start), to: entry.end ? hhmmLocal(entry.end) : '' }); }}
        className="tabular-nums rounded-lg hover:bg-surface-2 hover:text-fg-2 px-0.5 -mx-0.5">{text}</button>
    );
  }
  const commit = (ev) => { ev.stopPropagation(); onCommit(entry, edit.from, edit.to); setEdit(null); };
  return (
    <span className="inline-flex items-center gap-1" onClick={ev => ev.stopPropagation()}>
      {/* T1461: 24 px is not a field a finger can aim at, and these two are the
          only place this widget asks anyone to TYPE. data-tap costs the compact
          list nothing at rest -- the inputs exist only while a row is being
          edited, and only a coarse pointer grows them. */}
      <input type="time" value={edit.from} onChange={e => setEdit({ ...edit, from: e.target.value })} data-tap
        className="h-6 rounded-lg border border-line bg-surface px-1 text-2xs tabular-nums text-fg" />
      <span>–</span>
      <input type="time" value={edit.to} onChange={e => setEdit({ ...edit, to: e.target.value })} data-tap
        className="h-6 rounded-lg border border-line bg-surface px-1 text-2xs tabular-nums text-fg" />
      <button type="button" onClick={commit} title={t('timer.saveTimes')} className="rounded-lg p-0.5 text-accent hover:bg-surface-2"><Check size={12} /></button>
      <button type="button" onClick={ev => { ev.stopPropagation(); setEdit(null); }} title={t('timer.leaveTimes')}
        className="rounded-lg p-0.5 text-fg-faint hover:bg-surface-2"><X size={12} /></button>
    </span>
  );
}

function Row({ entry, live, runningStartedAt = null, busy, indent, onOpen, onResume, onDelete, onEditTimes, paint = null, showWho = false }) {
  const { t } = useTranslation('common');   // T1447
  const _style = paint ? paint(entry) : null;   // T1404: colour rules -- a running stretch keeps its accent border on top
  return (
    <div role="button" tabIndex={0} onClick={() => onOpen(entry.id)} style={_style ?? undefined} data-entry-painted={_style ? '1' : undefined}
      onKeyDown={ev => { if (ev.key === 'Enter') onOpen(entry.id); }} title={t('timer.openEntry')}
      className={'flex items-center gap-2 py-1.5 pr-3 border-t border-line border-l-2 cursor-pointer hover:bg-surface-2 '
        + (indent ? 'pl-9 ' : 'pl-3 ') + (live ? 'border-l-accent' : 'border-l-transparent')}>
      {!indent && <Clock size={14} className={'shrink-0 ' + (live ? 'text-accent' : 'text-fg-faint')} />}
      <div className="min-w-0 flex-1">
        {!indent && <div className="truncate text-fg">{entry.label}</div>}
        <div className="text-2xs text-fg-faint truncate">
          {!indent && entry.link && entry.link !== entry.label && <><span className="text-fg-muted">{entry.link}</span>{' · '}</>}
          {!indent && showWho && entry.who && <><span className="text-fg-muted">{entry.who}</span>{' · '}</>}
          <TimeRange entry={entry} live={live} canEdit={!live} onCommit={onEditTimes} />
        </div>
      </div>
      <div className="text-2xs tabular-nums text-fg-2 shrink-0">
        {live ? <RunningClock startedAt={runningStartedAt} fmt={fmtElapsed} /> : entry.seconds != null ? fmtSpan(entry.seconds) : '—'}
      </div>
      {!live && (
        <button type="button" data-tap onClick={ev => { ev.stopPropagation(); onResume(entry); }} disabled={busy}
          title={t('timer.doAgain')} className="shrink-0 rounded-lg p-1 text-fg-faint hover:bg-surface-2 hover:text-accent disabled:opacity-50">
          <Play size={14} />
        </button>
      )}
      <button type="button" data-tap onClick={ev => { ev.stopPropagation(); onDelete(entry.id); }} disabled={busy}
        title={t('timer.deleteEntry')}
        className="shrink-0 rounded-lg p-1 text-fg-faint hover:bg-surface-2 hover:text-danger disabled:opacity-50">
        <Trash2 size={14} />
      </button>
      <ExternalLink size={12} className="shrink-0 text-fg-faint" />
    </div>
  );
}

// T1454: memo, and it is load-bearing rather than decorative -- the widget root
// re-renders on every SSE event, every keystroke in the note box and every user
// filter change, and this list is the expensive child (up to 200 rows, each one
// resolving the colour rules). It only holds because the four callbacks arrive
// from useTimerEntries wrapped in useCallback and `groups`/`paint` are memoized
// upstream: a single fresh identity per render would make this line do nothing.
function EntryList({ groups, runningId, runningStartedAt = null, busy, onOpen, onResume, onDelete, onEditTimes, paint = null }) {
  const { t } = useTranslation('common');   // T1447
  const [open, setOpen] = useState(() => new Set());
  const toggle = key => setOpen(prev => { const n = new Set(prev); if (n.has(key)) n.delete(key); else n.add(key); return n; });

  // T2628: a name only where the list holds entries of several people
  const showWho = new Set(groups.map(g => g.items[0].personKey)).size > 1;
  return groups.map(g => {
    const single = g.items.length === 1;
    if (single) {
      const e = g.items[0];
      return <Row key={e.id} entry={e} live={e.id === runningId} runningStartedAt={runningStartedAt} busy={busy}
        onOpen={onOpen} onResume={onResume} onDelete={onDelete} onEditTimes={onEditTimes} paint={paint} showWho={showWho} />;
    }
    const liveInside = g.items.some(e => e.id === runningId);
    const expanded = open.has(g.key);
    return (
      <div key={g.key}>
        <div role="button" tabIndex={0} onClick={() => toggle(g.key)} style={(paint && paint(g.items[0])) ?? undefined}
          onKeyDown={ev => { if (ev.key === 'Enter') toggle(g.key); }}
          title={expanded ? t('timer.hideStretches') : t('timer.showStretches')}
          className={'flex items-center gap-2 px-3 py-1.5 border-t border-line border-l-2 cursor-pointer hover:bg-surface-2 '
            + (liveInside ? 'border-l-accent' : 'border-l-transparent')}>
          <ChevronRight size={14} className={'shrink-0 transition-transform text-fg-faint ' + (expanded ? 'rotate-90' : '')} />
          <div className="min-w-0 flex-1">
            <div className="truncate text-fg">{g.label}</div>
            <div className="text-2xs text-fg-faint truncate">
              {g.link && g.link !== g.label && <><span className="text-fg-muted">{g.link}</span>{' · '}</>}
              {showWho && g.who && <><span className="text-fg-muted">{g.who}</span>{' · '}</>}
              {g.items.length} × today
            </div>
          </div>
          <div className="text-2xs tabular-nums text-fg-2 shrink-0">
            {/* the group's OWN stretches are banked seconds; only the one on the
                clock counts up, so the group header ticks from `base`. */}
            {liveInside ? <RunningClock startedAt={runningStartedAt} base={g.seconds} fmt={fmtElapsed} /> : fmtSpan(g.seconds)}
          </div>
          {/* The group header resumes the TASK; it deliberately has no trash --
              the members carry their own, so nothing deletes five rows at once. */}
          {!liveInside && (
            <button type="button" data-tap onClick={ev => { ev.stopPropagation(); onResume(g.items[0]); }} disabled={busy}
              title={t('timer.doAgain')} className="shrink-0 rounded-lg p-1 text-fg-faint hover:bg-surface-2 hover:text-accent disabled:opacity-50">
              <Play size={14} />
            </button>
          )}
        </div>
        {expanded && g.items.map(e => (
          <Row key={e.id} entry={e} live={e.id === runningId} runningStartedAt={runningStartedAt} busy={busy} indent
            onOpen={onOpen} onResume={onResume} onDelete={onDelete} onEditTimes={onEditTimes} paint={paint} />
        ))}
      </div>
    );
  });
}

export default memo(EntryList);
