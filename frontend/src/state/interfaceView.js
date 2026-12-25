// SPDX-License-Identifier: AGPL-3.0-or-later
// state/interfaceView.js — T67: explicit interface MODE = the single source of
// truth for BOTH the Topbar mode pill AND which interface-config namespace the
// config GETs read from.
//
// Three modes, one marker (sessionStorage 'edablo_iface_mode'):
//   live   -> read the PUBLISHED (live) namespace, as my REAL roles, read-only.
//   viewas -> read the EDITOR (draft / WIP) namespace, as the previewed role set
//             (or as EVERYTHING when previewing "owner"), read-only.
//   design -> read the draft namespace, as me, EDITABLE.
// Publish (POST /api/interface/publish) is the ONLY thing that moves draft->live.
//
// Namespace rule (the T67 fix vs T58): View-As reads DRAFT, not live -- so a
// designer arranging the draft can preview their UNPUBLISHED work through a
// role's eyes BEFORE publishing. Only `live` reads the published namespace.
//
// Why an explicit marker and not a derived flag: `viewas`-as-owner and `live`
// both carry an EMPTY view_as + previewMode ON, so they are indistinguishable
// from the role/edit signals alone -- yet they must read DIFFERENT namespaces.
// The marker disambiguates. Role preview (view_as non-empty) is always `viewas`.
//
// The read side stays SERVER-gated: permissions.interface_namespace returns the
// draft namespace only for a designer (View-As ignored), so a stray ?draft=1 can
// never leak draft to an end-user -- this module is a UI-convenience layer only.
//
// Persisted in sessionStorage so withDraft() (a user-less getter helper) reads
// it synchronously and it survives the reload every mode switch triggers.
// Reconciled once per load from /me in AuthContext (syncInterfaceMode), BEFORE
// the config-loading pages mount -> no race.

import { canDesign, previewRoles } from '../utils/roles';
import { setViewAs } from '../api/system';   // T1535 S3
import { isDeviceFrame, FRAME_PREFIX } from './deviceFrame';   // T2591
import { showToast } from '../utils/toast';
import { listSessionKeys, readSessionJSON, writeSessionJSON, removeSessionKey, readSessionRaw, writeSessionRaw, SNAPSHOT_KEY } from '../utils/storage';   // T1883, T1924

const MODE_KEY    = 'edablo_iface_mode';   // 'live' | 'viewas' | 'design'
const DRAFT_KEY   = 'edablo_read_draft';   // '1' = interface GETs hit the draft namespace
const PREVIEW_KEY = '_preview';          // owned by PreviewContext; read-only here
// T1924: Designer-only pages and the last page seen outside Designer.
const BASENAME = '/panel';   // BrowserRouter basename -- window.location carries it
const DESIGNER_ONLY = ['/workspace/databases'];
const AWAY_KEY = 'edablo_iface_last_away';   // last page seen OUTSIDE Designer

function _previewActive() {
  // T63: Live is the default — preview is ON unless explicitly turned off ('0').
  // Mirrors PreviewContext so syncInterfaceMode and previewMode agree on a fresh
  // load (absent key => true => Live).
  try { return sessionStorage.getItem(PREVIEW_KEY) !== '0'; } catch { return true; }
}

// ── interface mode ───────────────────────────────────────────────────────────

// Current pill mode. T63: defaults to 'live' so EVERY fresh load (owner, designer,
// developer, plain user) lands in Live read-only; the user opts into Designer via
// the pill. A non-designer never reads draft regardless.
export function getInterfaceMode() {
  try { return sessionStorage.getItem(MODE_KEY) || 'live'; } catch { return 'live'; }
}

// Persist the mode marker (called by the pill right before it reloads). The
// matching read-draft flag is recomputed from /me on the next load.
export function setInterfaceMode(mode) {
  if (isDeviceFrame() && mode === 'design') return;   // T2591: the preview shows the page, it is not a second Designer
  try { sessionStorage.setItem(MODE_KEY, mode); } catch {}
}

// T1535 S3: the whole mode switch, in ONE place. Four steps that have to happen
// in this order and have been written out twice (ViewAsMenu.goLive / goDesign)
// since T67; the palette would have made it three, and a four-step ritual copied
// three times is one that diverges on step three without anyone noticing.
//
//   marker  -> which namespace the config GETs read (this module's whole subject)
//   preview -> the edit chrome; ON means read-only, so `design` is the one FALSE
//   view_as -> server-side role narrowing, cleared for live/design, set for viewas
//   reload  -> AuthContext reconciles marker and /me before the pages mount
//
// ⚠ NOT every caller of setInterfaceMode belongs here, and folding the rest in
// would be a regression rather than tidying. `HealthPill.goTo` switches to design
// WITHOUT clearing view_as and WITHOUT a reload, on purpose: it is an in-app open
// (T1278) and a reload would throw away the record stack it is about to push.
// Three similar functions are not always three copies.
// T1883: true from the first step of a deliberate switch until the page goes.
// Measured on beta: "Live" on the Databases page set the marker and the preview
// flag, and before the reload landed useCarryIntoDesigner saw previewMode flip,
// read it as "a Live reader on a Designer page" and flipped both straight back,
// so the reload came up in Designer again. An in-place carry must not fight a
// switch the reader just asked for.
let switching = null;   // { mode, roles } while a switch is on its way
export function isModeSwitching() { return !!switching; }

/** The roles the pill may NAME (T2613). Between Apply and the reload the marker says
 *  View-As while `user` still carries the old, empty set -- which reads as "Owner". */
export function shownPreviewRoles(user) {
  return switching?.mode === 'viewas' ? switching.roles : previewRoles(user);
}

export async function switchInterfaceMode(mode, { setPreviewMode, roles = [] } = {}) {
  if (isDeviceFrame()) { showToast('Close the preview to change the mode.'); return; }   // T2591
  const was = getInterfaceMode();
  switching = { mode, roles };
  // T1883: a deliberate switch ends any builder excursion. Switching BACK to the
  // mode the excursion left from also returns to where it left from -- "Live" on
  // the Databases page an empty tenant was sent to means "take me back", and
  // reloading in place would land Live on a builder page it cannot show.
  const exc = getBuilderExcursion();
  clearBuilderExcursion();
  setInterfaceMode(mode);
  setPreviewMode?.(mode !== 'design');   // edit chrome on ONLY in design
  try { await setViewAs(roles); } catch {
    // T2613: the server did not take the role, so nothing may go on naming it.
    switching = null;
    setInterfaceMode(was);
    setPreviewMode?.(was !== 'design');
    showToast('Could not change the mode. Try again.');
    return;
  }
  if (exc && exc.from === mode && exc.at) window.location.assign(exc.at);
  // T1924: leaving Designer while standing on a Designer-only page must LEAVE the
  // page. Reloading in place landed Live on Raw Data, where useCarryIntoDesigner
  // (T1765) -- rightly, for an ARRIVAL -- carried the reader straight back with
  // "switched for you": the pill looked dead. The explicit switch wins; the carry
  // stays for arriving there from Live (sidebar, Start tile, bookmark, link).
  else if (mode !== 'design' && isDesignerOnlyPath(window.location.pathname)) {
    window.location.assign(getLastAwayPage() || BASENAME + '/');
  }
  else window.location.reload();
}

// ── Designer-only pages (T1924) ──────────────────────────────────────────────
// Pages a Live / View-As reader cannot stand on: their gate carries a designer
// in (useCarryIntoDesigner) or bounces everyone else. Raw Data is the one today
// (T1151; of the eight Workspace entries only Databases is Designer-only).
// (constants at the top of the module: BASENAME, DESIGNER_ONLY, AWAY_KEY)

function _routePath(pathname) {
  let p = typeof pathname === 'string' ? pathname : '';
  if (p === BASENAME || p.startsWith(BASENAME + '/')) p = p.slice(BASENAME.length) || '/';
  return p;
}

export function isDesignerOnlyPath(pathname) {
  const p = _routePath(pathname);
  return DESIGNER_ONLY.some(pre => p === pre || p.startsWith(pre + '/'));
}

/** Remember where a Live / View-As reader stands, so leaving Designer from a
 *  Designer-only page has somewhere to go back to. Called on every navigation. */
export function rememberAwayPage(pathname, search = '') {
  if (getInterfaceMode() === 'design' || isDesignerOnlyPath(pathname)) return;
  writeSessionRaw(AWAY_KEY, pathname + (search || ''));
}

export function getLastAwayPage() {
  const v = readSessionRaw(AWAY_KEY, null);
  return v && v.startsWith(BASENAME) && !isDesignerOnlyPath(v) ? v : null;
}

// ── builder excursion (T1883) ────────────────────────────────────────────────
// The Start screen sends a Live reader INTO Designer in place (no reload) to
// open a builder surface. That is a mode change the reader did not choose with
// the pill, so it is recorded as an EXCURSION: where it started and from which
// mode. Going Back to that spot (useBuilderExcursionReturn) or picking that mode
// again in the pill (switchInterfaceMode above) undoes it. sessionStorage, like
// the marker, so it survives a reload on the builder page and dies with the tab.
// Deliberately NOT used by every in-place flip: HealthPill.goTo and
// useCarryIntoDesigner stay as they are -- the tester's three reports, and
// the maintainer's decision on T1883, are about the Start screen's doors.
const EXCURSION_KEY = 'edablo_iface_excursion';

/** Call BEFORE the in-place flip, while still standing on the origin. */
export function beginBuilderExcursion() {
  const from = getInterfaceMode();
  if (from === 'design') return;            // already there: nothing to undo
  writeSessionJSON(EXCURSION_KEY, { from, at: window.location.pathname + window.location.search });
}

export function getBuilderExcursion() {
  const v = readSessionJSON(EXCURSION_KEY, null);
  return v && typeof v.from === 'string' && typeof v.at === 'string' ? v : null;
}

export function clearBuilderExcursion() {
  removeSessionKey(EXCURSION_KEY);
}

// ── read namespace ───────────────────────────────────────────────────────────

// True when interface-config GETs should hit the DRAFT namespace.
export function isReadDraft() {
  try { return sessionStorage.getItem(DRAFT_KEY) === '1'; } catch { return false; }
}

// Append ?draft=1 to an interface-config GET path when (and only when) a designer
// is reading the draft side (design OR view-as). Honours an existing query
// string. No-op otherwise -> non-designers, live mode, and flat tenants hit live.
export function withDraft(path) {
  if (!isReadDraft()) return path;
  return path + (path.includes('?') ? '&' : '?') + 'draft=1';
}

// Reconcile the pill mode + read-draft flag from the resolved /me user. Called
// from AuthContext right after /me resolves (before the config pages mount):
//
//   role preview (view_as non-empty) -> viewas    (draft, read-only)
//   previewMode ON,  no role         -> trust marker: 'viewas' (owner) else live
//   previewMode OFF, no role         -> design (designer) else live
//
// read draft iff mode !== live AND the tenant is namespaced AND the user can
// design -- bakes the server gate into the synchronous withDraft() flag.
export function syncInterfaceMode(user) {
  const previewingRole = previewRoles(user).length > 0;
  const previewFlag    = _previewActive();
  const stored         = getInterfaceMode();

  let mode;
  if (previewingRole)   mode = 'viewas';
  else if (previewFlag) mode = (stored === 'viewas') ? 'viewas' : 'live';
  else                  mode = canDesign(user) ? 'design' : 'live';

  const readDraft = mode !== 'live' && !!user?.interface_namespaced && canDesign(user);

  try {
    sessionStorage.setItem(MODE_KEY, mode);
    sessionStorage.setItem(DRAFT_KEY, readDraft ? '1' : '0');
  } catch {}
  return { mode, readDraft };
}

// Drop both flags on logout so the next user (possibly the same tab) reconciles
// from their own /me instead of inheriting a stale mode / namespace.
export function clearInterfaceMode() {
  // T63: also drop the preview flag so the next user in this tab defaults to Live
  // (absent => Live), not the previous user's Designer ('0') choice.
  try {
    sessionStorage.removeItem(MODE_KEY);
    sessionStorage.removeItem(DRAFT_KEY);
    sessionStorage.removeItem(PREVIEW_KEY);
  } catch {}
  removeSessionKey(AWAY_KEY);   // T1924
  removeSessionKey(SNAPSHOT_KEY);   // T2514: the next person does not open in somebody's snapshot
  clearBuilderExcursion();   // T1883
}

// ── device preview (T2591) ───────────────────────────────────────────────────

/** What the page in the preview frame starts with. The frame reads its own keys
 *  (public/prepaint.js, block 0), so nothing here changes this window: Live shows
 *  the published page, Designer and View-As the draft without edit chrome. An open
 *  snapshot goes along, or the preview would show (and save) today's data. */
export function seedDeviceFrame() {
  clearDeviceFrame();
  const put = (key, value) => writeSessionRaw(FRAME_PREFIX + key, value);
  put(MODE_KEY, getInterfaceMode() === 'live' ? 'live' : 'viewas');
  put(PREVIEW_KEY, '1');
  put(DRAFT_KEY, isReadDraft() ? '1' : '0');
  const snapshot = readSessionRaw(SNAPSHOT_KEY);
  if (snapshot !== null) put(SNAPSHOT_KEY, snapshot);
}

export function clearDeviceFrame() {
  listSessionKeys(FRAME_PREFIX).forEach(removeSessionKey);
}
