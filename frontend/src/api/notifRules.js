// SPDX-License-Identifier: AGPL-3.0-or-later
// api/notifRules.js — T1745: the due-date rules the hourly scan reads.
//
// Owner-only server-side (router_notif_rules). The list call takes an OPTIONAL
// tableId: the panel that exists today is per table, but the endpoint answers
// for the whole tenant without one, so a future overview screen needs no new
// route (see the note in router_notif_rules.py about why the screen and the
// API disagree on grain).
import { apiGet, apiPost, apiPatch, apiDelete } from './client';

export const listNotifRules = (tableId = null) =>
  apiGet(`/api/notif-rules${tableId == null ? '' : `?table_id=${tableId}`}`);

export const createNotifRule = (body) => apiPost('/api/notif-rules', body);

/** Partial: send only what changes. The active toggle is one key. */
export const updateNotifRule = (id, body) => apiPatch(`/api/notif-rules/${id}`, body);

export const deleteNotifRule = (id) => apiDelete(`/api/notif-rules/${id}`);
