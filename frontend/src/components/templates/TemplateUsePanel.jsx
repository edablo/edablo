// SPDX-License-Identifier: AGPL-3.0-or-later
// components/templates/TemplateUsePanel.jsx — T2294: "Use this template".
//
// What this offers depends on the tenant (decision 4), and the rule lives in
// templateGalleryModel.useOptions so it can be tested without a browser:
//   app template           -> create new tables (+ sample data);
//     on a tenant that has tables, ALSO "use my own tables" for the pages
//     of the bundle that exist as page templates
//   page template + tables -> the mapping form
//   page template, no tables -> say why, and name the app template that
//     brings its own tables (never a dead end, T1123)
//
// A FAILED APPLY IS REPORTED IN THREE DISTINCT WAYS, because they are three
// different facts: rolled back (the workspace is as it was), rolled back with
// leftovers (named), and "no answer" -- where we do not know, and must not
// reassure.
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { AlertCircle, Loader2 } from 'lucide-react';
import { applyAppTemplate } from '../../api/system';
import TemplateMappingForm from './TemplateMappingForm';
import JobProgress from './JobProgress';
import { useOptions, rolesOption, everyonesNames, applyFailure, jobFailure } from './templateGalleryModel';

const PRIMARY = 'rounded-lg bg-accent px-3 py-2 text-xs font-medium text-accent-fg disabled:opacity-50 min-h-[40px] inline-flex items-center gap-1.5';

function Choice({ checked, onPick, title, hint, value }) {
  return (
    <label className="flex items-start gap-2 cursor-pointer" data-use-choice={value}>
      <input type="radio" name="tpl-use-mode" checked={checked} onChange={() => onPick(value)} className="mt-0.5" />
      <span>
        <span className="block text-xs font-medium text-fg">{title}</span>
        <span className="block text-2xs text-fg-faint leading-snug">{hint}</span>
      </span>
    </label>
  );
}

function Failure({ failure }) {
  const { t } = useTranslation('templates');
  if (!failure) return null;
  return (
    <div className="rounded-xl border border-danger/40 bg-danger/5 p-3 space-y-1" data-apply-failure={failure.rolledBack === true ? 'rolled-back' : 'open'}>
      <div className="flex items-center gap-2 text-xs font-medium text-danger">
        <AlertCircle size={14} /> {t('failed.title')}
      </div>
      {failure.busy && <div className="text-xs text-fg-2">{t('failed.busy')}</div>}
      {!failure.busy && failure.message && <div className="text-xs text-fg-2">{failure.message}</div>}
      {!failure.busy && failure.rolledBack === true && <div className="text-xs text-fg-2">{t('failed.rolledBack')}</div>}
      {failure.leftovers.length > 0 && (
        <div className="text-xs text-fg-2">
          {t('failed.leftovers')}
          {failure.leftovers.map((l, i) => <div key={i}>• {l}</div>)}
        </div>
      )}
    </div>
  );
}

export default function TemplateUsePanel({ card, cards, tableCount, lang, job, follow, onAppApplied, onPageApplied, onOpenCard }) {
  const { t } = useTranslation('templates');
  const opts = useOptions(card, { tableCount, cards });
  const [mode, setMode] = useState('new');             // 'new' | 'mine'
  const [sample, setSample] = useState(null);          // null = follow the default
  const [roles, setRoles] = useState(true);            // T2593: on, where it is possible
  const [pagePick, setPagePick] = useState('');
  const [sending, setSending] = useState(false);
  const busy = sending || !!job;                       // T2593: also when another window started it
  const [failure, setFailure] = useState(null);
  const [mapping, setMapping] = useState(null);        // the page-template card being mapped

  const roleOpt = rolesOption(card);
  const everyones = everyonesNames(card, lang);
  const withRoles = !!roleOpt?.possible && roles;
  const withSample = sample === null ? !!opts.sampleDefault : sample;

  const create = async () => {
    setSending(true); setFailure(null);
    try {
      const last = await follow(() => applyAppTemplate(card.id, { sampleRows: withSample, roles: withRoles, lang }));
      if (!last) return;                               // the window was closed; the server goes on
      if (last.ok) onAppApplied(last); else setFailure(jobFailure(last));
    } catch (e) {
      setFailure(applyFailure(e));
    } finally {
      setSending(false);
    }
  };

  if (opts.mode === 'page-map' || mapping) {
    const target = mapping || card;
    return (
      <div className="space-y-2" data-use-panel="map">
        <div className="text-xs font-medium text-fg">{t('use.heading')}</div>
        <TemplateMappingForm template={target} onApplied={onPageApplied} />
      </div>
    );
  }
  if (opts.mode === 'page-blocked') {
    return (
      <div className="rounded-xl border border-line bg-surface-2 p-3 space-y-2" data-use-panel="blocked">
        <p className="text-xs text-fg-2">{t('use.noTablesForPage')}</p>
        {opts.appInstead && (
          <button onClick={() => onOpenCard(opts.appInstead)} data-use-app-instead={opts.appInstead.id}
            className="text-left text-xs font-medium text-accent-strong hover:underline min-h-[40px]">
            {t('use.appInstead', { name: opts.appInstead.label })}
          </button>
        )}
        <p className="text-2xs text-fg-faint">{t('use.addTableInstead')}</p>
      </div>
    );
  }
  if (opts.mode !== 'app') return null;

  const mappable = (opts.mappablePages || []).map(id => cards.find(c => c.kind === 'page' && c.id === id)).filter(Boolean);
  return (
    <div className="space-y-3" data-use-panel="app">
      <div className="text-xs font-medium text-fg">{t('use.heading')}</div>
      {opts.canUseOwnTables && (
        <div className="space-y-2">
          <Choice value="new" checked={mode === 'new'} onPick={setMode} title={t('use.newTables')} hint={t('use.newTablesHint')} />
          <Choice value="mine" checked={mode === 'mine'} onPick={setMode} title={t('use.myTables')} hint={t('use.myTablesHint')} />
        </div>
      )}
      {mode === 'mine' && opts.canUseOwnTables ? (
        <div className="space-y-2">
          <label className="block">
            <span className="text-xs text-fg-2">{t('use.pickPage')}</span>
            <select value={pagePick || mappable[0]?.id || ''} onChange={e => setPagePick(e.target.value)} data-use-page-pick="1"
              className="mt-1 w-full rounded-lg border border-line bg-surface px-2 py-1.5 text-sm text-fg">
              {mappable.map(c => <option key={c.id} value={c.id}>{c.label}</option>)}
            </select>
          </label>
          <button onClick={() => setMapping(mappable.find(c => c.id === (pagePick || mappable[0]?.id)) || null)}
            data-use-continue="1" className={PRIMARY}>{t('use.continue')}</button>
        </div>
      ) : (
        <>
          <label className="flex items-start gap-2 cursor-pointer">
            <input type="checkbox" checked={withSample} onChange={e => setSample(e.target.checked)}
              data-use-sample="1" className="mt-0.5" />
            <span>
              <span className="block text-xs font-medium text-fg">{t('use.sample')}</span>
              <span className="block text-2xs text-fg-faint leading-snug">{t('use.sampleHint')}</span>
            </span>
          </label>
          {roleOpt && (
            <label className={`flex items-start gap-2 ${roleOpt.possible ? 'cursor-pointer' : 'opacity-60'}`}>
              <input type="checkbox" checked={withRoles} disabled={!roleOpt.possible} onChange={e => setRoles(e.target.checked)}
                data-use-roles={roleOpt.why || '1'} className="mt-0.5" />
              <span>
                <span className="block text-xs font-medium text-fg">{t('use.roles')}</span>
                <span className="block text-2xs text-fg-faint leading-snug">
                  {roleOpt.why === 'owner' ? t('use.rolesOwner') : roleOpt.why === 'full' ? t('use.rolesFull', { need: roleOpt.need, free: roleOpt.free })
                    : t('use.rolesHint', { names: roleOpt.names })}
                </span>
              </span>
            </label>
          )}
          {(card.automationNames || []).length > 0 && (
            <div data-use-automations="1">
              <span className="block text-xs font-medium text-fg">{t('use.automations', { count: card.automationNames.length })}</span>
              {card.automationNames.map(n => <span key={n} className="block text-2xs text-fg-faint leading-snug">• {n}</span>)}
              <span className="block text-2xs text-fg-faint leading-snug">{t('use.automationsHint')}</span>
            </div>
          )}
          {everyones && <p className="text-2xs text-fg-2 leading-snug" data-use-people="1">{t('use.ownPeople', { names: everyones })}</p>}
          <button onClick={create} disabled={busy} data-use-create={card.id} className={PRIMARY}>
            {busy && <Loader2 size={14} className="animate-spin" />}
            {busy ? t('use.creating') : t('use.create')}
          </button>
          <JobProgress job={job} />
          <p className="text-2xs text-fg-faint">{t('use.draftNote')}</p>
        </>
      )}
      <Failure failure={failure} />
    </div>
  );
}
