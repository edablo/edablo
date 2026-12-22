// SPDX-License-Identifier: AGPL-3.0-or-later
// api/uiPrefs.js -- T1526: the caller's own UI settings, stored on the ACCOUNT.
//
// the maintainer's decision 2026-09-06: the widget picker's favourites live on the server,
// not in localStorage, so they reach his other devices. This module is generic on
// purpose -- favourites is one key, and the next per-user setting is another.
//
// `noOfflineReport` on the read: these are a convenience, and a transient miss
// must not raise the full-screen offline overlay (the /api/health poll owns that).
import { apiGet, apiPut } from './client';

export const getUiPrefs = () => apiGet('/api/ui-prefs', { noOfflineReport: true });
export const setUiPref = (key, value) => apiPut(`/api/ui-prefs/${encodeURIComponent(key)}`, { value });
