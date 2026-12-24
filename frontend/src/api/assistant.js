// SPDX-License-Identifier: AGPL-3.0-or-later
// api/assistant.js -- T2108 (AI Builder G3): the panel's side of the in-panel
// assistant ("Help me build"). The routes are T2107's (backend/router_ai_chat.py,
// prefix /api/ai-builder/assistant); the contract was agreed between the two
// sessions on 2026-10-30 and is restated here so the UI never guesses:
//
//   GET    /status?mode=  -> {enabled, reason, used, limit, scope, model, modes, mode, budget}
//   POST   /chat          -> text/event-stream; events thread | delta | tool |
//                            proposal | usage | error | done
//   GET    /threads?mode= -> [{id, title, updated_at}]
//   GET    /threads/{id}  -> {id, title, mode, messages: [{role, text, at, proposals}]}
//
// T2134: two modes -- "design" (structure, designers/owners) and "ask" (data, any
// user when the owner turned it on). The server decides which a user may use
// (`modes` in /status) and which tools each gets; the UI only picks one.
//   DELETE /threads/{id}
//
// Every refusal is {detail: {code, message}} with one HTTP status per cause:
// 403 forbidden | 403 disabled | 429 limit | 501 no_key | 503 upstream.
//
// RAW apiFetch on purpose, never apiGet/apiPost: those route a non-OK answer
// through _throwApiError, which reports a 503 to the OFFLINE overlay -- and a
// busy model is not a server that went away. Here the status is read and turned
// into a sentence in the panel; the overlay stays for real outages.
import { apiFetch } from './client';
import { readFileResponse } from './baserow';

// Full path literals at every call, never a prefix constant: test_route_parity.py
// reads each '/api/...' literal as a route the frontend calls, and a bare prefix is
// a route that does not exist (CI red on 2e7a5f93d).

/** A refusal or failure, normalised to {code, message, status}. */
class AssistantError extends Error {
  constructor(code, message, status = 0) {
    super(message || code);
    this.code = code;
    this.status = status;
  }
}

const CODE_BY_STATUS = { 401: 'forbidden', 403: 'forbidden', 429: 'limit', 501: 'no_key', 503: 'upstream' };

async function refusal(res) {
  let detail = null;
  try { detail = (await res.json())?.detail ?? null; } catch { /* non-JSON body */ }
  const code = (detail && typeof detail === 'object' && detail.code) || CODE_BY_STATUS[res.status] || 'internal';
  const message = (detail && typeof detail === 'object' && detail.message)
    || (typeof detail === 'string' ? detail : '');
  return new AssistantError(code, message, res.status);
}

async function call(path, opts = {}) {
  let res;
  try {
    res = await apiFetch(path, { noOfflineReport: true, ...opts });
  } catch (e) {
    if (e?.name === 'AbortError') throw e;
    throw new AssistantError('network', '', 0);
  }
  if (!res.ok) throw await refusal(res);
  if (res.status === 204) return null;
  return res.json().catch(() => null);
}

const modeQs = (mode) => (mode ? `?mode=${encodeURIComponent(mode)}` : '');
export const getAssistantStatus = (mode) => call(`/api/ai-builder/assistant/status${modeQs(mode)}`);
export const listThreads = (mode) => call(`/api/ai-builder/assistant/threads${modeQs(mode)}`)
  .then(r => (Array.isArray(r) ? r : (r?.threads ?? [])));
export const getThread = (id) => call(`/api/ai-builder/assistant/threads/${encodeURIComponent(id)}`);
export const deleteThread = (id) => call(`/api/ai-builder/assistant/threads/${encodeURIComponent(id)}`, { method: 'DELETE' });

/** T2578: one file for the chat -> {name, visible_name, size}. No deadline: files are large. */
export function uploadChatFile(file, { signal, onProgress } = {}) {
  const body = new FormData();
  body.append('file', file);
  return call('/api/ai-builder/assistant/upload', { method: 'POST', body, timeoutMs: 0, signal, onUploadProgress: onProgress });
}

/** T2580: the file of a Download button -> {blob, filename}. A big table or a long PDF takes a while. */
export async function getChatDownload(ref, fallbackName) {
  const res = await apiFetch('/api/ai-builder/assistant/download', {
    method: 'POST', body: JSON.stringify({ ref }), timeoutMs: 180000, noOfflineReport: true,
  });
  if (!res.ok) throw await refusal(res);
  return readFileResponse(res, fallbackName);
}

/** T2580: Create link, pressed by the person -> {id, url, expiresAt}. The fields the card showed go along. */
export async function createChatLink({ ref, editable, context }) {
  const res = await apiFetch('/api/ai-builder/assistant/public-link', {
    method: 'POST', body: JSON.stringify({ ref, editable, context }), noOfflineReport: true,
  });
  if (!res.ok) throw await refusal(res);
  return res.json();
}

/**
 * Split an SSE buffer into complete events. Returns {events, rest}: `rest` is
 * the unfinished tail to prepend to the next chunk. Exported for the harness --
 * a network chunk boundary falls anywhere, including inside a JSON string.
 */
export function parseSse(buffer) {
  const events = [];
  const blocks = buffer.replace(/\r\n/g, '\n').split('\n\n');
  const rest = blocks.pop();
  for (const block of blocks) {
    let type = 'message';
    const data = [];
    for (const line of block.split('\n')) {
      if (line.startsWith(':')) continue;                 // comment / keep-alive
      if (line.startsWith('event:')) type = line.slice(6).trim();
      else if (line.startsWith('data:')) data.push(line.slice(5).replace(/^ /, ''));
    }
    if (!data.length && type === 'message') continue;
    let payload = {};
    try { payload = data.length ? JSON.parse(data.join('\n')) : {}; } catch { payload = { text: data.join('\n') }; }
    events.push({ type, data: payload });
  }
  return { events, rest };
}

/**
 * Send one message and stream the answer. `onEvent({type, data})` fires per
 * event; resolves when the stream ends. A refusal BEFORE the stream throws an
 * AssistantError; an `error` event inside the stream is delivered to onEvent
 * like any other (the caller decides how it reads).
 */
export async function streamChat({ threadId, message, mode, files, signal, onEvent }) {
  let res;
  try {
    res = await apiFetch('/api/ai-builder/assistant/chat', {
      method: 'POST',
      body: JSON.stringify({ thread_id: threadId || null, message, mode: mode || 'design', ...(files?.length ? { files } : {}) }),
      headers: { Accept: 'text/event-stream' },
      timeoutMs: 0,              // a long answer is not a hung request; the user has Stop
      noOfflineReport: true,
      signal,
    });
  } catch (e) {
    if (e?.name === 'AbortError') throw e;
    throw new AssistantError('network', '', 0);
  }
  if (!res.ok) throw await refusal(res);
  if (!res.body?.getReader) throw new AssistantError('internal', 'This browser cannot read a streamed answer.', 0);
  const reader = res.body.getReader();
  const dec = new TextDecoder();
  let buf = '';
  try {
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += dec.decode(value, { stream: true });
      const { events, rest } = parseSse(buf);
      buf = rest;
      for (const ev of events) onEvent(ev);
    }
    const { events } = parseSse(buf + dec.decode() + '\n\n');
    for (const ev of events) onEvent(ev);
  } catch (e) {
    if (e?.name === 'AbortError') throw e;
    throw new AssistantError('network', '', 0);
  }
}
