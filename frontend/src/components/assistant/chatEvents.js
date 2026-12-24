// SPDX-License-Identifier: AGPL-3.0-or-later
// components/assistant/chatEvents.js -- T2108: how one stream event changes the
// conversation. Pure, so frontend/scripts/test_assistant_chat.cjs can feed it the
// events T2107 sends and check the result without a browser.
//
// The last message is always the assistant's answer being streamed; every event
// edits only that one. Returns a NEW array (React state).
import i18next from 'i18next';
import { refusalText } from './assistantState';

export function startTurn(messages, text, files = []) {
  return [...messages, { role: 'user', text, files }, { role: 'assistant', text: '', proposals: [], streaming: true }];
}

function patchLast(messages, fn) {
  const last = messages[messages.length - 1];
  if (!last || last.role !== 'assistant') return messages;
  return [...messages.slice(0, -1), { ...last, ...fn(last) }];
}

export function applyEvent(messages, ev) {
  const d = ev?.data || {};
  switch (ev?.type) {
    case 'delta':
      return patchLast(messages, m => ({ text: (m.text || '') + (d.text || ''), tool: null }));
    case 'tool':
      // T2143: the start event names the table (when the model gave one) and counts
      // the steps, so a long Ask answer shows progress instead of a silent spinner.
      if (d.phase === 'end') return patchLast(messages, () => ({ tool: null }));
      return patchLast(messages, m => ({ tool: d.name, toolTable: d.table || null, steps: (m.steps || 0) + 1 }));
    case 'proposal':
      if (!d.id) return messages;
      return patchLast(messages, m => ({
        proposals: [...(m.proposals || []).filter(p => p.id !== d.id), d],
      }));
    case 'button':   // T2579: a button of a record, for the person to press
      if (!d.id || !d.ref || !d.button) return messages;
      return patchLast(messages, m => ({ buttons: [...(m.buttons || []).filter(b => b.id !== d.id), d] }));
    case 'download':   // T2580: a file, made when the person presses the button
      if (!d.id || !d.ref || !d.format) return messages;
      return patchLast(messages, m => ({ downloads: [...(m.downloads || []).filter(x => x.id !== d.id), d] }));
    case 'link':   // T2580: the settings of a public link; the person creates it
      if (!d.id || !d.ref || !Array.isArray(d.editable)) return messages;
      return patchLast(messages, m => ({ links: [...(m.links || []).filter(x => x.id !== d.id), d] }));
    case 'error':
      return patchLast(messages, () => ({ error: refusalText(d), errorCode: d.code || 'internal', streaming: false, tool: null }));
    case 'done':
      return patchLast(messages, () => ({ streaming: false, tool: null }));
    default:
      return messages;   // thread / usage are handled by the panel, unknown types ignored
  }
}

/** The stream ended (cleanly, by Stop, or by a transport failure). */
export function endTurn(messages, { stopped = false, error = null } = {}) {
  return patchLast(messages, m => ({
    streaming: false, tool: null,
    ...(stopped ? { stopped: true } : {}),
    ...(error ? { error: refusalText(error), errorCode: error.code || 'internal' } : {}),
    // A turn that produced nothing at all and was not stopped still has to say so.
    ...(!stopped && !error && !m.text && !(m.proposals || []).length && !(m.buttons || []).length && !(m.downloads || []).length && !(m.links || []).length && !m.error
      ? { error: i18next.t('refusal.noAnswer', { ns: 'assistant' }) } : {}),
  }));
}

/** A stored thread (GET /threads/{id}) -> the panel's message shape. */
export function fromThread(thread) {
  return (thread?.messages || []).map(m => ({
    role: m.role === 'user' ? 'user' : 'assistant',
    text: m.text || '',
    proposals: m.proposals || [],
    buttons: m.buttons || [],   // T2579
    downloads: m.downloads || [],   // T2580
    links: m.links || [],
    files: m.files || [],   // T2578: the names of the attached files
  }));
}
