// SPDX-License-Identifier: AGPL-3.0-or-later
// pages/IntegrationsPage.jsx -- Workspace > Integrations (T2357, epic T719). Owner of a
// SELF-HOSTED installation only.
//
// What this screen is for: which outside services are connected, which are not, and how to
// connect them. It never shows or takes a key: they live in the .env of the server
// (backend/integrations.py sends names and states, nothing else).
import { useEffect, useState } from 'react';
import { BookOpen, Bot, Box, ExternalLink, FileSpreadsheet, FileText, Mail, MapPin, MessageCircle, Plug, Route, Satellite, TriangleAlert, Workflow } from 'lucide-react';
import { Link } from 'react-router-dom';
import { ACCENT } from '../constants';
import { useAuth } from '../context/AuthContext';
import { apiGet, apiPost } from '../api/client';
import { isInstallationAdmin } from '../config/systemSections';
import CopyBtn from '../components/CopyBtn';

// `off` says what happens without the service; `builtin` what the free public server in use
// means and what is sent to it; `anchor` = its section in the manual chapter.
const ABOUT = {
  satellite: { Icon: Satellite, label: 'Satellite maps', anchor: 'satellite-maps',
    what: 'Satellite imagery on every map, from Esri or Google Map Tiles. Free up to a monthly allowance.',
    off: 'Without it maps show OpenStreetMap only and the satellite switch is hidden.',
    links: [['ArcGIS Location Platform', 'https://location.arcgis.com'], ['Google Cloud Console', 'https://console.cloud.google.com/apis/library/tile.googleapis.com']] },
  geocoding: { Icon: MapPin, label: 'Address search', anchor: 'address-search',
    what: 'Finds a place on the map from an address. Works at once with the free public server; a key or an own server is faster.',
    builtin: 'The addresses people search for are sent to public servers of OpenStreetMap (Nominatim, Photon).',
    links: [['LocationIQ', 'https://locationiq.com/'], ['Geoapify', 'https://www.geoapify.com/']] },
  routing: { Icon: Route, label: 'Driving routes', anchor: 'driving-routes',
    what: 'Orders stops and draws the route. For daily work run your own route server, included in the installation.',
    builtin: 'The public demo server is only for trying out: it limits use and may stop at any time. The coordinates of your stops are sent to it.',
    links: [['OSRM', 'https://project-osrm.org/']] },
  ai: { Icon: Bot, label: 'AI', anchor: 'ai',
    what: 'AI features, on your own Anthropic API key. Paid by use.',
    off: 'Without it AI features are off and everything else works.',
    links: [['Anthropic Console', 'https://console.anthropic.com/settings/keys']] },
  mail: { Icon: Mail, label: 'Mail (SMTP)', anchor: 'e-mail', test: 'Send test email',
    what: 'Invitations, password resets and notifications, sent over your SMTP server (Gmail, Microsoft 365, your hosting) or through a webhook you run.',
    off: 'Without it nothing is mailed: copy invitation and password links in Workspace, Users.' },
  n8n: { Icon: Workflow, label: 'n8n and webhook buttons', anchor: 'n8n',
    what: 'Buttons on pages and records call your workflows. Only the hosts you list may be called.',
    off: 'Without it a webhook button answers that its host is not allowed.',
    links: [['n8n', 'https://docs.n8n.io/hosting/']] },
  telegram: { Icon: MessageCircle, label: 'Telegram alerts', anchor: 'telegram-alerts',
    what: 'Security alerts in a Telegram chat: many failed sign-ins, new owner rights. Free.',
    off: 'Without it these alerts are not sent.',
    links: [['BotFather', 'https://t.me/BotFather']] },
  pdf: { Icon: FileText, label: 'PDF export', anchor: 'pdf-export',
    what: 'Saves pages and records as PDF, with a service included in the installation.',
    off: 'Without it PDF export answers that it is not available. To switch it on, add pdf to COMPOSE_PROFILES.' },
  office: { Icon: FileSpreadsheet, label: 'Office previews', anchor: 'office-previews',
    what: 'Opens Word, Excel, PowerPoint and OpenDocument files in the browser, with a service included in the installation. Up to 1 GB of memory.',
    off: 'Without it these files show an icon and are downloaded. To switch it on, add office to COMPOSE_PROFILES.' },
  cad: { Icon: Box, label: 'Large 3D models', anchor: 'large-3d-models',
    what: 'Opens STEP files larger than 20 MB, with a service included in the installation. Up to 2 GB of memory while it converts a model.',
    off: 'Without it STEP files up to 20 MB open and larger ones are downloaded. To switch it on, add cad to COMPOSE_PROFILES.' },
  errors: { Icon: TriangleAlert, label: 'Error tracking', anchor: 'error-tracking',
    what: 'Sends server errors to your own GlitchTip or Sentry project.',
    off: 'Without it errors are only in the log of the panel.' },
};

const STATES = {
  on:      { label: 'Configured',     cls: 'text-success bg-success-bg' },
  builtin: { label: 'Public server',  cls: 'text-fg-2 bg-surface-2' },
  partial: { label: 'Incomplete',     cls: 'text-warn bg-warn-bg' },
  off:     { label: 'Not configured', cls: 'text-fg-muted bg-surface-2' },
};

const EXT = 'inline-flex items-center gap-1 text-xs text-accent-strong hover:underline';

function Ext({ href, children, Icon = ExternalLink }) {
  return <a href={href} target="_blank" rel="noopener noreferrer" className={EXT}><Icon size={12} />{children}</a>;
}

function Row({ item, docs }) {
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState(null);
  const about = ABOUT[item.id];
  if (!about) return null;
  const { Icon } = about;
  const state = STATES[item.state] || STATES.off;

  const test = async () => {
    setBusy(true); setResult(null);
    try { setResult(await apiPost(`/api/integrations/${item.id}/test`, {})); }
    catch (e) { setResult({ ok: false, message: e?.message || 'The test could not be run.' }); }
    finally { setBusy(false); }
  };

  return (
    <div data-integration={item.id} data-state={item.state} className="flex items-start gap-3 py-4 border-t border-line first:border-t-0 first:pt-0 last:pb-0">
      <Icon size={18} className="shrink-0 mt-0.5 text-fg-muted" />
      <div className="min-w-0 flex-1 space-y-1">
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="text-sm font-semibold text-fg">{about.label}</h2>
          <span className={`text-2xs font-medium rounded-full px-2 py-0.5 ${state.cls}`}>{state.label}</span>
          {item.using && <span className="text-2xs text-fg-faint break-all">{item.using}</span>}
        </div>
        <p className="text-xs text-fg-2">{about.what}</p>
        {item.state === 'off' && about.off && <p className="text-xs text-fg-muted">{about.off}</p>}
        {item.state === 'builtin' && about.builtin && <p data-public-note={item.id} className="text-xs text-warn">{about.builtin}</p>}
        {item.missing.length > 0 && (
          <p className="text-xs text-fg-2">
            Set in <span className="font-mono">.env</span>:{' '}
            {item.missing.map((n, i) => <span key={n}>{i > 0 && ', '}<span className="font-mono break-all">{n}</span></span>)}
          </p>
        )}
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 pt-1">
          <Ext href={`${docs}#${about.anchor}`} Icon={BookOpen}>How to connect</Ext>
          {(about.links || []).map(([label, href]) => <Ext key={href} href={href}>{label}</Ext>)}
        </div>
        {result && (
          <p data-test-result={result.ok ? 'ok' : 'failed'} role="status"
             className={`text-xs ${result.ok ? 'text-success' : 'text-danger'}`}>{result.message}</p>
        )}
      </div>
      {item.testable && (
        <button type="button" onClick={test} disabled={busy}
                className="shrink-0 px-3 py-1.5 text-xs rounded-lg border border-line text-fg-2 hover:bg-surface-2 disabled:opacity-60">
          {busy ? 'Testing…' : (about.test || 'Test')}
        </button>
      )}
    </div>
  );
}

function Address({ label, hint, value }) {
  return (
    <div className="space-y-1">
      <p className="text-xs text-fg-2"><span className="font-medium text-fg">{label}</span> {hint}</p>
      <div className="flex items-center gap-2">
        <code className="min-w-0 flex-1 px-3 py-1.5 rounded-lg text-xs break-all bg-surface-2 border border-line text-fg">{value}</code>
        <CopyBtn value={value} />
      </div>
    </div>
  );
}

const CARD = 'rounded-xl shadow-sm p-5 bg-surface border border-line';

export default function IntegrationsPage() {
  const { user } = useAuth();
  const isOwner = user?.real_role === 'owner' || user?.role === 'owner';
  const single = isInstallationAdmin(user);   // T2358: the one company's owner, or the operator
  const [data, setData] = useState(null);
  const [err, setErr] = useState('');

  useEffect(() => {
    if (!isOwner || !single) return undefined;
    let alive = true;
    apiGet('/api/integrations')
      .then((d) => { if (alive) setData(d); })
      .catch((e) => { if (alive) setErr(e?.message || 'Could not load the integrations.'); });
    return () => { alive = false; };
  }, [isOwner, single]);

  if (!isOwner || !single) {
    return (
      <div className="flex flex-col items-center justify-center h-full text-fg-faint gap-3 px-6 text-center">
        <Plug size={36} style={{ opacity: 0.3 }} />
        <p className="text-sm">{single ? 'This page is available to workspace owners only.' : 'This page is part of self-hosted installations only.'}</p>
      </div>
    );
  }

  const adr = data?.addresses;
  return (
    <div className="h-full overflow-y-auto p-6">
      <div className="max-w-3xl mx-auto space-y-4">
        <div className="flex items-center gap-2">
          <Plug size={20} style={{ color: ACCENT }} />
          <h1 className="text-xl font-semibold text-fg">Integrations</h1>
        </div>
        <p className="text-sm text-fg-2">
          Outside services this installation can use. All are optional. Keys are set in the{' '}
          <span className="font-mono">.env</span> file on the server, followed by{' '}
          <span className="font-mono">sudo docker compose up -d</span>; this page never shows them.
        </p>

        {err && <p className="text-sm text-danger">{err}</p>}
        {!data && !err && <p className="text-sm text-fg-faint">Loading…</p>}

        {data && (
          <>
            <div className={CARD}>
              {data.items.map((item) => <Row key={item.id} item={item} docs={data.docs} />)}
            </div>

            <div className={`${CARD} space-y-4`} data-n8n-addresses="1">
              <h2 className="text-sm font-semibold text-fg">Addresses for your n8n workflows</h2>
              {adr.records ? (
                <>
                  <Address label="Records" hint="Read and write rows. Needs a personal token." value={adr.records} />
                  <Address label="Public form links" hint="Create links to forms. Needs an automation key." value={adr.form_links} />
                </>
              ) : (
                <p className="text-xs text-warn">Set <span className="font-mono">EDABLO_PUBLIC_URL</span> in .env to see the addresses.</p>
              )}
              <Address label="Secret header" hint="edablo sends N8N_WEBHOOK_SECRET in this header. Check it in your workflow." value={adr.secret_header} />
              <div className="flex flex-wrap gap-x-4 gap-y-1">
                <Link to="/workspace/api-access" className={EXT}>Tokens and keys</Link>
                <Link to="/workspace/webhooks" className={EXT}>Table webhooks</Link>
                <Ext href={`${data.docs}#n8n`} Icon={BookOpen}>Example, step by step</Ext>
              </div>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
