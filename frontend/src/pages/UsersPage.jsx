// SPDX-License-Identifier: AGPL-3.0-or-later
// pages/UsersPage.jsx — Workspace > Users (owner-only).
// Admin page for who can sign in to this workspace: user accounts (create /
// role / password / email / activate-deactivate), per-user sidebar section
// visibility, and tenant provisioning. Moved here out of the Settings modal so
// all owner data/admin lives under the Workspace section.
// Backed by /api/provision/* and /api/sidebar/* (owner-gated server-side).
import { ACCENT } from '../constants';
import { Users as UsersIcon } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import UserAccountsPanel from '../components/UserAccountsPanel';
import TwoFactorPolicyPanel from '../components/TwoFactorPolicyPanel';   // T2365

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

export default function UsersPage() {
  const { user } = useAuth();
  const isOwner = user?.real_role === 'owner' || user?.role === 'owner';

  if (!isOwner) {
    return (
      <div className="flex flex-col items-center justify-center h-full text-fg-faint gap-3 px-6 text-center">
        <UsersIcon size={36} style={{ opacity: 0.3 }} />
        <p className="text-sm">This page is available to workspace owners only.</p>
      </div>
    );
  }

  return (
    <div className="h-full overflow-y-auto p-6">
      <div className="max-w-3xl mx-auto space-y-4">
        <div className="flex items-center gap-2">
          <UsersIcon size={20} style={{ color: ACCENT }} />
          <h1 className="text-xl font-semibold" style={{ color: 'var(--fg)' }}>Users</h1>
        </div>

        <Section title="User accounts">
          <UserAccountsPanel selfEmail={user?.email ?? user?.login ?? ''} />
        </Section>

        <Section title="Require two-factor sign-in">
          <TwoFactorPolicyPanel isDevTenant={!!user?.is_dev_tenant} />
        </Section>

        {/* T83-S5: the operator-only "Create new tenant" section lived here.
            Provisioning is a control-plane action and now belongs to the edablo
            tenant's Customers tab (POST /api/customers) -- no password is ever
            set for the customer's owner; they activate via an invite link. */}
      </div>
    </div>
  );
}
