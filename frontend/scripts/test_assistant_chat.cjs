// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * frontend/scripts/test_assistant_chat.cjs
 * T2108 (AI Builder G3) -- the in-panel assistant's stream, read the way the
 * panel reads it.
 *
 * Runs the REAL src/api/assistant.js (parseSse, streamChat, refusal mapping)
 * and src/components/assistant/chatEvents.js through src_module.cjs, with a fake
 * apiFetch that answers the way T2107's route does. What must hold:
 *   - an event split across network chunks anywhere (even mid-JSON) arrives once
 *     and whole;
 *   - a refusal before the stream becomes {code, message} and NEVER goes through
 *     the offline-overlay path (noOfflineReport on every call);
 *   - a proposal event ends up as a card on the answer, a repeated id is not a
 *     second card, and an error event reads as a sentence, not a code;
 *   - a turn that produced nothing still says so.
 *
 * Run:  node frontend/scripts/test_assistant_chat.cjs
 */
const path = require('path');
const { loadModule } = require('./src_module.cjs');
const SRC = path.join(__dirname, '..', 'src');

const FAILS = [];
function check(name, cond) { console.log((cond ? 'PASS ' : 'FAIL ') + name); if (!cond) FAILS.push(name); }

let calls = [];
let nextRes = null;
function fakeFetch(p, opts) { calls.push({ p, opts }); return Promise.resolve(nextRes()); }

// T2150 (Ś-12): the sentences moved to src/i18n/locales/en/assistant.json and are looked up
// through i18next at call time. The harness injects a REAL i18next instance loaded with
// that very file, so every assertion below still reads the sentence a user would see.
const i18next = require('i18next');
i18next.init({
  lng: 'en', fallbackLng: 'en', initImmediate: false, interpolation: { escapeValue: false },
  resources: { en: { assistant: require('../src/i18n/locales/en/assistant.json') } },
});
const INJ = { i18next };

const api = loadModule(path.join(SRC, 'api/assistant.js'), { inject: { apiFetch: fakeFetch } });
const ev = loadModule(path.join(SRC, 'components/assistant/chatEvents.js'), { inject: INJ });
if (typeof api.parseSse !== 'function') throw new Error('parseSse did not load: ' + (api.__error || ''));
if (typeof ev.applyEvent !== 'function') throw new Error('applyEvent did not load: ' + (ev.__error || ''));

const enc = new TextEncoder();
function streamRes(chunks) {
  let i = 0;
  return {
    ok: true, status: 200,
    body: { getReader: () => ({ read: async () => (i < chunks.length ? { value: enc.encode(chunks[i++]), done: false } : { done: true }) }) },
  };
}
function jsonRes(status, body) {
  return { ok: status < 400, status, json: async () => body };
}

const SSE = 'event: thread\ndata: {"thread_id":"th_1","title":"Orders page"}\n\n'
  + ': keep-alive\n\n'
  + 'event: delta\ndata: {"text":"Here is "}\n\n'
  + 'event: tool\ndata: {"name":"edablo_schema","phase":"start"}\n\n'
  + 'event: tool\ndata: {"name":"edablo_schema","phase":"end","ok":true}\n\n'
  + 'event: delta\ndata: {"text":"a plan \\u2014 \\"ok\\"."}\n\n'
  + 'event: proposal\ndata: {"id":"prp_1","status":"proposed","summary":"New page","preview_url":"/panel/ai-proposals/prp_1"}\n\n'
  + 'event: proposal\ndata: {"id":"prp_1","status":"proposed","summary":"New page (again)"}\n\n'
  + 'event: usage\ndata: {"used":3,"limit":20}\n\n'
  + 'event: done\ndata: {}\n\n';

(async () => {
  // 1. parseSse on the whole buffer
  const whole = api.parseSse(SSE);
  check('parseSse: 9 events, keep-alive comment dropped', whole.events.length === 9);
  check('parseSse: no leftover', whole.rest === '');
  check('parseSse: unicode and quotes survive', whole.events[4].data.text === 'a plan — "ok".');

  // 2. every split point gives the same events
  let allSame = true;
  for (let cut = 1; cut < SSE.length; cut += 7) {
    const a = api.parseSse(SSE.slice(0, cut));
    const b = api.parseSse(a.rest + SSE.slice(cut));
    const got = a.events.concat(b.events).map(e => e.type + JSON.stringify(e.data)).join('|');
    if (got !== whole.events.map(e => e.type + JSON.stringify(e.data)).join('|')) { allSame = false; break; }
  }
  check('parseSse: any chunk boundary yields the same events', allSame);
  check('parseSse: CRLF accepted', api.parseSse('event: delta\r\ndata: {"text":"x"}\r\n\r\n').events[0].data.text === 'x');

  // 3. streamChat end to end, chunked at awkward places
  calls = [];
  nextRes = () => streamRes([SSE.slice(0, 50), SSE.slice(50, 51), SSE.slice(51, 300), SSE.slice(300)]);
  let msgs = ev.startTurn([], 'build me an orders page');
  const seen = [];
  await api.streamChat({ threadId: null, message: 'build me an orders page', onEvent: (e) => { seen.push(e.type); msgs = ev.applyEvent(msgs, e); } });
  msgs = ev.endTurn(msgs, {});
  check('streamChat: POST to /api/ai-builder/assistant/chat', calls[0].p === '/api/ai-builder/assistant/chat' && calls[0].opts.method === 'POST');
  const body = JSON.parse(calls[0].opts.body);
  check('streamChat: body {thread_id:null, message}', body.thread_id === null && body.message === 'build me an orders page');
  check('streamChat: no request deadline, no offline report', calls[0].opts.timeoutMs === 0 && calls[0].opts.noOfflineReport === true);
  check('streamChat: all events delivered in order', seen.join(',') === 'thread,delta,tool,tool,delta,proposal,proposal,usage,done');
  const last = msgs[msgs.length - 1];
  check('answer text concatenated', last.text === 'Here is a plan — "ok".');
  check('one card per proposal id (latest wins)', last.proposals.length === 1 && last.proposals[0].summary === 'New page (again)');
  check('turn closed: not streaming, no tool spinner', last.streaming === false && !last.tool);
  check('user message kept first', msgs.length === 2 && msgs[0].role === 'user');

  // 4. refusals before the stream
  for (const [status, code] of [[403, 'disabled'], [429, 'limit'], [501, 'no_key'], [503, 'upstream']]) {
    calls = [];
    nextRes = () => jsonRes(status, { detail: { code, message: 'Server says ' + code } });
    let err = null;
    try { await api.streamChat({ message: 'x', onEvent: () => {} }); } catch (e) { err = e; }
    check(`refusal ${status}: code ${code} + server message`, err && err.code === code && err.message === 'Server says ' + code && err.status === status);
  }
  nextRes = () => jsonRes(503, { detail: 'busy' });
  let e503 = null;
  try { await api.getAssistantStatus(); } catch (e) { e503 = e; }
  check('a bare 503 maps to upstream, via noOfflineReport', e503 && e503.code === 'upstream' && calls[calls.length - 1].opts.noOfflineReport === true);

  // 5. an error event and an empty turn read as sentences
  let m2 = ev.startTurn([], 'hi');
  m2 = ev.applyEvent(m2, { type: 'error', data: { code: 'limit' } });
  check('error event without message -> fallback sentence', /used all of today/.test(m2[1].error) && m2[1].errorCode === 'limit');
  let m3 = ev.endTurn(ev.startTurn([], 'hi'), {});
  check('empty turn says the assistant did not answer', /did not answer/.test(m3[1].error || ''));
  let m4 = ev.endTurn(ev.startTurn([], 'hi'), { stopped: true });
  check('stopped turn is marked stopped, not failed', m4[1].stopped === true && !m4[1].error);

  // 6. a stored thread
  const th = ev.fromThread({ messages: [{ role: 'user', text: 'a' }, { role: 'assistant', text: 'b', proposals: [{ id: 'p' }] }] });
  check('fromThread maps roles and proposals', th.length === 2 && th[1].proposals[0].id === 'p' && th[0].role === 'user');

  // 7. T2134 -- the mode travels with every request; record links; mode choice
  calls = [];
  nextRes = () => streamRes(['event: done\ndata: {}\n\n']);
  await api.streamChat({ message: 'x', mode: 'ask', onEvent: () => {} });
  check('chat body carries the mode', JSON.parse(calls[0].opts.body).mode === 'ask');
  calls = [];
  nextRes = () => streamRes(['event: done\ndata: {}\n\n']);
  await api.streamChat({ message: 'x', onEvent: () => {} });
  check('no mode -> design (the pre-T2134 behaviour)', JSON.parse(calls[0].opts.body).mode === 'design');
  calls = [];
  nextRes = () => jsonRes(200, []);
  await api.listThreads('ask');
  check('threads are listed per mode', calls[0].p === '/api/ai-builder/assistant/threads?mode=ask');
  calls = [];
  nextRes = () => jsonRes(200, {});
  await api.getAssistantStatus('ask');
  check('status is read for the chosen mode', calls[0].p === '/api/ai-builder/assistant/status?mode=ask');

  const st = loadModule(path.join(SRC, 'components/assistant/assistantState.js'),
    { inject: { readRaw: () => null, writeRaw: () => {}, removeKey: () => {}, ...INJ } });
  if (typeof st.recordFromHref !== 'function') throw new Error('assistantState did not load: ' + (st.__error || ''));
  const O = 'https://dev.example.com';
  const r1 = st.recordFromHref('https://dev.example.com/zamowienia/r/865/12', O);
  check('record link on our host -> {tableId, rowId}', r1 && r1.tableId === '865' && r1.rowId === '12');
  const r2 = st.recordFromHref('/oferty/r/865/12/rl_default', O);
  check('relative record link with a layout segment -> the record', r2 && r2.rowId === '12');
  check('layout and page come from the link', r2 && r2.layoutId === 'rl_default' && r2.basePath === '/oferty');
  const r3 = st.recordFromHref('/panel/pg_x/r/875/913/rl_default', O);
  check('router basename is stripped from path and base', r3 && r3.basePath === '/pg_x' && r3.path === '/pg_x/r/875/913/rl_default');
  check('link without a page has base /', st.recordFromHref('/r/1/2', O).basePath === '/');
  check('panel width is clamped', st.clampPanelW(100, 1280) === st.PANEL_W_MIN && st.clampPanelW(5000, 1000) === 800 && st.clampPanelW(600, 1280) === 600);
  check('another host is never ours', st.recordFromHref('https://evil.example/r/865/12', O) === null);
  check('a page link is not a record', st.recordFromHref('/zamowienia', O) === null);
  check('non-numeric ids are not a record', st.recordFromHref('/x/r/abc/12', O) === null);
  check('pickMode: the wish when offered', st.pickMode('ask', { modes: ['design', 'ask'], mode: 'design' }) === 'ask');
  check('pickMode: a wish not offered falls back to the server', st.pickMode('design', { modes: ['ask'], mode: 'ask' }) === 'ask');
  check('pickMode: nothing loaded yet -> design', st.pickMode(null, null) === 'design');

  // T2143: progress while an Ask answer is held back -- table + step count.
  let pm = ev.startTurn([], 'q');
  pm = ev.applyEvent(pm, { type: 'tool', data: { name: 'edablo_tables', phase: 'start' } });
  pm = ev.applyEvent(pm, { type: 'tool', data: { name: 'edablo_tables', phase: 'end', ok: true } });
  pm = ev.applyEvent(pm, { type: 'tool', data: { name: 'edablo_search', phase: 'start', table: 'Orders' } });
  const pl = pm[pm.length - 1];
  check('tool start: name, table and the step count are kept', pl.tool === 'edablo_search' && pl.toolTable === 'Orders' && pl.steps === 2);
  check('progress line names the table and the step', st.progressLabel(pl) === 'Searching your data in Orders... (step 2)');
  check('first step: no step number; no table -> no "in"',
    st.progressLabel({ tool: 'edablo_tables', steps: 1 }) === 'Looking through your tables...');
  check('between tools: Thinking with the step', st.progressLabel({ tool: null, steps: 3 }) === 'Thinking... (step 3)');

  // T2578: files of a message
  calls = [];
  nextRes = () => streamRes(['event: done\ndata: {}\n\n']);
  await api.streamChat({ message: '', mode: 'ask', files: ['up_1.pdf'], onEvent: () => {} });
  check('chat body carries the stored names of the files', JSON.stringify(JSON.parse(calls[0].opts.body).files) === '["up_1.pdf"]');
  check('the user bubble keeps the names people see', JSON.stringify(ev.startTurn([], 'x', ['offer.pdf'])[0].files) === '["offer.pdf"]');
  { // T2580: a file to download is a card on the answer; a repeated id is one card
    const d = { id: 'f1', format: 'xlsx', table: 'Orders', count: 3, ref: { table: 10 } };
    let dm = ev.startTurn([], 'hi');
    for (const data of [d, d, { id: 'f2', format: 'pdf' }]) dm = ev.applyEvent(dm, { type: 'download', data });
    dm = ev.endTurn(dm, {});
    check('T2580: a download event is one card, one without its question is none, and such an answer is not empty', dm.at(-1).downloads.length === 1 && dm.at(-1).downloads[0].id === 'f1' && !dm.at(-1).error);
    check('T2580: ...also in a stored thread', ev.fromThread({ messages: [{ role: 'assistant', text: 'b', downloads: [d] }] })[0].downloads[0].id === 'f1');
    nextRes = () => jsonRes(409, { detail: 'This file cannot be made any more' });
    const err = await api.getChatDownload(d.ref, 'x.xlsx').catch(e => e);
    check('T2580: a refused file says why', err.message === 'This file cannot be made any more' && calls.at(-1).p === '/api/ai-builder/assistant/download' && calls.at(-1).opts.body === '{"ref":{"table":10}}');
  }
  { // T2580: a prepared public link: a card with settings; the press sends the fields it showed
    const k = { id: 'k1', mode: 'update', table: 'Orders', editable: ['Address'], context: ['Name'], ref: { table: 10, id: 7 } };
    let km = ev.startTurn([], 'hi');
    for (const data of [k, k, { id: 'k2', ref: {} }]) km = ev.applyEvent(km, { type: 'link', data });
    km = ev.endTurn(km, {});
    check('T2580: a link event is one card, one without its fields is none, and such an answer is not empty', km.at(-1).links.length === 1 && !km.at(-1).error);
    check('T2580: ...also in a stored thread ', ev.fromThread({ messages: [{ role: 'assistant', text: 'b', links: [k] }] })[0].links[0].id === 'k1');
    nextRes = () => jsonRes(200, { id: 5, url: 'https://x/f/t' });
    const made = await api.createChatLink(k);
    check('T2580: Create link sends the settings and the fields of the card', made.url === 'https://x/f/t' && calls.at(-1).p === '/api/ai-builder/assistant/public-link'
      && calls.at(-1).opts.body === '{"ref":{"table":10,"id":7},"editable":["Address"],"context":["Name"]}', calls.at(-1));
  }
  check('...also in a stored thread', ev.fromThread({ messages: [{ role: 'user', text: 'a', files: ['offer.pdf'] }] })[0].files[0] === 'offer.pdf');

  // T2578: with `tooMany` 0 the list drew the number under the files
  const React = require('react');
  const { renderToStaticMarkup } = require('react-dom/server');
  const Chips = loadModule(path.join(SRC, 'components/assistant/ChatFileChips.jsx'),
    { inject: { React, useTranslation: () => ({ t: k => k }), Loader: () => null, Paperclip: () => null, X: () => null } }).default;
  const text = (tooMany) => renderToStaticMarkup(React.createElement(Chips, { files: [{ key: 1, name: 'n', label: 'offer.pdf' }], onRemove: () => {}, tooMany })).replace(/<[^>]*>/g, '');
  check('files waiting in the chat: the name and nothing else', text(0) === 'offer.pdf', text(0));
  check('...and the sentence when there are too many', text(10) === 'offer.pdffiles.tooMany', text(10));

  console.log(FAILS.length ? `\n${FAILS.length} FAILED` : '\nall passed');
  process.exit(FAILS.length ? 1 : 0);
})();
