// SPDX-License-Identifier: AGPL-3.0-or-later
// components/assistant/AssistantProfileForm.jsx -- T2110 (AI Builder G5).
//
// The owner's "Company profile": industry, a few sentences about the business and the
// company's own vocabulary. The assistant reads it at the start of every conversation
// (backend/ai_profile.py), so it answers in the customer's words instead of EDABLO's.
// Owner-only, like the rest of Workspace > AI; GET/PUT /api/ai-builder/assistant/profile.
import { useEffect, useState } from 'react';
import { Plus, X } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { apiGet, apiPut } from '../../api/client';

const INDUSTRY_KEY = {
  catering: 'profile.industryCatering', service: 'profile.industryService',
  warehouse: 'profile.industryWarehouse', other: 'profile.industryOther',
};

const FIELD = { background: 'var(--surface, #fff)', border: '1px solid var(--line, #e5e7eb)', color: 'var(--fg)' };

export default function AssistantProfileForm() {
  const { t } = useTranslation('assistant');
  const [saved, setSaved] = useState(null);
  const [draft, setDraft] = useState(null);
  const [meta, setMeta] = useState({ industries: [], limits: {} });
  const [err, setErr] = useState('');
  const [busy, setBusy] = useState(false);

  const load = (out) => {
    const { industries, limits, ...profile } = out;
    setMeta({ industries: industries || [], limits: limits || {} });
    setSaved(profile); setDraft(profile);
  };

  useEffect(() => {
    let live = true;
    apiGet('/api/ai-builder/assistant/profile')
      .then((out) => { if (live) load(out); })
      .catch((e) => { if (live) setErr(e?.message || t('profile.loadError')); });
    return () => { live = false; };
  }, [t]);

  const dirty = draft && JSON.stringify(draft) !== JSON.stringify(saved);
  const L = meta.limits;
  const rows = draft?.glossary || [];
  const setRow = (i, patch) => setDraft({ ...draft, glossary: rows.map((r, j) => (j === i ? { ...r, ...patch } : r)) });

  async function save() {
    setBusy(true); setErr('');
    try { load(await apiPut('/api/ai-builder/assistant/profile', draft)); }
    catch (e) { setErr(e?.message || t('profile.saveError')); }
    finally { setBusy(false); }
  }

  return (
    <div className="rounded-xl shadow-sm p-5 space-y-3"
         style={{ background: 'var(--surface, #fff)', border: '1px solid var(--line, #e5e7eb)' }}>
      <p className="text-2xs uppercase tracking-wide font-semibold" style={{ color: 'var(--fg-muted)' }}>
        {t('profile.title')}
      </p>
      <p className="text-2xs text-fg-faint">
        {t('profile.intro')}
      </p>
      {err && <p className="text-sm" style={{ color: 'var(--danger, #dc2626)' }}>{err}</p>}
      {!draft && !err && <p className="text-sm text-fg-faint">{t('profile.loading')}</p>}
      {draft && (
        <>
          <label className="block text-xs text-fg-2">
            <span className="font-medium text-fg">{t('profile.industry')}</span>
            <select value={draft.industry} disabled={busy}
                    onChange={(e) => setDraft({ ...draft, industry: e.target.value })}
                    className="mt-1 block w-60 rounded-lg px-2 py-1 text-sm" style={FIELD}>
              <option value="">{t('profile.notSet')}</option>
              {meta.industries.map((k) => <option key={k} value={k}>{INDUSTRY_KEY[k] ? t(INDUSTRY_KEY[k]) : k}</option>)}
            </select>
          </label>

          <label className="block text-xs text-fg-2">
            <span className="font-medium text-fg">{t('profile.about')}</span>
            <textarea value={draft.about} disabled={busy} rows={4} maxLength={L.about || undefined}
                      onChange={(e) => setDraft({ ...draft, about: e.target.value })}
                      placeholder={t('profile.aboutPlaceholder')}
                      className="mt-1 block w-full rounded-lg px-2 py-1.5 text-sm" style={FIELD} />
            <span className="block text-2xs text-fg-faint text-right">{draft.about.length} / {L.about}</span>
          </label>

          <div>
            <p className="text-xs font-medium text-fg">{t('profile.vocabulary')}</p>
            <p className="text-2xs text-fg-faint mb-1.5">{t('profile.vocabularyHint')}</p>
            {rows.map((r, i) => (
              <div key={i} className="flex items-center gap-2 mb-1.5">
                <input value={r.term} disabled={busy} maxLength={L.term || undefined} placeholder={t('profile.term')}
                       onChange={(e) => setRow(i, { term: e.target.value })}
                       className="w-40 shrink-0 rounded-lg px-2 py-1 text-sm" style={FIELD} />
                <input value={r.meaning} disabled={busy} maxLength={L.meaning || undefined} placeholder={t('profile.meaning')}
                       onChange={(e) => setRow(i, { meaning: e.target.value })}
                       className="flex-1 min-w-0 rounded-lg px-2 py-1 text-sm" style={FIELD} />
                <button type="button" aria-label={t('profile.removeTerm')} disabled={busy}
                        onClick={() => setDraft({ ...draft, glossary: rows.filter((_, j) => j !== i) })}
                        className="shrink-0 text-fg-faint hover:text-fg"><X size={14} /></button>
              </div>
            ))}
            {rows.length < (L.glossary || 0) && (
              <button type="button" disabled={busy}
                      onClick={() => setDraft({ ...draft, glossary: [...rows, { term: '', meaning: '' }] })}
                      className="inline-flex items-center gap-1 text-xs text-fg-2 hover:text-fg">
                <Plus size={14} /> {t('profile.addTerm')}
              </button>
            )}
          </div>

          {/* T2134: read only by the Ask mode -- where in THIS workspace an answer lives. */}
          <label className="block text-xs text-fg-2">
            <span className="font-medium text-fg">{t('profile.hints')}</span>
            <span className="block text-2xs text-fg-faint">{t('profile.hintsHelp')}</span>
            <textarea value={draft.data_hints || ''} disabled={busy} rows={4} maxLength={L.data_hints || undefined}
                      data-profile-hints="1"
                      onChange={(e) => setDraft({ ...draft, data_hints: e.target.value })}
                      placeholder={t('profile.hintsPlaceholder')}
                      className="mt-1 block w-full rounded-lg px-2 py-1.5 text-sm" style={FIELD} />
            <span className="block text-2xs text-fg-faint text-right">{(draft.data_hints || '').length} / {L.data_hints}</span>
          </label>

          <div className="flex items-center gap-3">
            <button type="button" disabled={busy || !dirty} onClick={save}
                    className="rounded-lg px-3 py-1.5 text-sm font-medium disabled:opacity-40"
                    style={{ background: 'var(--accent)', color: 'var(--accent-fg)' }}>
              {busy ? t('profile.saving') : t('profile.save')}
            </button>
            {!dirty && !busy && <span className="text-2xs text-fg-faint">{t('profile.noChanges')}</span>}
          </div>
        </>
      )}
    </div>
  );
}
