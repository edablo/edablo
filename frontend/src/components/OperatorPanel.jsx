// SPDX-License-Identifier: AGPL-3.0-or-later
// components/OperatorPanel.jsx -- T1755 S3: the Operator's review surface.
//
// One sentence in, a whole VIEW proposed back: filter pills, sort, grouping,
// columns, and a line saying in words what the result shows. Then three things
// the user may do with it -- and the three go to three DIFFERENT existing
// layers, which is the part worth reading before changing anything here:
//
//   Pokaż / Show          -> the ad-hoc session filter (T383). Nothing saved,
//                            nothing written; the same layer the Filter button
//                            writes when the user builds conditions by hand.
//   Zapisz jako mój filtr -> useSavedFilterSets (T1536). The VIEWER'S OWN named
//                            sets, in panel.ui_prefs keyed by session identity
//                            -- NOT the designer's curated tabs (useUserFilters),
//                            which belong to everybody and are not this user's
//                            to write.
//   Dodaj do strony       -> the DESIGNER'S curated tabs, in the page-config
//                            draft, through the host's own config writer
//                            (`onAddToPage`, ultimately usePageEditor). Designer
//                            only, one Ctrl+Z.
//
// Mixing those up would be the expensive mistake: writing a viewer's private
// filter into the designer's curated tabs hands one user's idea to the whole
// tenant, and it would look like it worked.
//
// WHY THE TWO SECONDARY ACTIONS ARE IN THE BODY AND NOT IN ProposalActions:
// the shared atom offers apply / discard / refine because those are what EVERY
// AI feature offers. "Save as my filter" and "Add to page" are this feature's,
// and teaching them to the shared component would put a `kind` switch inside it
// -- the thing T1754 split it in two to avoid. The frame stays shared, the
// feature-specific actions live in the feature (see ProposalReview's header).
//
// ⚠ WHY "Add to page" DOES NOT GO THROUGH state/proposalApply, though the ticket
// and this header once said it would. That module exists to build an INVERSE for
// a write that has none of its own -- a row patch -- and it records that inverse
// on undoStore. A page-config write already pushes a page-history step, and while
// the page editor is mounted it OVERRIDES undoStore's routing (T862): a second
// recorded step would be an entry Ctrl+Z can never reach, which is the T862 bug
// with the sides swapped. So the op goes down the host's own writer, which is
// also where the ONLY `_rev` lives (usePageEditor's revRef, T1767) -- the second
// copy of that machinery this panel used to carry is gone with it. The T1754
// invariant is kept either way: the client calls a route that already exists and
// that a designer already reaches by editing the page.
//
// ⚠ "The designer did not switch this on" is a MESSAGE, never a missing button
// (ticket's own wording, and the T1123 rule: a setup section the host cannot
// use is present and greyed out, never absent). A button that silently is not
// there reads as a broken product; a greyed one with a reason reads as a
// decision somebody made.

import { useState } from 'react';
import { Sparkles, ArrowUpDown, Group, Columns3, Info } from 'lucide-react';
import { apiPost } from '../api/client';
import ProposalReview, { actionBtn } from './ProposalReview';
import { OPERATORS } from './FilterControl/utils';
import { operatorViewFilters, operatorValueText } from '../utils/operatorView';   // T1833: one shape for Show, save and Add to page

// Pills read in the user's words, not in field ids -- the whole point of the
// review is that somebody can CHECK the answer before trusting it, and
// "field_11717 = Done" is not checkable by the person who asked for "done".
function label(byId, fieldId) {
  return byId?.[fieldId]?.title || fieldId;
}

function Pill({ children, icon: Icon }) {
  return (
    <span className="text-2xs" style={{
      display: 'inline-flex', alignItems: 'center', gap: 4, padding: '2px 8px',
      borderRadius: 'calc(8px * var(--radius-factor, 1))',
      background: 'var(--accent-tint, var(--canvas))', color: 'var(--fg-2)',
    }}>
      {Icon && <Icon size={12} style={{ flexShrink: 0, color: 'var(--accent)' }} />}
      {children}
    </span>
  );
}

// T2385: the pill reads "is not empty", not the stored key "not_empty".
const OP_TEXT = (() => { const m = {}; for (const list of Object.values(OPERATORS)) for (const o of list) if (!(o.value in m)) m[o.value] = o.label; return m; })();
const opText = (op) => OP_TEXT[op] ?? String(op ?? '').replace(/_/g, ' ');

// T2508: said instead of a sort that Show would drop without a word.
export const SORT_OFF = 'Sorting is switched off for this table';

export default function OperatorPanel({
  tableId, byId = {}, widgetKey,
  currentFilters = '', currentSort = null,
  // T1755 S1b: the palette already made the user type the question, so it
  // arrives pre-filled. Asking them to type it twice is the kind of small
  // insult that makes a feature feel like plumbing.
  initialQuery = '',
  onShow,                       // (view) => void  -- apply ad-hoc, no save
  // TWO props, because they state two DIFFERENT facts and collapsing them
  // produces a lie. I collapsed them once while writing this and caught it:
  //   offerSaving  does this HOST know about saved filters at all? A host that
  //                does not hold the store cannot say anything about it, and
  //                must therefore not render the action -- claiming "the
  //                designer switched this off" when nobody asked the designer
  //                is worse than offering nothing.
  //   savedFilters the store, or NULL when the designer DID switch it off
  //                (T1536: `saved` from useWidgetUserFilters is null exactly
  //                then -- "one flag, one place", their words).
  // So: no offer -> no button; offer + null -> button, disabled, with the
  // reason; offer + store -> it works.
  offerSaving = false,
  savedFilters = null,
  // The same two-fact split as offerSaving/savedFilters, for the same reason:
  //   canDesign    may this session edit the interface at all? No -> the action
  //                is not theirs and is not rendered.
  //   onAddToPage  the host's writer, or NULL when this widget is not on a page
  //                anybody can edit (a linked-record view, a standalone chart).
  //                Designer + null -> the button is THERE, disabled, with the
  //                reason -- T1123, never a silent absence.
  onAddToPage = null,
  allowSort = true,             // T2508: false = Sort is off on this table
  canDesign = false,
  onClose,
}) {
  const [prompt, setPrompt] = useState(initialQuery || '');
  const [view, setView] = useState(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  const [note, setNote] = useState('');

  async function ask(text) {
    const q = (text || '').trim();
    if (!q || busy) return;
    setBusy(true); setErr(''); setNote('');
    try {
      const r = await apiPost('/api/ai/operator', {
        tableId, query: q, mode: 'view',
        currentFilters: currentFilters || undefined,
        currentSort: currentSort || undefined,
      });
      setView(allowSort || !r?.sort?.length ? r : { ...r, sort: [], dropped: [...(r.dropped ?? []), SORT_OFF] });
    } catch (e) {
      // The kernel already words its own refusals for a human (T1753): a daily
      // limit, a workspace kill-switch and a busy upstream each say what to do.
      // Re-wording them here would replace three specific sentences with one
      // vague one.
      setErr(e?.message || 'Could not read that request');
    } finally {
      setBusy(false);
    }
  }

  function show() {
    if (!view) return;
    onShow?.(view);
    onClose?.();
  }

  async function saveAsMine() {
    if (!view) return;
    if (!savedFilters) {
      setNote('The designer has not switched on your own saved filters for this widget.');
      return;
    }
    const name = (view.explanation || prompt).trim().slice(0, 60) || 'My filter';
    try {
      // T1755: `save(name, payload)` -- two arguments, and the payload is spread
      // into the stored entry, so the conditions must arrive UNDER `filters`.
      // Written as one object this call still "worked": the name became the
      // string "[object Object]" and the entry carried no `filters` key at all,
      // so the saved tab appeared in the bar and filtered nothing. It was
      // unreachable until this ticket wired the store in, so nobody ever saw it.
      // See useSavedFilterSets.save and the `activeSet.filters` read in
      // useWidgetUserFilters -- both name the same shape.
      await savedFilters.save(name, {
        filters: operatorViewFilters(view),
      });
      setNote('Saved to “My filters” as “' + name + '”.');
    } catch (e) {
      setErr(e?.message || 'Could not save the filter');
    }
  }

  async function addToPage() {
    if (!view || !onAddToPage) return;
    setBusy(true); setErr('');
    try {
      const name = (view.explanation || prompt).trim().slice(0, 60) || 'AI filter';
      // The proposal's conditions, as ONE designer tab. Sort, grouping and
      // columns are deliberately left out: a filter tab answers "which rows",
      // and folding a sort into it would change what every OTHER tab on that
      // widget shows the moment somebody picked this one.
      const added = onAddToPage({
        label: name,
        filters: operatorViewFilters(view),
      });
      if (!added) { setErr('Could not add it to the page'); return; }
      setNote('Added to the page draft as the filter tab “' + name + '”. Ctrl+Z undoes it.');
    } catch (e) {
      setErr(e?.message || 'Could not add it to the page');
    } finally {
      setBusy(false);
    }
  }

  const pills = view ? [
    ...view.conditions.map((c, i) => (
      <Pill key={'c' + i}>{label(byId, c.field)} {opText(c.operator)} {operatorValueText(c.value)}</Pill>)),
    ...view.sort.map((s, i) => (
      <Pill key={'s' + i} icon={ArrowUpDown}>{label(byId, s.fieldId)}{s.desc ? ' ↓' : ' ↑'}</Pill>)),
    ...view.group.map((g, i) => (
      <Pill key={'g' + i} icon={Group}>{label(byId, g.fieldId)}</Pill>)),
    ...(view.columns.length
      ? [<Pill key="cols" icon={Columns3}>{view.columns.length} columns</Pill>] : []),
  ] : [];

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 9, width: 380 }}>
      <textarea
        value={prompt} onChange={e => setPrompt(e.target.value)} rows={2} autoFocus
        placeholder="Describe what you want to see… e.g. “my overdue jobs, newest first”"
        onKeyDown={e => { if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) { e.preventDefault(); ask(prompt); } }}
        className="text-xs" style={{ width: '100%', resize: 'vertical', minHeight: 46,
          padding: '7px 9px', border: '1px solid var(--line)',
          borderRadius: 'calc(8px * var(--radius-factor, 1))', background: 'var(--canvas)',
          color: 'var(--fg)', outline: 'none', fontFamily: 'inherit', lineHeight: 1.4 }} />

      {!view && (
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <button type="button" onClick={() => ask(prompt)} disabled={busy || !prompt.trim()}
                  className="text-xs" style={actionBtn(true, busy || !prompt.trim())}>
            <Sparkles size={14} /> {busy ? 'Reading…' : 'Ask'}
          </button>
          <span className="text-2xs" style={{ color: 'var(--fg-faint)' }}>⌘/Ctrl + Enter</span>
        </div>
      )}
      {!view && err && (
        <span className="text-2xs" role="alert" style={{ color: 'var(--danger, #dc2626)' }}>{err}</span>
      )}

      {view && (
        <ProposalReview
          title="Proposed view"
          summary={view.explanation}
          busy={busy}
          error={err}
          canApply={pills.length > 0}
          applyLabel="Show"
          onApply={show}
          onDiscard={() => { setView(null); setErr(''); setNote(''); }}
          onRefine={() => ask(prompt)}>

          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 5 }}>
            {pills.length ? pills : (
              <span className="text-2xs" style={{ color: 'var(--fg-faint)', fontStyle: 'italic' }}>
                Nothing in that request matched this table.
              </span>
            )}
          </div>

          {/* Never silent: whatever the model asked for and the panel refused is
              shown, so the user learns which half of their sentence landed
              instead of wondering why the result looks short. */}
          {view.dropped?.length > 0 && (
            <div className="text-2xs" style={{ display: 'flex', alignItems: 'flex-start', gap: 5,
                          color: 'var(--fg-muted)' }}>
              <Info size={12} style={{ flexShrink: 0, marginTop: 1, color: 'var(--accent)' }} />
              <span>Ignored: {view.dropped.join('; ')}</span>
            </div>
          )}

          {/* This feature's own actions -- see the header for why they are not
              in the shared atom. */}
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
            {offerSaving && (
            <button type="button" onClick={saveAsMine}
                    disabled={busy || !view.conditions.length || !savedFilters}
                    title={savedFilters ? 'Keep this filter under “My filters”'
                                        : 'The designer has not switched this on for this widget'}
                    className="text-2xs" style={actionBtn(false, busy || !view.conditions.length)}>
              Save as my filter
            </button>
            )}
            {canDesign && (
              <button type="button" onClick={addToPage} disabled={busy || !onAddToPage || !view.conditions.length}
                      title={onAddToPage ? 'Add it to the page draft for everyone'
                                         : 'This widget is not on a page you can edit, so there is nothing to add it to'}
                      className="text-2xs" style={actionBtn(false, busy || !onAddToPage || !view.conditions.length)}>
                Add to page
              </button>
            )}
          </div>

          {note && (
            <span className="text-2xs" style={{ color: 'var(--fg-muted)' }}>{note}</span>
          )}
        </ProposalReview>
      )}
    </div>
  );
}
