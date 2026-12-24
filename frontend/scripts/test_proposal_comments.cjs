// SPDX-License-Identifier: AGPL-3.0-or-later
// frontend/scripts/test_proposal_comments.cjs -- T2578: a proposal that writes, answers or
// resolves a comment, on the real executors and inverses with a fake thread.
// Run: node frontend/scripts/test_proposal_comments.cjs
const path = require('path');
const { loadModule } = require('./src_module.cjs');
const SRC = path.join(__dirname, '..', 'src');
let pass = 0, fail = 0;
const check = (name, cond, d) => { cond ? pass++ : fail++; console.log((cond ? 'PASS ' : 'FAIL ') + name + (cond ? '' : ' -- ' + JSON.stringify(d))); };

let thread, log, lost;
const reset = () => { thread = [{ id: 5, body: 'old', resolved: false, edited_at: null, parent_comment_id: null }]; log = []; lost = null; };
// As the route: the newest 500, or one comment with its answers.
const listed = (u) => {
  const one = Number(new URL(u, 'http://x').searchParams.get('comment_id')) || null;
  const mine = thread.filter(c => !one || c.id === one || c.parent_comment_id === one).map(c => ({ ...c }));
  return { items: mine.slice(-500), more: mine.length > 500 };
};
const timeout = () => Object.assign(new Error('t'), { isTimeout: true });
const ops = loadModule(path.join(SRC, 'state/proposalOps.js'), { inject: {} });
const M = loadModule(path.join(SRC, 'state/proposalApply.js'), { inject: {
  undoStore: { recordAction: () => {} },
  assertOpAllowed: ops.assertOpAllowed, assertHighRiskAlone: ops.assertHighRiskAlone, buildUrl: ops.buildUrl,
  provenanceHeaders: () => ({ 'X-Edablo-Origin': 'ai' }), proposalLabel: () => 'AI',
  apiGet: async (u) => (u.startsWith('/api/comments?') ? listed(u) : {}),
  apiPatch: async () => ({}), apiPut: async () => ({}), putFieldMeta: async () => ({}),
  apiPost: async (url, body, o) => {
    log.push(['POST', url, o?.headers?.['X-Edablo-Origin']]);
    if (lost === 'before') throw timeout();
    let r = { ok: true };
    if (url === '/api/comments') {
      const c = { id: 100 + thread.length, body: body.body, resolved: false, edited_at: null, parent_comment_id: body.parent_comment_id ?? null };
      thread.push(c); r = { ok: true, comment: c };
    } else thread.find(c => url === `/api/comments/${c.id}/resolve`).resolved = body.resolved;
    if (lost === 'after') throw timeout();
    return r;
  },
  apiDelete: async (url) => { log.push(['DELETE', url]); thread = thread.filter(c => url !== `/api/comments/${c.id}`); return {}; },
} });
const { applyProposal, runInverseOps, INVERSE_KINDS } = M;
const make = (body = 'hi', target = {}, payload = {}) => ({ kind: 'comment.create', method: 'POST', endpoint: '/api/comments',
  target: { tableId: 9, rowId: 1, record: 'A', notify: [], ...target }, payload: { table_id: 9, row_id: 1, body, ...payload } });
const mark = (resolved = true) => ({ kind: 'comment.resolve', method: 'POST', endpoint: '/api/comments/{comment_id}/resolve',
  target: { tableId: 9, rowId: 1, record: 'A', commentId: 5 }, payload: { resolved } });
const undo = (r) => runInverseOps(r.inverseOps, {}, { precheck: true });

(async () => {
  reset();
  let r = await applyProposal({ id: 'p1', ops: [make()] });
  const inv = r.inverseOps?.[0];
  check('comment: posted once, with the AI headers; the inverse names it', r.ok && log.length === 1 && log[0][2] === 'ai' && inv?.kind === 'comment.delete' && inv.commentId === thread[1].id, [r, log]);
  check('every stored inverse kind is on the shared list', ['comment.delete', 'comment.set_resolved'].every(k => INVERSE_KINDS.includes(k)));
  let u = await undo(r);
  check('comment: Undo removes it, the older one stays', !u.stranded.length && thread.length === 1 && thread[0].id === 5, u);
  u = await undo(r);
  check('comment: gone already, Undo asks nobody again', !u.stranded.length && log.filter(l => l[0] === 'DELETE').length === 1, u);

  for (const [name, touch, says] of [['edited', () => { thread[1].edited_at = 5; }, /was edited/], ['answered', () => { thread.push({ id: 300, parent_comment_id: thread[1].id, body: 'x' }); }, /already answered/]]) {
    reset();
    r = await applyProposal({ id: 'p2', ops: [make()] });
    touch();
    u = await undo(r);
    check(`comment: ${name} since, Undo leaves it and says so`, u.stranded.length && says.test(u.stranded[0].error.message) && thread.length >= 2 && !log.some(l => l[0] === 'DELETE'), u);
  }

  // T2578: 500 others came after it -- not in the list any more, and still there.
  const crowd = (from) => { for (let i = 0; i < 500; i++) thread.push({ id: from + i, body: 'x', resolved: false, edited_at: null, parent_comment_id: null }); };
  reset();
  r = await applyProposal({ id: 'p2b', ops: [make()] });
  crowd(1000);
  u = await undo(r);
  check('comment: too old for the list, Undo still removes it', !u.stranded.length && log.filter(l => l[0] === 'DELETE').length === 1 && thread.length === 501, u);
  reset(); crowd(1000);
  r = await applyProposal({ id: 'p2c', ops: [make()] });
  u = await undo(r);
  check('comment: on a record with more than 500, posted and taken back', r.ok && !u.stranded.length && thread.length === 501, u);
  reset();
  r = await applyProposal({ id: 'p2d', ops: [mark()] });
  crowd(1000);
  u = await undo(r);
  check('resolve: too old for the list, Undo still opens it', !u.stranded.length && thread[0].resolved === false, u);

  reset(); lost = 'after';
  r = await applyProposal({ id: 'p3', ops: [make()] });
  check('no answer, but the comment is there: applied, with its Undo, not posted twice', r.ok && r.inverseOps[0]?.commentId === thread[1].id && log.length === 1, r);
  reset(); lost = 'before'; thread[0].body = 'hi';
  r = await applyProposal({ id: 'p4', ops: [make()] });
  check('no answer and only an older comment of that text: not taken for ours', !r.ok && r.unknown, r);

  reset();
  r = await applyProposal({ id: 'p5', ops: [mark()] });
  check('resolve: done, and Undo opens it again', r.ok && thread[0].resolved === true && r.inverseOps[0].resolved === false && !(await undo(r)).stranded.length && thread[0].resolved === false, r);
  const n = log.length;
  await undo(r);
  check('resolve: open already, Undo writes nothing', log.length === n);

  const refuses = async (list) => { log = []; const x = await applyProposal({ id: 'x', ops: list }).then(y => (y.ok ? null : 'no'), e => e.message); return x && !log.length ? x : null; };
  reset();
  const loud = make('<span data-mention="a@x">@A</span>', { notify: [{ login: 'a@x', name: 'A' }] });
  check('refused, nothing sent: a comment that notifies with another step', await refuses([loud, make()]) && await refuses([make(loud.payload.body), mark()]));
  check('refused, nothing sent: empty text, another record in the payload, no state', (await refuses([make('')])) && (await refuses([make('x', {}, { row_id: 2 })])) && (await refuses([{ ...mark(), payload: {} }])));
  check('CONTROL two quiet steps together', (await applyProposal({ id: 'p6', ops: [make(), mark()] })).ok);
  console.log(fail ? `\nFAILED ${fail}` : `\nall passed (${pass})`);
  process.exit(fail ? 1 : 0);
})();
