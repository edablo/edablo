// SPDX-License-Identifier: AGPL-3.0-or-later
// components/ImageDomainsPanel.jsx -- T2385 (the maintainer 2026-12-15): "Allowed image domains" on
// Workspace > API access (owner). One website per line. For those sites our server fetches the
// picture and serves it from our own address, so the page keeps its strict content policy and
// the outside site never sees who looks. See utils/imageDomains.js and backend/image_proxy.py.
import { useEffect, useState } from 'react';
import { apiGet, apiPut } from '../api/client';
import { setImageDomains } from '../utils/imageDomains';

export default function ImageDomainsPanel() {
  const [text, setText] = useState('');
  const [saved, setSaved] = useState('');
  const [msg, setMsg] = useState(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    apiGet('/api/image-domains').then(r => { const t = (r?.domains || []).join('\n'); setText(t); setSaved(t); })
      .catch(() => setMsg({ err: true, text: 'Could not read the list.' }));
  }, []);

  async function save() {
    setBusy(true); setMsg(null);
    try {
      const domains = text.split(/[\n,;\s]+/).map(s => s.trim()).filter(Boolean);
      const r = await apiPut('/api/image-domains', { domains });
      const t = (r?.domains || []).join('\n');
      setText(t); setSaved(t); setImageDomains(r?.domains || []);
      setMsg({ text: 'Saved.' });
    } catch (e) {
      setMsg({ err: true, text: String(e?.message || 'Could not save.').slice(0, 160) });
    } finally { setBusy(false); }
  }

  return (
    <div className="space-y-2">
      <p className="text-xs text-fg-muted leading-relaxed">
        Pictures from these websites can be used in image widgets and cards. Our server fetches them and shows them from this address, so the website never sees who looks at the page. Subdomains are included.
      </p>
      <textarea value={text} onChange={e => setText(e.target.value)} rows={4} placeholder={'images.example.com\ncdn.example.org'}
        className="w-full rounded-lg border border-line bg-surface px-2 py-1.5 text-xs text-fg focus:border-accent focus:outline-none" />
      <div className="flex items-center gap-2">
        <button data-tap onClick={save} disabled={busy || text === saved}
          className="px-3 h-7 rounded-lg text-xs font-medium bg-accent text-accent-fg disabled:opacity-50">{busy ? 'Saving…' : 'Save'}</button>
        {msg && <span className={'text-xs ' + (msg.err ? 'text-danger' : 'text-fg-muted')}>{msg.text}</span>}
      </div>
    </div>
  );
}
