// SPDX-License-Identifier: AGPL-3.0-or-later
// api/personalTokens.js — T2100: personal access tokens (T1840/T2072), owner-only.
// List + revoke from the panel; minting stays on the server CLI (edablo-pat).
import { apiGet, apiDelete } from './client';

export const listPersonalTokens  = () => apiGet('/api/personal-tokens');
export const revokePersonalToken = (id) => apiDelete(`/api/personal-tokens/${encodeURIComponent(id)}`);
