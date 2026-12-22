// SPDX-License-Identifier: AGPL-3.0-or-later
// components/InstallationMode.jsx -- T2358 (epic T719): Settings > About, "Installation".
//
// Self-hosted only, and only for the installation's admin (isInstallationAdmin; the
// server decides again: GET /api/installation is 404 for anybody else). Shows whether
// the installation serves one company or many, and -- for one company -- the switch to
// many. What the switch does is backend/installation.py; this screen says it BEFORE the
// click: which address the company moves to, which one becomes the operator's panel,
// and that there is no way back. One tick arms the button.
//
// T2361: the panel copies the whole database before it changes anything, so the switch
// runs in the background and this screen polls its progress. The poll carries the job
// id instead of a session: after the switch this address is the operator's panel.
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useAuth } from '../context/AuthContext';   // T2448: the sign-in hint names the signed-in person, not an address from the job
import { apiGet, apiPost } from '../api/client';
import { ACCENT } from '../constants';

const row = 'flex items-center justify-between py-1.5 gap-4';

export default function InstallationMode({ P }) {
  const { t } = useTranslation('settings');
  const { user: authUser } = useAuth();
  const [info, setInfo] = useState(null);
  const [open, setOpen] = useState(false);
  const [want, setWant] = useState(false);
  const [jobId, setJobId] = useState('');
  const [job, setJob] = useState(null);
  const [starting, setStarting] = useState(false);
  const [err, setErr] = useState('');
  const [done, setDone] = useState(null);
  const [name, setName] = useState('');

  useEffect(() => {
    let alive = true;
    apiGet('/api/installation', { noOfflineReport: true })
      .then((d) => {
        if (!alive) return;
        setInfo(d);
        setName(d?.company_subdomain || '');
        if (d?.switch_job) { setJobId(d.switch_job); setOpen(true); }
      })
      .catch(() => {});   // not this installation's admin, or an older server: show nothing
    return () => { alive = false; };
  }, []);

  useEffect(() => {
    if (!jobId) return undefined;
    let alive = true;
    let timer = null;
    let misses = 0;
    const poll = async () => {
      try {
        const j = await apiGet(`/api/installation/switch-job/${jobId}`, { noOfflineReport: true });
        if (!alive) return;
        misses = 0;
        setJob(j);
        if (j.state === 'done') { setDone(j.result); setJobId(''); return; }
        if (j.state === 'failed') { setErr(j.error || t('installation.failed')); setJobId(''); return; }
      } catch {
        if (!alive) return;
        misses += 1;
        if (misses >= 10) { setErr(t('installation.lost')); setJobId(''); return; }
      }
      timer = setTimeout(poll, 1000);
    };
    poll();
    return () => { alive = false; clearTimeout(timer); };
  }, [jobId, t]);

  if (!info) return null;
  const single = info.mode === 'single';
  // the company's address label: what the server accepts (a-z, 0-9, hyphen)
  const label = name.trim().toLowerCase();
  const labelOk = /^[a-z0-9]([a-z0-9-]*[a-z0-9])?$/.test(label) && label.length >= 2;
  const addressAfter = (info.company_address_template || '').replace('{name}', label || '...');
  const busy = starting || !!jobId;
  const armed = want && labelOk && !busy;
  const copying = job?.phase !== 'switch';
  const percent = job?.tables_total ? Math.min(100, Math.round((job.tables_done / job.tables_total) * 100)) : 0;

  const doSwitch = async () => {
    setStarting(true); setErr(''); setJob(null);
    try {
      const r = await apiPost('/api/installation/switch-to-many', { confirm: true, subdomain: label });
      setJobId(r.job);
    } catch (e) {
      setErr(e?.message || t('installation.failed'));
    } finally {
      setStarting(false);
    }
  };

  const Line = ({ label, value, mono, testid }) => (
    <div className={row}>
      <span className="text-xs opacity-60" style={{ color: P.text }}>{label}</span>
      <span className={`text-xs font-medium ${mono ? 'font-mono' : ''}`} data-testid={testid}
            style={{ color: P.text, textAlign: 'right', wordBreak: 'break-all' }}>{value}</span>
    </div>
  );

  return (
    <div data-testid="installation-mode" style={{ marginTop: 20, paddingTop: 16, borderTop: `1px solid ${P.border}` }}>
      <p className="text-2xs uppercase tracking-wide font-semibold mb-3 opacity-50" style={{ color: P.text }}>
        {t('installation.title')}
      </p>
      <Line label={t('installation.mode')} testid="installation-mode-value"
            value={single && !done ? t('installation.one') : t('installation.many')} />
      {!single && <Line label={t('installation.domain')} value={info.domain} mono />}
      {!single && <Line label={t('installation.companies')} value={String(info.companies ?? 0)} />}

      {done && (
        <div className="text-xs mt-3 p-3 rounded-lg bg-surface-2" data-testid="installation-switched" style={{ color: P.text }}>
          <p className="font-medium mb-2">{t('installation.doneTitle')}</p>
          <p className="mb-1">{t('installation.doneCompany')}{' '}
            <a className="font-mono underline" href={done.company_address}>{done.company_address}</a></p>
          <p className="mb-1">{t('installation.doneOperator')}{' '}
            <a className="font-mono underline" href={done.operator_address}>{done.operator_address}</a></p>
          <p className="opacity-70">{t('installation.doneSignIn', { email: authUser?.email || '' })}</p>
          {done.database_copy && (
            <p className="opacity-70 mt-1">{t('installation.doneCopy')}{' '}
              <span className="font-mono" data-testid="installation-copy-path"
                    style={{ wordBreak: 'break-all' }}>{done.database_copy}</span></p>
          )}
        </div>
      )}

      {single && !done && !open && (
        <div className="mt-2">
          <button
            data-testid="installation-switch-open"
            disabled={!info.can_switch}
            onClick={() => setOpen(true)}
            className="px-3 py-1.5 text-xs rounded-lg"
            style={{ border: `1px solid ${P.border}`, background: 'transparent', color: P.text,
                     cursor: info.can_switch ? 'pointer' : 'not-allowed', opacity: info.can_switch ? 1 : 0.5 }}
          >
            {t('installation.switch')}
          </button>
          <p className="text-2xs opacity-50 mt-2" style={{ color: P.text }}>{t('installation.switchHint')}</p>
        </div>
      )}

      {single && !done && open && (
        <div className="text-xs mt-3 p-3 rounded-lg bg-surface-2" data-testid="installation-switch-panel" style={{ color: P.text }}>
          <p className="font-medium mb-2">{t('installation.confirmTitle')}</p>
          <ul className="mb-3" style={{ listStyle: 'disc', paddingLeft: 18 }}>
            <li className="mb-1">{t('installation.willCompany', { name: info.company_name })}{' '}
              <span className="font-mono" data-testid="installation-address-after">{addressAfter}</span></li>
            <li className="mb-1">{t('installation.willOperator')}{' '}
              <span className="font-mono">{info.operator_address_after}</span></li>
            <li className="mb-1">{t('installation.willDns', { domain: info.domain })}</li>
            <li className="mb-1">{t('installation.willKeep')}</li>
            <li>{t('installation.noWayBack')}</li>
          </ul>
          <label className="flex items-center gap-2 mb-3">
            <span className="opacity-70">{t('installation.addressName')}</span>
            <input
              data-testid="installation-subdomain"
              value={name}
              onChange={(e) => setName(e.target.value)}
              className="px-2 py-1 text-xs rounded-lg font-mono bg-surface"
              style={{ border: `1px solid ${P.border}`, color: P.text, width: 180 }}
              spellCheck={false} autoCapitalize="none" autoCorrect="off"
            />
            {!labelOk && <span className="text-danger">{t('installation.addressNameBad')}</span>}
          </label>
          {!info.domain_configured && (
            <p className="mb-3 text-warn">{t('installation.noDomain', { domain: info.domain })}</p>
          )}
          <p className="mb-1.5" data-testid="installation-copy-note">{t('installation.copyNote')}</p>
          <p className="mb-3 opacity-70">{t('installation.backupAdvice')}</p>
          <label className="flex items-start gap-2 mb-3" style={{ cursor: 'pointer' }}>
            <input type="checkbox" data-testid="installation-tick-want" checked={want}
                   onChange={(e) => setWant(e.target.checked)} style={{ marginTop: 2 }} />
            <span>{t('installation.tickWant')}</span>
          </label>
          {busy && job && (
            <div className="mb-3" data-testid="installation-progress" aria-live="polite">
              <p className="mb-1">
                {copying
                  ? (job.tables_total
                      ? t('installation.copying', { done: job.tables_done, total: job.tables_total,
                                                    size: (job.bytes / 1048576).toFixed(1) })
                      : t('installation.copyStart'))
                  : t('installation.switching')}
              </p>
              <div className="rounded-lg overflow-hidden" style={{ height: 6, background: P.border }}>
                <div style={{ height: '100%', width: `${copying ? percent : 100}%`, background: ACCENT }} />
              </div>
            </div>
          )}
          {err && <p className="mb-2 text-danger" data-testid="installation-error">{err}</p>}
          <div className="flex items-center gap-2">
            <button
              data-testid="installation-switch-confirm"
              disabled={!armed}
              onClick={doSwitch}
              className="px-3 py-1.5 text-xs rounded-lg"
              style={{ background: ACCENT, color: 'var(--accent-fg)', border: 'none',
                       cursor: armed ? 'pointer' : 'not-allowed', opacity: armed ? 1 : 0.5 }}
            >
              {busy ? t('installation.switching') : t('installation.confirm')}
            </button>
            <button
              disabled={busy}
              onClick={() => { setOpen(false); setWant(false); setErr(''); }}
              className="px-3 py-1.5 text-xs rounded-lg"
              style={{ border: `1px solid ${P.border}`, background: 'transparent', color: P.text,
                       cursor: busy ? 'not-allowed' : 'pointer', opacity: busy ? 0.5 : 1 }}
            >
              {t('installation.cancel')}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
