// SPDX-License-Identifier: AGPL-3.0-or-later
// api/notifications.js — T49 (in-app notifications).
// The bell reads the list here; the live nudge arrives on /api/notifications/stream
// (EventSource, opened in NotificationsPanel), never through this module.
import { apiGet, apiPost, apiPut } from './client';

// Background poll / SSE-triggered refetch — a transient miss must not raise the
// full-screen offline overlay (that belongs to the /api/health poll).
// SIGNATURE (T49 hotfix): (unreadOnly, limit) — mirrors the backend's
// list_notifications(unread_only, limit). The panel calls
// getNotifications(false, 30); the old one-arg form sent limit=false -> 422 on
// every bell poll.
export const getNotifications = (unreadOnly = false, limit = 30) =>
  apiGet(`/api/notifications?unread_only=${unreadOnly ? 'true' : 'false'}&limit=${limit}`, { noOfflineReport: true });

export const markNotificationRead = (id) => apiPost(`/api/notifications/${id}/read`);
export const markAllNotificationsRead = () => apiPost('/api/notifications/read-all');

// T49 S6 — the caller's own e-mail prefs ({email_enabled, muted_kinds}).
export const getNotifPrefs = () => apiGet('/api/notifications/prefs', { noOfflineReport: true });
export const setNotifPrefs = (patch) => apiPut('/api/notifications/prefs', patch);
