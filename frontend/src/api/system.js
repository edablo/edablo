// SPDX-License-Identifier: AGPL-3.0-or-later
// api/system.js — menu, sidebar, system helpers
// Baserow data functions live in api/baserow.js

import { apiGet, apiPost, apiDelete, apiFetch } from './client';
import { isDeviceFrame } from '../state/deviceFrame';
import { withDraft } from '../state/interfaceView';   // T58: owner draft/live read namespace
import { fetchMenuCached, peekMenuCached } from '../state/menuCache';  // T105: single-flight dedup of /api/config/menu

// T105: App/Sidebar/Topbar/InterfacePage each fetch the menu on load -> ~5 identical
// GETs per navigation. Route through fetchMenuCached (single-flight + brief cache,
// keyed by the variant-specific URL; invalidated on edablo:menu-changed).
export const getMenu    = () => fetchMenuCached(withDraft('/api/config/menu'));
// Last-known menu (ignores cache freshness) to seed Sidebar's initial state on
// remount — same variant-specific URL key as getMenu so draft/live stay separate.
export const peekMenu   = () => peekMenuCached(withDraft('/api/config/menu'));
export const getMenuAll = () => fetchMenuCached(withDraft('/api/config/menu?all=1'));

// T56: View-As accepts a role SET. Pass an array (or a single role string);
// empty array clears the preview (owner mode). Sent as a CSV `roles` param.
export const setViewAs    = (roles) => {
  if (isDeviceFrame()) return Promise.resolve(null);   // T2591: View-As is one per session, so the preview must not move it for the window around it
  const list = Array.isArray(roles) ? roles : (roles ? [roles] : []);
  return apiPost('/panel/set-view-as', { roles: list });   // T2410: a POST, not a GET that changes the session
};
// T989: RAM-only telemetry snapshot for the Topbar DevStatsPill (safe to poll).
export const getDevStats  = () => apiGet('/panel/dev-stats');

export const getSidebarConfig  = () => apiGet(withDraft('/api/sidebar/config'));
// The sidebar editor saves the whole nav config in one shot; the six
// per-field POST helpers (labels/panel-roles/color/order/hidden/extra) had no
// callers left and their routes are gone with them.
export const saveSidebarFull   = (cfg)   => apiPost('/api/sidebar/config/full', cfg);
// T1084 S2b: page configs no menu entry points at (designer-gated, read-only).
export const getUnlinkedPages  = () => apiGet('/api/sidebar/unlinked-pages');
export const deleteUnlinkedPage = (pageId) => apiDelete(`/api/sidebar/unlinked-pages/${encodeURIComponent(pageId)}`);
// T1809: the mirror of the line above -- menu entries whose page config is gone.
export const getDanglingEntries = () => apiGet('/api/sidebar/dangling-entries');
// T878: copy a page's config onto a NEW pageId (duplicated nav entry). Server
// refuses to clobber an existing target and no-ops on a source that was never
// saved, so callers may fire it best-effort.
export const duplicatePageConfig = (from, to) => apiPost(`/api/page-config/${encodeURIComponent(to)}/duplicate`, { from });

// T1542 page templates. listTemplates returns the catalogue WITH each template's
// `requires` list, because the picker cannot ask for anything until it knows what
// the template needs -- and it names the requirements in the template's own words.
export const listTemplates = () => apiGet('/api/templates');
// applyTemplate writes the layout into `pageId` with the tenant's tables/fields
// substituted. It REFUSES (422 {problems:[...]}) when the mapping does not match
// the declared field types -- that refusal is the feature, not an edge case: a
// template silently attached to the wrong table renders an empty page and the
// owner concludes the panel is broken.
// T2294: the gallery never mints a page id or touches a sidebar draft --
// `addToMenu` makes the server create the page AND its menu entry, so there is
// one place that applies a template. (`pageId` stays for the AI builder.)
export const applyTemplate = (templateId, mapping, lang) =>
  apiPost(`/api/templates/${encodeURIComponent(templateId)}/apply`, { mapping, addToMenu: true, lang: lang || 'en' });
// T2294 template gallery. The interface language lives in the browser, so every
// call that returns text names it.
export const getTemplateGallery = (lang) =>
  apiGet(`/api/templates/gallery?lang=${encodeURIComponent(lang || 'en')}`);
export const getTemplatePreview = (kind, id, lang) =>
  apiGet(`/api/templates/preview?kind=${encodeURIComponent(kind)}&id=${encodeURIComponent(id)}&lang=${encodeURIComponent(lang || 'en')}`);
// Creates tables + pages + a menu section, or nothing: a failure answers
// {detail: {error: 'template_apply_failed', rolledBack, leftovers, message}}.
// T2593: the server works in the background and answers {jobId} at once; the rest
// is told by getTemplateStatus (components/templates/useTemplateJob.js).
export const applyAppTemplate = (templateId, body) =>
  apiPost(`/api/templates/app/${encodeURIComponent(templateId)}/apply`, { ...body, background: true });
export const getTemplateStatus = () => apiGet('/api/templates/status', { noOfflineReport: true });
export const moveTemplateDates = (applyId) => apiPost('/api/templates/sample-data/move-dates', { applyId });
export const getTemplateSampleData = () => apiGet('/api/templates/sample-data', { noOfflineReport: true });
export const removeTemplateSampleData = (applyId) =>
  apiPost('/api/templates/sample-data/remove', applyId ? { applyId } : {});
// T2186: variant 'dark' = the optional dark-theme logo next to the light one.
const _logoQs = (variant) => (variant === 'dark' ? '?variant=dark' : '');
export const deleteSidebarLogo = (variant) => apiDelete('/api/sidebar/logo' + _logoQs(variant));
export const uploadSidebarLogo = async (file, variant) => {
  const fd = new FormData();
  fd.append('logo', file);
  const res = await apiFetch('/api/sidebar/logo' + _logoQs(variant), { method: 'POST', body: fd, timeoutMs: 0 });
  if (!res.ok) {
    let m = 'Logo upload failed: ' + res.status;
    try { const j = await res.json(); m = j?.detail ?? j?.error ?? m; } catch {}
    throw new Error(m);
  }
  return res.json();
};
