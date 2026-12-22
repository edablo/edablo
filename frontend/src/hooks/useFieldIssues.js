// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/useFieldIssues.js — [T818] "is this field broken?" for any column picker,
// and [T972] the single client-side owner of the tenant health scan.
//
// T694/S1 put the whole tenant health scan behind ONE indexed query
// (`health_scan.py`, 30 s memo) and exposed it as GET /api/issues. T818 gave the
// column pickers their own hook so the broken marker stopped being a Raw Data
// exclusive. What T818 did NOT do was retire RawDataPage's private copy of the
// same fetch — and the two copies then drifted: the page refetched on its
// `schemaVer` counter, which T197 deliberately stopped bumping for plain field
// EDITS (a remount would blank the grid). Repairing a broken field therefore
// left its red header triangle standing until F5, while the picker two clicks
// away had already cleared it.
//
// So the scan lives here once, for everyone:
//   * ONE module-level cache + ONE `edablo:schema-changed` listener, shared by
//     every mounted consumer. Four column pickers on screen = one request, not
//     four, and a repair clears every surface in the same tick.
//   * The refresh is debounced (a single save can fire two schema-changed
//     events) and force=1, because the 30 s server memo would otherwise answer
//     with the pre-repair truth while the user stares at the field.
//   * Out-of-order protection: a late in-flight response never overwrites a
//     newer one (seq token), so a slow first load cannot resurrect old issues.
//
// Scope notes:
//   * [T1149] /api/issues now sits behind the DESIGNER capability, not owner:
//     raw-browse is that same capability, and it already lists every field name
//     in Raw Data, so an owner-only bar here protected nothing it did not also
//     hand over two clicks away. The fetch mirrors that bar and simply yields an
//     empty map for everyone else — never an error, never a 403 in the logs.
//   * The gate deliberately does NOT include `previewMode`: the Health Center
//     pill must be readable in LIVE, which is the whole point of the feature.
//     It DOES include notPreviewing() — while previewing a business role the
//     signal has to vanish, because that role will never see it (T940 parity:
//     a preview that shows more than the real thing is a preview that lies).
//     The cache is keyed by user id and dropped on change.
//   * Fail-silent throughout: a broken diagnostics call must not take the
//     column list (or the whole Raw Data page) with it.
import { useEffect, useMemo, useReducer } from 'react';
import { apiGet } from '../api/client';
import { useAuth } from '../context/AuthContext';
import { canDesign, notPreviewing } from '../utils/roles';

// Picker rows are keyed "field_XXXX" already; normalise anyway so a numeric id
// works too (Baserow ids travel both ways through this codebase).
export const fieldIssueKey = (fieldId) => `field_${String(fieldId).replace(/^field_/, '')}`;

// Stable identity for "nothing to report" — a fresh [] every render would defeat
// the useMemo in every consumer.
const EMPTY = [];

// How long a cached scan is served to a newly mounted consumer before it is
// refreshed in the background. Schema changes refresh immediately (event); this
// only covers drift from elsewhere (an automation, another tab).
const STALE_MS = 60_000;
const REFRESH_DEBOUNCE_MS = 200;

let _issues   = null;   // last scan, tenant-wide; null = never loaded
let _scope    = null;   // user id the cache belongs to
let _at       = 0;      // when _issues was filled
let _inflight = null;
let _seq      = 0;      // only the newest request may write _issues
let _debounce = null;
const _subs = new Set();

function _emit() {
  for (const fn of Array.from(_subs)) {
    try { fn(); } catch { /* one dead subscriber must not stop the rest */ }
  }
}

function _load(force) {
  if (_inflight && !force) return _inflight;
  const mine = ++_seq;
  const p = apiGet(`/api/issues${force ? '?refresh=1' : ''}`)
    .then(d => { if (mine === _seq) { _issues = Array.isArray(d?.issues) ? d.issues : EMPTY; _at = Date.now(); } })
    .catch(() => { if (mine === _seq) { _issues = EMPTY; _at = Date.now(); } })
    .finally(() => {
      if (_inflight === p) _inflight = null;
      if (mine === _seq) _emit();
    });
  _inflight = p;
  return p;
}

// T1284: an explicit rescan for a caller that KNOWS it just changed what the
// scan reads. The event listeners below cover the Designer's own saves; a
// publish is not one of those -- it changes the LIVE copy, and the signal that
// would have carried it (`signalInterfaceDirty`) means "unpublished changes
// exist", i.e. the opposite of what a publish just did.
export function refreshHealthIssues() {
  clearTimeout(_debounce);
  _debounce = setTimeout(() => _load(true), REFRESH_DEBOUNCE_MS);
}

function _onSchemaChanged() {
  clearTimeout(_debounce);
  _debounce = setTimeout(() => _load(true), REFRESH_DEBOUNCE_MS);
}

// T1280 (the maintainer: "usunalem juz dwa bledy a nadal pokazuje je"). Until this, a
// rescan was triggered ONLY by `edablo:schema-changed` -- the field layer. That
// was right while every domain here was about FIELDS, and wrong the moment
// T1277 added the `config` domain, whose issues are fixed by editing an
// INTERFACE SETTING: removing a dead sort in a widget's setup changes no
// schema, fires no schema event, and left the row on screen for up to a minute
// after the repair. Fixing something and being told it is still broken teaches
// people to distrust the badge, which costs more than the badge is worth.
//
// `edablo:interface-draft-changed` already fires on EVERY interface config save
// (page/widget configs via usePageEditor, record layouts and forms via the API
// layer) -- it is what lights the Publish badge. Reused rather than invented:
// a second event for the same fact is a second thing to forget to dispatch.
// Shares the debounce with the schema path because the designer autosaves.

function _ensure(scope) {
  if (_scope !== scope) { _scope = scope; _issues = null; _at = 0; _inflight = null; _seq += 1; }
  if (_inflight) return;
  if (_issues === null || Date.now() - _at > STALE_MS) _load(false);
}

function _subscribe(fn) {
  _subs.add(fn);
  if (_subs.size === 1) {
    window.addEventListener('edablo:schema-changed', _onSchemaChanged);
    window.addEventListener('edablo:interface-draft-changed', _onSchemaChanged);
  }
  return () => {
    _subs.delete(fn);
    if (_subs.size === 0) {
      window.removeEventListener('edablo:schema-changed', _onSchemaChanged);
      window.removeEventListener('edablo:interface-draft-changed', _onSchemaChanged);
      clearTimeout(_debounce);
    }
  };
}

// The shared subscription. Returns the raw issue list (tenant-wide) — the two
// exported hooks below are thin selectors over it.
function useIssueScan() {
  const { user } = useAuth();
  const mayRead = canDesign(user) && notPreviewing(user);
  const scope = mayRead ? String(user?.id ?? 'designer') : null;
  const [, rerender] = useReducer(n => n + 1, 0);

  useEffect(() => {
    if (!mayRead) return undefined;
    _ensure(scope);
    return _subscribe(rerender);
  }, [mayRead, scope]);

  return mayRead ? (_issues || EMPTY) : EMPTY;
}

// field_key -> {severity, code, brokenOf} for ONE table. Pass null to opt out.
export default function useFieldIssues(tableId) {
  const issues = useIssueScan();
  return useMemo(() => {
    const m = {};
    if (tableId == null || tableId === '') return m;
    const tid = String(tableId);
    for (const iss of issues) {
      if (!iss?.field_key || String(iss.table_id) !== tid) continue;
      const severity = iss.severity === 'error' ? 'error' : 'warn';
      const entry = {
        severity,
        code: iss.code || '',
        brokenOf: iss.detail?.broken_of || [],
      };
      // One field can carry several issues; the worst one wins the marker.
      const prev = m[iss.field_key];
      if (!prev || (prev.severity !== 'error' && severity === 'error')) m[iss.field_key] = entry;
    }
    return m;
  }, [issues, tableId]);
}

// T235: tableId(string) -> {error, warn} counts for the whole tenant — the Raw
// Data sidebar status dots, so brokenness is visible without opening each table.
export function useIssueCounts() {
  const issues = useIssueScan();
  return useMemo(() => {
    const counts = {};
    for (const iss of issues) {
      // T1149 S4: FIELD domain only. The scan now also reports failing webhooks
      // and automations, but this feeds the Raw Data table dot, whose tooltip
      // says "N broken fields · N unresolved references" -- counting a webhook
      // there would make that sentence a lie about the schema. Those domains
      // have their own home in the Topbar Health panel, which names each one.
      if (iss?.table_id == null || iss.domain !== 'field') continue;
      const tid = String(iss.table_id);
      const bucket = counts[tid] || (counts[tid] = { error: 0, warn: 0 });
      bucket[iss.severity === 'error' ? 'error' : 'warn'] += 1;
    }
    return counts;
  }, [issues]);
}

// T1149: the raw tenant-wide list, for the Health Center pill/drawer — the one
// consumer that groups by DOMAIN rather than selecting a single table. Same
// shared subscription as the two selectors above, so the pill costs no extra
// request and clears in the same tick as the header triangles.
export function useHealthIssues() {
  return useIssueScan();
}
