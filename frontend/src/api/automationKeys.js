// SPDX-License-Identifier: AGPL-3.0-or-later
// api/automationKeys.js — T852 automation keys (owner-only management).
// The keys authenticate /api/automation/public-links via X-Automation-Key.
import { apiGet, apiPost } from './client';

export const listAutomationKeys  = () => apiGet('/api/automation-keys');
export const createAutomationKey = (label) => apiPost('/api/automation-keys', { label });
export const revokeAutomationKey = (id) => apiPost(`/api/automation-keys/${id}/revoke`);
