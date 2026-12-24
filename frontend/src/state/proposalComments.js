// SPDX-License-Identifier: AGPL-3.0-or-later
// state/proposalComments.js -- T2578: the comment steps of a proposal and their Undo.
//   comment.create   -> comment.delete {tableId,rowId,commentId}: only while nobody edited it
//                       or answered it; a notification it sent is not taken back
//   comment.resolve  -> comment.set_resolved {tableId,rowId,commentId,resolved}
// Reads and writes go through the comments' own routes with this person's session.
import { apiPost, apiDelete } from '../api/client';
import { buildUrl } from './proposalOps';
import { reading, outcomeUnknown, thread, commentUndoBlocked } from './proposalProbe';

const resolveUrl = '/api/comments/{comment_id}/resolve';

/** One inverse of a comment step. A comment that is gone needs no Undo. */
export async function runCommentInverse(inv, headers) {
  const blocked = await commentUndoBlocked(inv);
  if (blocked) throw blocked;
  const now = (await thread(inv.tableId, inv.rowId, inv.commentId)).find(c => c.id === inv.commentId);
  if (!now || (inv.kind === 'comment.set_resolved' && now.resolved === !!inv.resolved)) return { unchanged: true };
  if (inv.kind === 'comment.delete') return apiDelete(`/api/comments/${inv.commentId}`, undefined, { headers });
  return apiPost(buildUrl({ kind: inv.kind, endpoint: resolveUrl, target: inv }), { resolved: !!inv.resolved }, { headers });
}

export async function execCommentCreate(op, ctx = {}) {
  const { tableId, rowId } = op.target;
  // Read first: when the answer to the post is lost, a new comment with this text tells that it landed.
  const before = new Set((await reading(() => thread(tableId, rowId))).map(c => c.id));
  let made;
  try {
    made = (await apiPost(buildUrl(op), op.payload, { headers: ctx.headers }))?.comment;
  } catch (e) {
    if (!outcomeUnknown(e)) throw e;
    const now = await thread(tableId, rowId).catch(() => []);
    made = now.find(c => !before.has(c.id) && c.body === op.payload.body);
    if (!made) throw e;
  }
  if (made?.id == null) throw new Error('The comment was not posted (no comment id came back)');
  const inverse = { kind: 'comment.delete', tableId, rowId, commentId: made.id };
  return {
    result: made, inverse, undo: () => runCommentInverse(inverse, ctx.headers),
    // Posting it again would notify the people again.
    redo: () => { throw new Error('A comment is not posted a second time. Ask for it again.'); },
  };
}

export async function execCommentResolve(op, ctx = {}) {
  const { tableId, rowId, commentId } = op.target;
  const go = () => apiPost(buildUrl(op), op.payload, { headers: ctx.headers });
  try {
    await go();
  } catch (e) {
    const now = outcomeUnknown(e) ? await thread(tableId, rowId, commentId).catch(() => []) : [];
    if (now.find(c => c.id === commentId)?.resolved !== op.payload.resolved) throw e;
  }
  const inverse = { kind: 'comment.set_resolved', tableId, rowId, commentId, resolved: !op.payload.resolved };
  return { result: { commentId }, inverse, undo: () => runCommentInverse(inverse, ctx.headers), redo: go };
}
