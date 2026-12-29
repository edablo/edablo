// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/automationKeyNotice.js -- T2703: what Workspace → Users says after somebody
// stops building and their "Send email" steps got new keys.

// Publishing those automations again takes longer than the default 15 s.
export const KEYS_WAIT = { timeoutMs: 120_000 };

export function keyNotice(answers) {
  const all = (answers || []).filter(Boolean);
  const names = [...new Set(all.flatMap(a => a.automationsToPublish || []))];
  if (all.some(a => a.automationKeysNotRenewed)) {
    return '**The keys of the "Send email" steps could not be renewed**\n\nMail keeps being sent with the old keys. Check your automations and publish them again.';
  }
  if (!names.length) return '';
  return `**Publish these automations**\n\n${names.map(n => `• ${n}`).join('\n')}\n\nTheir "Send email" steps have a new key. The old key keeps working until you publish them.`;
}
