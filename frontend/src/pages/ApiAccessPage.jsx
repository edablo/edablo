// SPDX-License-Identifier: AGPL-3.0-or-later
// pages/ApiAccessPage.jsx — Workspace > API access (owner-only).
// Self-service Baserow API tokens: the owner mints a native, workspace-scoped
// Baserow database token here and pastes it straight into n8n's native Baserow
// node — read+write on this tenant's own tables, without ever touching Baserow's
// UI. The secret lives in Baserow; the panel keeps only an id (to revoke) +
// metadata. Backed by /api/tokens (owner-gated server-side). T97.
import { ACCENT } from '../constants';
import { KeyRound } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import ApiTokensPanel from '../components/ApiTokensPanel';
import AutomationKeysPanel from '../components/AutomationKeysPanel';
import PersonalTokensPanel from '../components/PersonalTokensPanel';
import ImageDomainsPanel from '../components/ImageDomainsPanel';   // T2385

function Section({ title, children }) {
  return (
    <div className="rounded-xl shadow-sm p-5"
         style={{ background: 'var(--surface, #fff)', border: '1px solid var(--line, #e5e7eb)' }}>
      <p className="text-2xs uppercase tracking-wide font-semibold mb-3"
         style={{ color: 'var(--fg-muted)' }}>{title}</p>
      {children}
    </div>
  );
}

export default function ApiAccessPage() {
  const { user } = useAuth();
  const isOwner = user?.real_role === 'owner' || user?.role === 'owner';

  if (!isOwner) {
    return (
      <div className="flex flex-col items-center justify-center h-full text-fg-faint gap-3 px-6 text-center">
        <KeyRound size={36} style={{ opacity: 0.3 }} />
        <p className="text-sm">This page is available to workspace owners only.</p>
      </div>
    );
  }

  return (
    <div className="h-full overflow-y-auto p-6">
      <div className="max-w-3xl mx-auto space-y-4">
        <div className="flex items-center gap-2">
          <KeyRound size={20} style={{ color: ACCENT }} />
          <h1 className="text-xl font-semibold" style={{ color: 'var(--fg)' }}>API access</h1>
        </div>

        <Section title="Baserow API token (for n8n)">
          <ApiTokensPanel />
        </Section>

        <Section title="Personal tokens (assistant connectors)">
          <PersonalTokensPanel />
        </Section>

        <Section title="Automation keys (public form links)">
          <AutomationKeysPanel />
        </Section>

        <Section title="Allowed image domains">
          <ImageDomainsPanel />
        </Section>
      </div>
    </div>
  );
}
