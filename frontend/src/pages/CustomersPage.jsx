// SPDX-License-Identifier: AGPL-3.0-or-later
// pages/CustomersPage.jsx — Customers (EDABLO management tenant, owner-only). (T83-S1)
// The EDABLO control-plane surface for managing the customer roster. Supplies the
// owner + management-tenant gate, page chrome, and a theme-aware palette; the
// read-only roster is CustomersPanel. The nav already hides this entry off the
// EDABLO tenant, but a typed URL still lands here, so the gate is repeated (and
// the /api/customers endpoint is the real server-side guard). Lifecycle /
// provisioning controls arrive in later slices.
import { Building2 } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { ACCENT } from '../constants';
import { isManagementTenant } from '../config/systemSections';
import CustomersPanel from '../components/CustomersPanel';

export default function CustomersPage() {
  const { user } = useAuth();
  const isOwner = user?.real_role === 'owner' || user?.role === 'owner';
  const allowed = isOwner && isManagementTenant(user);

  if (!allowed) {
    return (
      <div className="flex flex-col items-center justify-center h-full gap-3 px-6 text-center" style={{ color: 'var(--fg-faint)' }}>
        <Building2 size={36} style={{ opacity: 0.3 }} />
        <p className="text-sm">Customer management is available to the edablo owner only.</p>
      </div>
    );
  }

  return (
    <div className="h-full overflow-y-auto p-6">
      <div className="max-w-[1400px] mx-auto space-y-4">
        <div className="flex items-center gap-2">
          <Building2 size={20} style={{ color: ACCENT }} />
          <h1 className="text-xl font-semibold" style={{ color: 'var(--fg)' }}>Customers</h1>
        </div>
        <div className="rounded-xl shadow-sm p-5" style={{ background: 'var(--surface, #fff)', border: '1px solid var(--line, #e5e7eb)' }}>
          <CustomersPanel />
        </div>
      </div>
    </div>
  );
}
