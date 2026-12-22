// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/useRawAccess.js — Raw Data access gate (client mirror).
// Option A (2026-06): Raw Data is a BUILDER surface. Browsing raw tables and
// editing the schema track the `designer` capability (owner => designer,
// developer => designer), NOT business roles — a plain technician/office user
// never sees raw data. Access is derived from the user's capability and
// suppressed under View-As, so an owner previewing a role sees that role's
// (non-builder) experience.
//   canBrowse — Sidebar Database icon + /workspace/databases + /api/raw reads
//   canEdit   — schema-edit surfaces (+ Add field / + New table / table menu /
//               "Edit field…" in the column popover) AND, since T1151, deleting
//               fields and tables (the maintainer, 2026-08-26).
//
// T1151: the two sentences that used to stand here — "there is no per-tenant
// grant config any more" and "the server enforces the same" — were BOTH untrue
// from the day they were written, and stayed untrue for two months. The server
// gates (tenant_settings.can_browse_raw / can_edit_schema) were still on the
// pre-capability role lists, so on a tenant with an empty raw_data_roles (the
// default) a non-owner designer got this page rendered and every /api/raw call
// refused. They became true when the server was moved onto the capability rather
// than the comment being softened — and fully true in T1568, which deleted the
// role lists that T1151 had left in the OR as a migration cushion. If you change
// this hook, change those two functions in the same commit: a client mirror that
// drifts from its server gate does not fail loudly, it renders a wall of 403s.
import { canEditInterface } from '../utils/roles';
import { usePreview } from '../context/PreviewContext';

export default function useRawAccess(user) {
  const { previewMode } = usePreview() ?? {};
  // Builder capability, suppressed while an owner is previewing a role (View-As)
  // so the preview reflects that role's non-builder experience. `loaded` stays
  // true for callers that gated on the old async fetch — access is synchronous now.
  const builder = canEditInterface(user, previewMode);
  return { loaded: true, canBrowse: builder, canEdit: builder };
}
