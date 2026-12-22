// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/friendlyError.js -- T2150 (Ś-9): one sentence per CLASS of failure, for the
// places that used to show whatever string happened to come back ("API 504",
// "proposal p_x is applied; applying is allowed only from proposed", "AI fill
// failed: <Python repr>"). Same idea as FALLBACK in components/assistant/assistantState.js:
// a specific message from the server wins; a status number or an internal id never
// reaches the reader.
//
// `owner` picks the sentence for a spent AI budget: the owner can act on it (Workspace
// > AI), everybody else can only ask the owner. The server text stays role-neutral.

import i18next from 'i18next';

const BARE_STATUS = /^API \d+$/;
const INTERNAL = /\bp_[0-9a-f]{6,}\b|applying is allowed only from|Traceback|psycopg|PgError|\bat 0x[0-9a-f]+/i;
// Only the plan: "used all of today's ..." is the DAILY limit, which resets by itself (T2494).
const BUDGET = /AI credits/i;

// Sentences live in the `assistant` i18n namespace (T2150, Ś-12) and are resolved AT
// CALL TIME -- this is a plain module, so the language is not ready when it loads.
const ta = (key, opts) => i18next.t(key, { ns: 'assistant', ...opts });

const STATUS_KEY = {
  400: 'refusal.status400',
  401: 'refusal.status401',
  403: 'refusal.status403',
  404: 'refusal.status404',
  408: 'refusal.timeout',
  409: 'refusal.status409',
  423: 'refusal.status423',
  429: 'refusal.rateLimit',
};

export function budgetSentence(owner) {
  return ta(owner ? 'budget.owner' : 'budget.member');
}

function byClass(status, message) {
  if (STATUS_KEY[status]) return ta(STATUS_KEY[status]);
  if (status === 529 || status === 503) return ta('refusal.busy');
  if (status === 504 || status === 502 || /timed? ?out|timeout|took too long/i.test(message)) {
    return ta('refusal.timeout');
  }
  if (status >= 500) return ta('refusal.server');
  if (/rate.?limit|overloaded|\b429\b|\b529\b/i.test(message)) return ta('refusal.rateLimit');
  if (/failed to fetch|network|load failed/i.test(message)) return ta('refusal.network');
  return null;
}

export function friendlyError(err, { owner = false, fallback } = {}) {
  const message = typeof err === 'string' ? err : String(err?.message || '');
  const status = Number(err?.status) || 0;
  if (BUDGET.test(message)) return budgetSentence(owner);
  const plain = message && !BARE_STATUS.test(message) && !INTERNAL.test(message);
  if (plain && !/timed? ?out|timeout/i.test(message)) return message;
  return byClass(status, message) || (fallback === undefined ? ta('refusal.generic') : fallback);
}
