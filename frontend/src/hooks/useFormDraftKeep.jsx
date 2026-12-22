// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/useFormDraftKeep.jsx -- a record create form remembers what was typed into
// it until Create or "Clear form" (T2056, the maintainer's decisions 2026-10-26).
//
// The rules (key, what is stored, TTL, what may come back) live in the pure
// utils/formDraftStore.js; this hook only ties them to the form's lifecycle:
//   1. restore ONCE, after the form has seeded its defaults;
//   2. save on every draft change, and once more on unmount;
//   3. forget() on a successful submit -- otherwise the unmount save would bring
//      the just-created record back as a draft the next time the form opens.
//
// ⚠ THE FIRST SAVE WAITS FOR `ready` (state, not a ref). The restore and the save
// run in the same commit: had the save gone first it would see the freshly seeded,
// still-clean draft and DELETE the entry it was about to restore. `ready` flips in
// the same render that carries the restored values, so the first save sees them.
//
// ⚠ A CLEAN DRAFT REMOVES THE ENTRY rather than writing an empty one, which is what
// makes "Clear form" and the inline wizard's post-submit reset forget it without a
// second code path: both put the draft back to the seed.
import { useEffect, useRef, useState, useCallback } from 'react';
import { History } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { useAuth } from '../context/AuthContext';
import { canEditByRoles } from '../utils/roles';
import { formFieldEditable } from '../utils/formFieldEditable';
import { draftKey, draftDiff, readDraft, writeDraft, forgetDraft, restorableValues, sweepDrafts } from '../utils/formDraftStore';

const fmtWhen = (ts) => {
  try { return new Date(ts).toLocaleString([], { dateStyle: 'short', timeStyle: 'short' }); } catch { return ''; }
};

export default function useFormDraftKeep({ enabled, tableId, formId, parentCtx, draft, setDraft, seedRef, seeded, formWidgets, schemaMap, forcedValues }) {
  const { user } = useAuth();
  const { t } = useTranslation('table');
  const key = enabled ? draftKey({ user: user?.email || user?.baserow_user_id, tableId, formId, parentCtx }) : null;
  const [ready, setReady] = useState(false);
  const [restoredAt, setRestoredAt] = useState(null);
  const forgotten = useRef(false);
  const latest = useRef({ key: null, draft: null, seed: null, ready: false });

  // 1. Restore once the seed is in. Only fields the form still shows AND lets this
  //    person edit come back: a locked or role-blocked field would otherwise show
  //    a value the server will strip, and a removed field would ride into submit.
  useEffect(() => {
    if (ready || !seeded || !key) return;
    sweepDrafts();
    const titles = new Set();
    Object.values(formWidgets || {}).forEach(w => {
      if (w?.type !== 'field') return;
      const fs = schemaMap?.[w.config?.fieldId];
      if (fs?.title && formFieldEditable(w.config || {}) && canEditByRoles(fs.editRoles, user)) titles.add(fs.title);
    });
    const entry = readDraft(key);
    const vals = restorableValues(entry, titles, forcedValues);
    if (Object.keys(vals).length) { setDraft(d => ({ ...d, ...vals })); setRestoredAt(entry.ts); }
    setReady(true);
  }, [ready, seeded, key, formWidgets, schemaMap, forcedValues, user, setDraft]);

  // 2. Save on change; a draft back at its seed removes the entry and re-arms saving.
  useEffect(() => {
    latest.current = { key, draft, seed: seedRef.current, ready };
    if (!ready || !key) return;
    if (!Object.keys(draftDiff(draft, seedRef.current)).length) {
      forgotten.current = false;
      setRestoredAt(null);
      forgetDraft(key);
      return;
    }
    if (!forgotten.current) writeDraft(key, draft, seedRef.current);
  }, [key, draft, ready, seedRef]);

  // ...and once more on unmount, for a commit that landed in the last render.
  useEffect(() => () => {
    const l = latest.current;
    if (l.ready && l.key && !forgotten.current) writeDraft(l.key, l.draft, l.seed);
  }, []);

  // 3. Submit succeeded: drop the entry and keep the closing form from re-saving it.
  const forget = useCallback(() => { forgotten.current = true; forgetDraft(key); setRestoredAt(null); }, [key]);
  const discard = useCallback(() => { forget(); setDraft({ ...(seedRef.current || {}) }); }, [forget, setDraft, seedRef]);

  const banner = restoredAt ? (
    <div className='mb-3 flex items-center gap-2 rounded-lg bg-accent-tint/40 px-3 py-2 text-xs text-fg-2' data-form-draft-restored='1'>
      <History size={14} className='shrink-0 text-accent' />
      <span className='flex-1 min-w-0'>{t('draftKeep.restored', { when: fmtWhen(restoredAt) })}</span>
      <button type='button' onClick={discard} className='shrink-0 rounded-lg px-2 py-1 text-fg-muted hover:bg-surface-2'>{t('draftKeep.discard')}</button>
    </div>
  ) : null;

  return { forget, banner };
}
