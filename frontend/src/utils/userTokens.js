// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/userTokens.js — T1744: the {{currentUser}} token vocabulary, JS half.
//
// The twin of backend/user_tokens.py. Read that file for WHY the tokens exist
// and why an unresolvable one must narrow rather than widen; this side only has
// to agree with it about SPELLING, because the server is what resolves them.
//
// That asymmetry is deliberate and is the reason nothing here substitutes
// anything. The browser knows who is logged in and could preview "Jan
// Kowalski", but a preview computed here would be a SECOND answer to the
// question the server already answers — and the moment the two disagree (a
// renamed account, a stale /me, an owner previewing a role) the screen would
// state the wrong one confidently. So the token stays visible as a token, all
// the way down: what you see in the editor is literally what is stored and
// literally what the server reads.
//
// Keep TOKENS in step with user_tokens.TOKENS. Nothing enforces it
// mechanically — the list is three strings and the test that would check it
// would have to hard-code the same three.

export const CURRENT_USER = '{{currentUser}}';

export const TOKENS = [
  { value: '{{currentUser}}', label: 'Current user',
    hint: 'The person viewing — their display name, or their email when the account has no name.' },
  { value: '{{currentUser.email}}', label: 'Current user (email)',
    hint: 'The address they log in with.' },
  { value: '{{currentUser.name}}', label: 'Current user (name only)',
    hint: 'Their display name, and nothing when the account has none — the strict form of the first token.' },
];

// Mirrors user_tokens.TOKEN_RE: optional spaces, optional .name/.email, any case.
const TOKEN_RE = /\{\{\s*currentUser(?:\s*\.\s*(name|email))?\s*\}\}/i;

export function hasUserToken(value) {
  return typeof value === 'string' && TOKEN_RE.test(value);
}

/** Label for a stored value that IS a token, else null. For chips and summaries. */
export function tokenLabel(value) {
  if (typeof value !== 'string') return null;
  const hit = TOKENS.find(t => t.value.toLowerCase() === value.trim().toLowerCase());
  return hit ? hit.label : (hasUserToken(value) ? 'Current user' : null);
}
