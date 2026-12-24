// SPDX-License-Identifier: AGPL-3.0-or-later
// components/assistant/assistantState.js -- T2108 (AI Builder G3): the
// assistant panel's open/closed flag and the sentences its refusals read as.
//
// The flag is a tiny module store rather than React state, because two
// components in different subtrees need it: the Topbar button (inside the
// header) and the panel (mounted once in Layout). It is remembered in
// localStorage -- a designer who works with the panel open finds it open on the
// next page and the next day -- through utils/storage, which never throws
// (Safari private mode and a full quota both throw on a raw setItem).
import { useSyncExternalStore } from 'react';
import i18next from 'i18next';
import { readRaw, writeRaw, removeKey } from '../../utils/storage';

// T2150 (Ś-12): sentences live in the `assistant` i18n namespace and are looked up AT
// CALL TIME -- this is a plain module and the language is not ready when it loads.
const ta = (key, opts) => i18next.t(key, { ns: 'assistant', ...opts });

const OPEN_KEY = 'edablo_assistant_open';
const THREAD_KEY = 'edablo_assistant_thread';
const MODE_KEY = 'edablo_assistant_mode';

const readFlag = (k) => readRaw(k);
const writeFlag = (k, v) => { if (v == null) removeKey(k); else writeRaw(k, v); };

let _open = readFlag(OPEN_KEY) === '1';
const _subs = new Set();

export function setAssistantOpen(next) {
  const v = typeof next === 'function' ? next(_open) : !!next;
  if (v === _open) return;
  _open = v;
  writeFlag(OPEN_KEY, v ? '1' : null);
  _subs.forEach(fn => fn());
}

export const toggleAssistant = () => setAssistantOpen(o => !o);

export function useAssistantOpen() {
  return useSyncExternalStore(
    (fn) => { _subs.add(fn); return () => _subs.delete(fn); },
    () => _open,
  );
}

// T2134: the mode the person last chose ("ask" | "design"). Only a WISH -- the
// server's `modes` decide what is available; pickMode() reconciles the two.
let _mode = readFlag(MODE_KEY) || null;
const _modeSubs = new Set();
export const getAssistantMode = () => _mode;
export function setAssistantMode(m) {
  if (m === _mode) return;
  _mode = m || null;
  writeFlag(MODE_KEY, _mode);
  _modeSubs.forEach(fn => fn());
}
export function useAssistantMode() {
  return useSyncExternalStore(
    (fn) => { _modeSubs.add(fn); return () => _modeSubs.delete(fn); },
    () => _mode,
  );
}
/** The wished mode when the server allows it, else the server's choice. */
export function pickMode(wish, status) {
  const modes = status?.modes || [];
  if (wish && modes.includes(wish)) return wish;
  return status?.mode || modes[0] || 'design';
}
export const modeLabel = (m) => (m === 'ask' ? ta('panel.mode.ask') : m === 'design' ? ta('panel.mode.design') : m);

/** The conversation the panel shows, per mode (histories are separate), so a
 *  reload lands back in it. The design key is the pre-T2134 one, kept. */
const threadKey = (mode) => (mode === 'ask' ? THREAD_KEY + '_ask' : THREAD_KEY);
export const rememberThread = (id, mode) => writeFlag(threadKey(mode), id || null);
export const rememberedThread = (mode) => readFlag(threadKey(mode));

/** Ctrl+. (Cmd+. on a Mac) -- free in the panel and in the browsers we support. */
export const isAssistantShortcut = (e) => (e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey && e.key === '.';
export const SHORTCUT_LABEL = 'Ctrl+.';
import { friendlyError, budgetSentence } from '../../utils/friendlyError';

// One sentence per cause. The server's own message wins when it sends one (it
// knows the exact limit and the reset time); these are the fallback so a
// refusal never reaches the user as a code or a status number.
const FALLBACK_KEY = {
  forbidden: 'refusal.forbidden',
  disabled: 'refusal.disabled',
  no_key: 'refusal.noKey',
  limit: 'refusal.limit',
  upstream: 'refusal.upstream',
  network: 'refusal.network',
  internal: 'refusal.internal',
};

export function refusalText(err, owner = false) {
  const code = err?.code || 'internal';
  // T2150: a spent budget reads differently to the one who can act on it (the owner)
  // and to everyone else; the server text is role-neutral, so the role sentence wins.
  if (code === 'budget') return budgetSentence(owner);
  const own = err?.message && err.message !== code ? friendlyError(err, { owner, fallback: '' }) : '';
  return own || ta(FALLBACK_KEY[code] || FALLBACK_KEY.internal);
}

/** Codes after which sending again cannot help until something else changes. */
export const BLOCKING = new Set(['forbidden', 'disabled', 'no_key', 'limit', 'budget']);

const TOOL_KEY = {
  schema: 'progress.tool.schema',
  pages: 'progress.tool.pages',
  docs: 'progress.tool.docs',
  propose: 'progress.tool.propose',
  tables: 'progress.tool.tables',
  search: 'progress.tool.search',
  record: 'progress.tool.record',
  comments: 'progress.tool.comments',
  buttons: 'progress.tool.buttons',
  file: 'progress.tool.file',
  download: 'progress.tool.download',
  changes: 'progress.tool.changes',
  public_link: 'progress.tool.publicLink',
  location: 'progress.tool.location',
};

/** "Reading your tables" for a tool call in flight. */
function toolLabel(name) {
  const n = String(name || '').replace(/^edablo_/, '');
  return ta(TOOL_KEY[n] || 'progress.tool.other');
}

/** T2143: "Searching your data in Orders... (step 3)" -- an Ask answer arrives in one
 *  piece at the end, so this line is the only sign of life for up to half a minute. */
export function progressLabel(m) {
  const what = m.tool
    ? (m.toolTable ? ta('progress.inTable', { what: toolLabel(m.tool), table: m.toolTable }) : toolLabel(m.tool))
    : ta('progress.thinking');
  return m.steps > 1 ? ta('progress.lineStep', { what, step: m.steps }) : ta('progress.line', { what });
}

/**
 * T2134 / T2145: a record link in an answer -> {tableId, rowId, layoutId?, pageId?},
 * else null. The read tools (T2133) hand the model the panel's own record URL
 * "/<pageId>/r/<table>/<row>/<layout>" (utils/recordStackPath.js). `pageId` is the
 * path BEFORE the first stack marker (null when the link has none), so the caller can
 * tell "same page" (open the card here) from "another page" (navigate there). Other
 * hosts are never treated as ours.
 */
export function recordFromHref(href, origin = (typeof window !== 'undefined' ? window.location.origin : '')) {
  if (!href) return null;
  let u;
  try { u = new URL(href, origin || 'http://x.invalid'); } catch { return null; }
  if (origin && u.origin !== origin) return null;
  const segs = u.pathname.split('/').filter(Boolean);
  if (segs[0] === 'panel') segs.shift();   // router basename: in-router paths do not carry it
  for (let i = segs.length - 3; i >= 0; i--) {
    if (segs[i] === 'r' && /^\d+$/.test(segs[i + 1]) && /^\d+$/.test(segs[i + 2])) {
      const rec = { tableId: segs[i + 1], rowId: segs[i + 2] };
      if (/^rl_[A-Za-z0-9_-]+$/.test(segs[i + 3] || '')) rec.layoutId = segs[i + 3];
      rec.basePath = '/' + segs.slice(0, i).join('/');
      rec.path = '/' + segs.join('/') + u.search;
      return rec;
    }
  }
  return null;
}

// T2145: width of the side panel. Default is wider than the old 420 px (answers carry
// tables); the person's drag is remembered per browser.
const PANEL_W_KEY = 'edablo_assistant_w';
const PANEL_W_DEFAULT = 560;
export const PANEL_W_MIN = 360;
export function clampPanelW(w, vw = (typeof window !== 'undefined' ? window.innerWidth : 1280)) {
  const max = Math.max(PANEL_W_MIN, Math.round(vw * 0.8));
  const n = Number(w);
  return Math.min(max, Math.max(PANEL_W_MIN, Number.isFinite(n) ? Math.round(n) : PANEL_W_DEFAULT));
}
export function readPanelW() {
  return clampPanelW(readRaw(PANEL_W_KEY) ?? PANEL_W_DEFAULT);
}
export function savePanelW(w) {
  writeRaw(PANEL_W_KEY, String(clampPanelW(w)));
}

// T2111: a conversation left for 30 minutes is a new topic. Continuing resends the
// whole history every turn (cost grows, old context confuses the model), so after a
// break the panel opens on an empty conversation; the old one stays in History.
const IDLE_MS = 30 * 60 * 1000;
const NEW_TOPIC_HINT_AFTER = 4;   // user messages before "New topic?" shows
const ACTIVE_KEY = 'edablo_assistant_active';
export const touchAssistantActivity = (now = Date.now()) => writeRaw(ACTIVE_KEY, String(now));
export function idleExpired(last, now = Date.now()) {
  const t = Number(last);
  return Number.isFinite(t) && t > 0 && now - t > IDLE_MS;
}
export const assistantIdleExpired = () => idleExpired(readRaw(ACTIVE_KEY));
export const suggestNewTopic = (messages) =>
  (messages || []).filter(m => m.role === 'user').length >= NEW_TOPIC_HINT_AFTER;
