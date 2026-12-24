// SPDX-License-Identifier: AGPL-3.0-or-later
// api/comments.js — T36 (record comments + @mentions).
// The thread reads the list here; the live nudge arrives on
// /api/comments/stream?table_id=&row_id= (EventSource, opened in
// CommentsWidget), never through this module.
import { apiGet, apiPost, apiPatch, apiDelete } from './client';

// SSE-triggered refetch — a transient miss must not raise the full-screen
// offline overlay (that belongs to the /api/health poll).
// The newest 500, `more` = there are older ones. `commentId` (T2578) = that one and its answers.
export const listComments = (tableId, rowId, commentId = null) =>
  apiGet(`/api/comments?table_id=${encodeURIComponent(tableId)}&row_id=${encodeURIComponent(rowId)}`
    + (commentId == null ? '' : `&comment_id=${encodeURIComponent(commentId)}`), { noOfflineReport: true });

export const addComment = (tableId, rowId, body) =>
  apiPost('/api/comments', { table_id: Number(tableId), row_id: Number(rowId), body });

export const editComment = (id, body) => apiPatch(`/api/comments/${id}`, { body });

export const resolveComment = (id, resolved) =>
  apiPost(`/api/comments/${id}/resolve`, { resolved: !!resolved });

export const deleteComment = (id) => apiDelete(`/api/comments/${id}`);
