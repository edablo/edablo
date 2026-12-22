// SPDX-License-Identifier: AGPL-3.0-or-later
// components/sidebarDraft.js — T849: the ONE nav-config model shared by the
// Sidebar Setup modal (SidebarSetupModal) and the in-place sidebar editor
// (SidebarNav + state/sidebarEditStore). Everything here is either a pure
// function over the full-config draft shape
//   { sections: [{ id, label, icon, color, visibleTo, hidden, system,
//                  subs: [{ id, label, icon, url, visibleTo, hidden, thumbBar }] }],
//     globalColor, accentColor, sidebarTone, panel_roles, hideLogo, radius, font }
// or the async bootstrap that builds that shape from the server. Extracted from
// SidebarSetupModal (E3) verbatim so the modal and the live sidebar can never
// drift apart on normalisation, drag semantics or duplicate/delete behaviour.
//
// SAVE RULE (T831 class): a full-config save must NEVER be seeded from the
// FILTERED /api/config/menu render shape (it drops hidden items + visibleTo →
// silent config loss). Bootstrap goes full_config-first, then getMenuAll
// (?all=1, unfiltered) — exactly like the modal always did.
import { arrayMove } from '@dnd-kit/sortable';
import { getSidebarConfig, getMenuAll, duplicatePageConfig, saveSidebarFull } from '../api/system';

const _ICON_COMPAT = {
  lock:'Lock',tag:'Tag',briefcase:'Briefcase',user:'User',check_sq:'CheckSquare',
  wrench:'Wrench',factory:'Factory',cart:'ShoppingCart',warehouse:'Warehouse',
  database:'Database',award:'Award',home:'Home',grid:'LayoutGrid',list:'List',
  settings:'Settings',eye:'Eye',star:'Star',flag:'Flag',map_pin:'MapPin',
  globe:'Globe',zap:'Zap',users:'Users',calendar:'Calendar',clock:'Clock',
  building:'Building',layers:'Layers',tool:'Wrench',gauge:'Gauge',cog:'Cog',
  package:'Package',archive:'Archive',inbox:'Inbox',truck:'Truck',boxes:'Boxes',
  file_text:'FileText',clipboard:'Clipboard',folder:'Folder',book:'Book',
  dollar:'DollarSign',wallet:'Wallet',bar:'BarChart2',trend:'TrendingUp',
  mail:'Mail',phone:'Phone',shield:'Shield',lock2:'LockKeyhole',
  premie:'Award',premia:'Award',
};
const _normIcon = (id) => {
  if (!id || id.startsWith('<')) return null;
  if (_ICON_COMPAT[id]) return _ICON_COMPAT[id];
  if (/^[A-Z]/.test(id)) return id;
  return id.split(/[-_]+/).map(w => w.charAt(0).toUpperCase() + w.slice(1)).join('');
};

export const genId = () => 'x_' + Date.now().toString(36) + Math.random().toString(36).slice(2, 5);

// A nav entry's pageId — the SAME mapping InterfacePage.pathToPageId and the
// backend _nav_page_blocked._pid use (strip /panel, slashes -> dashes, empty ->
// home), with the url-less fallback to the entry's own id. This is the identity
// that decides which page-config file a menu row opens.
export const pageIdOfSub = (sub) => {
  let u = (sub && sub.url) || (sub && sub.id ? '/' + sub.id : '');
  if (u.startsWith('/panel')) u = u.slice(6) || '/';
  return u.replace(/^\//, '').replace(/\//g, '-') || 'home';
};

export const normSub = (b) => ({
  id: b.id || genId(),
  label: b.label || '',
  icon: b.icon ?? null,
  url: b.url || '',
  visibleTo: b.visibleTo ?? null,
  ownerOnly: !!b.ownerOnly,   // T918: the other half of the canonical perms pair
  hidden: !!b.hidden,
  // T1534: on the phone's bottom bar. Declared HERE and in router_menu's
  // projection, because BOTH build an explicit object and a key absent from
  // either is dropped in silence -- the editor would save it, the normaliser
  // would forget it on the next load, and the bar would never see it.
  // test_sidebar_sub_keys.py holds the two lists together.
  thumbBar: !!b.thumbBar,
});

// T1534: how many entries sit on the phone's bottom bar, and the ceiling.
//
// FOUR IS ENFORCED IN THE EDITOR, NOT IN THE RENDERER (the maintainer): at five the
// labels start breaking at 390px, and the honest place to say so is where the
// fifth is being switched on -- refusing there, with a reason. A renderer that
// silently dropped the fifth would hide a configuration its owner made and could
// not see fail.
//
// Counted over the WHOLE draft, not per section: the bar has no sections, so two
// sections with three flagged entries each are five too many even though neither
// section looks wrong on its own. That is exactly why this lives here, beside the
// model both editors share, and not inside one section's component.
export const THUMB_MAX = 4;
export const countThumbTabs = (draft) =>
  ((draft && draft.sections) || []).reduce(
    (n, sec) => n + ((sec && sec.subs) || []).filter(sub => sub && sub.thumbBar).length, 0);

export const normSec = (s) => ({
  id: s.id || genId(),
  label: s.label || '',
  icon: _normIcon(s.icon ?? null),
  color: s.color ?? null,
  visibleTo: s.visibleTo ?? null,
  ownerOnly: !!s.ownerOnly,   // T918
  hidden: !!s.hidden,
  system: !!s.system,
  subs: (s.subs || s.subsections || []).map(normSub),
});

// ── bootstrap ────────────────────────────────────────────────────────────────
// Build the editable draft from the server: saved full_config.json wins; when a
// tenant has never saved one, seed from the UNFILTERED menu (?all=1) + the
// legacy `hidden` id list. Fetch failures degrade to an empty seed — callers
// that intend to SAVE must treat an empty `sections` as "do not persist"
// (sidebarEditStore does); the Setup modal may still open on it (fresh tenant).
// T1782: the revision handshake, in ONE place because there are TWO writers
// (the Setup modal and the in-place editor) and a guard that works on one
// screen and not the other is worse than no guard -- it would depend on which
// way somebody happened to save.
//
// `_rev` is the revision the CURRENT draft was read at. It is module state
// beside the draft itself rather than a field on the config, for the reason
// T1767 found the hard way: the config object is replaced on every edit, and a
// revision carried inside it gets copied forward into payloads where it no
// longer means "what I read".
//
// ⚠ ACCEPTING THE RETURNED REVISION IS NOT AN OPTIONAL EXTRA. Without it the
// client keeps the rev it read at bootstrap, so its SECOND save is stale
// against its own first, and every save after that gets a 409 -- the guard
// refusing the only person it exists to defend.
let _rev = null;

/** Save the nav, stating which revision this payload is based on, and adopt
 *  whatever revision the server writes. Both writers go through here. */
export async function saveSidebarWithRev(payload) {
  const res = await saveSidebarFull({ ...payload, _rev });
  if (res && Number.isFinite(res._rev)) _rev = res._rev;
  return res;
}

/** T1782: a 409 from this endpoint has ONE cause and it is not a failure.
 *  "Sidebar save failed: …" is the wrong sentence for it -- nothing broke, and
 *  nothing the person can retry will help: somebody else saved a newer menu and
 *  the way forward is to load it. T1767 split the same two readings apart in
 *  SaveErrorBanner for page configs, on the same grounds.
 *  Returns the sentence to show, or null when this is an ordinary failure and
 *  the caller's own wording is right. */
export const STALE_SIDEBAR_CODE = 'stale_sidebar_config';
export function staleSidebarMessage(err) {
  return err?.code === STALE_SIDEBAR_CODE
    ? 'Menu was changed by someone else — reload to edit the latest version.'
    : null;
}

/** T2297: the save toast NAMES the look it wrote when colour or tone changed.
 *  Contoso rev 7: the dialog opened on {amber, dark} and saved {olive, light}
 *  (one POST, 27 s later, then Publish) and the owner remembered choosing dark.
 *  The code does not drop the tone (verify_t2297_sidebar_tone.cjs, 6 paths), so
 *  the only way there is a click on "Light" -- and nothing said so. Now the
 *  sentence carries both values, so a wrong pick is visible at the moment of
 *  the save instead of after Publish. `labelOf(id)` -> colour label. */
export function sidebarSaveMessage(before, after, namespaced, labelOf = (id) => id) {
  const tone = (t) => (t === 'dark' ? 'dark' : 'light');
  const head = namespaced ? 'Saved to draft' : 'Sidebar saved';
  const tail = namespaced ? ' Publish to show it in Live and to your team.' : '';
  const b = before || {}, a = after || {};
  const lookChanged = (b.globalColor ?? null) !== (a.globalColor ?? null) || tone(b.sidebarTone) !== tone(a.sidebarTone);
  if (!lookChanged) return head + '.' + tail;
  const colour = a.globalColor ? (labelOf(a.globalColor) || a.globalColor) : 'Default';
  return head + ': sidebar ' + colour + ', ' + tone(a.sidebarTone) + ' tone.' + tail;
}

/** The revision the draft in hand was read at (null = none known yet). */
export const sidebarDraftRev = () => _rev;

export async function loadSidebarDraft() {
  let cfg = {};
  try { cfg = await getSidebarConfig(); } catch { cfg = {}; }
  const full = cfg && cfg.full;
  let mres = {};
  try { mres = await getMenuAll(); } catch { mres = {}; }
  const menuAll = (mres && mres.menu) || [];
  let sections;
  if (full && Array.isArray(full.sections) && full.sections.length) {
    const menuIconMap = {};
    menuAll.forEach(it => { if (it.id) menuIconMap[it.id] = it.icon ?? null; });
    sections = full.sections.map(s => {
      const n = normSec(s);
      if (!n.icon && menuIconMap[n.id]) n.icon = menuIconMap[n.id];
      return n;
    });
  } else {
    const hiddenSet = new Set(Array.isArray(cfg && cfg.hidden) ? cfg.hidden : []);
    sections = menuAll.map(it => normSec({
      id: it.id,
      label: it.label,
      icon: it.icon,
      color: it.color ?? null,
      visibleTo: it.visibleTo ?? null,
      ownerOnly: !!it.ownerOnly,
      hidden: it.hidden ?? hiddenSet.has(it.id),
      subs: (it.subsections || []).map(s => ({
        id: s.id,
        label: s.label,
        icon: s.icon,
        url: s.url,
        visibleTo: s.visibleTo ?? null,
        ownerOnly: !!s.ownerOnly,
        hidden: s.hidden ?? hiddenSet.has(s.id),
      })),
    }));
  }
  const seed = {
    sections,
    globalColor: (full && full.globalColor) ?? (cfg && cfg.color) ?? null,
    accentColor: (full && full.accentColor) ?? (cfg && cfg.accentColor) ?? null, // T938: optional accent override
    sidebarTone: (((full && full.sidebarTone) ?? (cfg && cfg.sidebarTone)) === 'dark') ? 'dark' : 'tint', // T952
    panel_roles: (full && full.panel_roles) ?? (cfg && cfg.panel_roles) ?? {},
    hideLogo: !!(full && full.hideLogo),
    radius: (full && full.radius) ?? null, // T1923: tenant corners; null = default (state/tenantLook.js)
    font: (full && full.font) ?? null,     // T1923: tenant UI font; null = default
  };
  // Bootstrap RESETS the revision: a fresh read is the only moment we know what
  // the draft in hand is based on. A stale value surviving a reload would make
  // the next save refuse for no reason.
  _rev = (full && Number.isFinite(full._rev)) ? full._rev : null;
  return { seed, logoUrl: (cfg && cfg.logoUrl) || null, logoDarkUrl: (cfg && cfg.logoDarkUrl) || null };
}

// Render-shape projection: what Sidebar/SidebarNav consume ({subsections},
// hidden filtered out). Used for the modal's live preview AND the in-place
// editor's optimistic render. visibleTo is carried so the Sidebar role-narrow
// for a non-owner-role designer keeps working on previews too.
//
// includeHidden (T849b): the in-place editor passes true so a designer SEES
// hidden items greyed out IN PLACE (they carry hidden:true down to SidebarNav)
// instead of them vanishing from the nav the moment they are hidden. Live and
// the Setup-modal preview keep the default (false) -- an end user must never
// receive a hidden item, and the server filters them out independently anyway.
export function previewFromDraft(draft, includeHidden = false) {
  return (draft?.sections || [])
    .filter(s => includeHidden || !s.hidden)
    .map(s => ({
      id: s.id,
      label: s.label,
      icon: s.icon,
      color: s.color,
      hidden: !!s.hidden,
      visibleTo: s.visibleTo ?? null,
      ownerOnly: !!s.ownerOnly,
      subsections: (s.subs || [])
        .filter(b => includeHidden || !b.hidden)
        .map(b => ({ id: b.id, label: b.label, url: b.url || ('/' + b.id), icon: b.icon, hidden: !!b.hidden, visibleTo: b.visibleTo ?? null, ownerOnly: !!b.ownerOnly })),
    }));
}

// ── pure mutators (cfg -> cfg'; same-reference return = no-op) ───────────────
export const patchSectionIn = (prev, secId, f) => ({
  ...prev,
  sections: prev.sections.map(s => s.id === secId ? { ...s, ...f } : s),
});

export const patchSubIn = (prev, secId, subId, f) => ({
  ...prev,
  sections: prev.sections.map(s => s.id !== secId ? s : {
    ...s, subs: (s.subs || []).map(b => b.id === subId ? { ...b, ...f } : b),
  }),
});

export const addSubIn = (prev, secId, sub = {}) => ({
  ...prev,
  sections: prev.sections.map(s => s.id !== secId ? s : {
    ...s, subs: [...(s.subs || []), normSub({ id: genId(), label: 'New subsection', url: '', ...sub })],
  }),
});

export const addSectionIn = (prev, sec = {}) => ({
  ...prev,
  sections: [...prev.sections, normSec({ id: genId(), label: 'New section', ...sec })],
});

// T2294: where a page created FROM A TEMPLATE lands in the menu is decided on
// the SERVER now (backend/app_template_apply.add_page_to_menu -- first
// non-system section, or a new one named after the template; never a system
// section). The two helpers that did it here on the setup's in-memory draft
// went with the second picker; the rule and its three cases are guarded in
// backend/scripts/test_app_template_apply.py.

// T878 — DUPLICATE MEANS A NEW PAGE. Both duplicate helpers below reset the
// copy's `url` to '' so it resolves to its own id (see pageIdOfSub). They used
// to carry the source url over: the clone got a fresh entry id but pointed at
// the SAME pageId, so two menu rows shared ONE page-config file. Editing either
// row edited "both" (they were one page), and the nav highlighted both entries
// at once, because active-state matches on pathname and both matched. Content
// is carried across separately by duplicatePageConfig() — the nav model stays
// pure and knows nothing about page storage.
//
// The `ids` / `newId` parameters exist so a caller can PRE-GENERATE the ids it
// needs to name the page copies, and so the mutator stays a pure function of
// cfg: React may invoke a setState updater twice (StrictMode), and an internally
// generated id would differ between runs.
// Carry the page CONTENT onto the freshly-minted pageIds of a duplicate.
// Best-effort by design: the server refuses to clobber an existing target and
// no-ops on a source that was never saved, so a failure here costs the copy its
// widgets, never the nav edit that already succeeded.
export function copyDuplicatedPages(copies) {
  return Promise.all((copies || [])
    .filter(c => c && c.from && c.to && c.from !== c.to)
    .map(c => duplicatePageConfig(c.from, c.to).catch(() => null)));
}

export const planSectionDuplicate = (cfg, secId) => {
  const src = (cfg?.sections || []).find(s => s.id === secId);
  if (!src) return null;
  const subIds = {};
  const copies = [];
  (src.subs || []).forEach(b => {
    const to = genId();
    subIds[b.id] = to;
    copies.push({ from: pageIdOfSub(b), to });
  });
  return { secId: genId(), subIds, copies };
};

export const planSubDuplicate = (cfg, secId, subId) => {
  const sec = (cfg?.sections || []).find(s => s.id === secId);
  const sub = sec && (sec.subs || []).find(b => b.id === subId);
  if (!sub) return null;
  const newId = genId();
  return { newId, copies: [{ from: pageIdOfSub(sub), to: newId }] };
};

export const duplicateSectionIn = (prev, secId, ids = null) => {
  const idx = prev.sections.findIndex(s => s.id === secId);
  if (idx < 0) return prev;
  const src = prev.sections[idx];
  const subIds = (ids && ids.subIds) || {};
  const copy = {
    ...src, id: (ids && ids.secId) || genId(), label: src.label + ' copy',
    subs: (src.subs || []).map(b => ({ ...b, id: subIds[b.id] || genId(), url: '' })),
  };
  const sections = [...prev.sections];
  sections.splice(idx + 1, 0, copy);
  return { ...prev, sections };
};

export const deleteSectionIn = (prev, secId) => ({
  ...prev, sections: prev.sections.filter(s => s.id !== secId),
});

// T1859: the page ids a delete would strand -- a sub's id IS its pageId, so a
// section strands one page per sub, a sub strands its own.
export const pageIdsUnder = (cfg, secId, subId = null) => {
  const sec = (cfg?.sections || []).find(s => s.id === secId);
  if (!sec) return [];
  const subs = (sec.subs || []).filter(b => b && b.id && (subId == null || b.id === subId));
  return subs.map(b => b.id);
};

export const duplicateSubIn = (prev, secId, subId, newId = null) => ({
  ...prev,
  sections: prev.sections.map(s => {
    if (s.id !== secId) return s;
    const subs = [...(s.subs || [])];
    const idx = subs.findIndex(b => b.id === subId);
    if (idx < 0) return s;
    subs.splice(idx + 1, 0, { ...subs[idx], id: newId || genId(), url: '', label: subs[idx].label + ' copy' });
    return { ...s, subs };
  }),
});

export const deleteSubIn = (prev, secId, subId) => ({
  ...prev,
  sections: prev.sections.map(s => s.id !== secId ? s : {
    ...s, subs: (s.subs || []).filter(b => b.id !== subId),
  }),
});

// Step / edge move of a section, computed over the non-system sections in
// DISPLAY order. T849b: hidden sections are rendered (greyed) in the designer,
// so they are legitimate move neighbours -- skipping them would make "Move up"
// jump over a row the designer can see.
export const moveSectionIn = (prev, secId, where) => {
  const arr = prev.sections;
  const idx = arr.findIndex(s => s.id === secId);
  if (idx < 0) return prev;
  const visIdxs = arr.map((s, i) => i).filter(i => !arr[i].system);
  const vpos = visIdxs.indexOf(idx);
  if (vpos < 0) return prev;
  let target;
  if (where === 'top') target = visIdxs[0];
  else if (where === 'bottom') target = visIdxs[visIdxs.length - 1];
  else target = visIdxs[vpos + where];
  if (target == null || target === idx) return prev;
  return { ...prev, sections: arrayMove(arr, idx, target) };
};

// Drag-free cross-section move ("Move to section" in the context menu):
// the subsection is appended at the end of the target section.
export const moveSubToSectionIn = (prev, subId, targetSecId) => {
  const sections = prev.sections.map(s => ({ ...s, subs: [...(s.subs || [])] }));
  let si = -1, sj = -1;
  for (let i = 0; i < sections.length; i++) {
    const j = sections[i].subs.findIndex(x => x.id === subId);
    if (j >= 0) { si = i; sj = j; break; }
  }
  const di = sections.findIndex(s => s.id === targetSecId);
  if (si < 0 || di < 0 || di === si) return prev;
  const [moving] = sections[si].subs.splice(sj, 1);
  sections[di].subs.push(moving);
  return { ...prev, sections };
};

// ── drag-end resolver ────────────────────────────────────────────────────────
// The single resolver for BOTH DndContexts (Setup modal + live sidebar).
// ids: 'S:<sectionId>' | 'B:<subId>'. Handles section reorder, sub reorder
// within a section, and cross-section sub moves (drop on a section header =
// append at its end). Returns prev unchanged for every no-op.
export function resolveDragEnd(prev, aid, oid) {
  if (!aid || !oid || aid === oid) return prev;
  if (aid.startsWith('S:') && oid.startsWith('S:')) {
    const ids = prev.sections.map(s => 'S:' + s.id);
    const from = ids.indexOf(aid), to = ids.indexOf(oid);
    if (from < 0 || to < 0 || from === to) return prev;
    return { ...prev, sections: arrayMove(prev.sections, from, to) };
  }
  if (!aid.startsWith('B:')) return prev;
  const subId = aid.slice(2);
  const sections = prev.sections.map(s => ({ ...s, subs: [...(s.subs || [])] }));
  let si = -1, sj = -1;
  for (let i = 0; i < sections.length; i++) {
    const j = sections[i].subs.findIndex(x => x.id === subId);
    if (j >= 0) { si = i; sj = j; break; }
  }
  if (si < 0) return prev;
  const moving = sections[si].subs[sj];
  if (oid.startsWith('S:')) {
    const di = sections.findIndex(s => 'S:' + s.id === oid);
    if (di < 0 || di === si) return prev;
    sections[si].subs.splice(sj, 1);
    sections[di].subs.push(moving);
    return { ...prev, sections };
  }
  const overSubId = oid.slice(2);
  let di = -1;
  for (let i = 0; i < sections.length; i++) {
    if (sections[i].subs.some(x => x.id === overSubId)) { di = i; break; }
  }
  if (di < 0) return prev;
  if (di === si) {
    const dj = sections[si].subs.findIndex(x => x.id === overSubId);
    sections[si].subs = arrayMove(sections[si].subs, sj, dj);
  } else {
    sections[si].subs.splice(sj, 1);
    const insertAt = sections[di].subs.findIndex(x => x.id === overSubId);
    sections[di].subs.splice(insertAt < 0 ? sections[di].subs.length : insertAt, 0, moving);
  }
  return { ...prev, sections };
}
