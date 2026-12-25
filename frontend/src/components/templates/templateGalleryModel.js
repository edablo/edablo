// SPDX-License-Identifier: AGPL-3.0-or-later
// components/templates/templateGalleryModel.js -- T2294: the gallery's decisions,
// kept out of the JSX so they can be tested without a browser.
//
// Three questions the UI keeps asking, each with one answer here:
//   which cards are shown for a filter,
//   what "Use this template" offers for THIS tenant (decision 4 of the ticket),
//   what an apply failure should say.

/** Both kinds in one list, apps first -- an empty tenant can use an app
 *  template at once, a page template only after it has a table. */
export function galleryCards(gallery) {
  const apps = (gallery?.appTemplates || []).map(c => ({ ...c, kind: 'app', rolesOffer: gallery.roles, ownPeople: !!gallery.ownPeople }));
  const pages = (gallery?.pageTemplates || []).map(c => ({ ...c, kind: 'page' }));
  return [...apps, ...pages];
}

/** Categories actually present, in first-seen order ("other" last). */
export function galleryCategories(cards) {
  const seen = [];
  for (const c of cards) {
    const k = c.category || 'other';
    if (!seen.includes(k)) seen.push(k);
  }
  return seen.filter(k => k !== 'other').concat(seen.includes('other') ? ['other'] : []);
}

export function filterCards(cards, { kind = 'all', category = '' } = {}) {
  return cards.filter(c => (kind === 'all' || c.kind === kind)
    && (!category || (c.category || 'other') === category));
}

/** T2593: may the roles of a template be added here? `why` names the reason when not. */
export function rolesOption(card) {
  const need = (card?.roleNames || []).length;
  if (!need) return null;
  const { may = false, free = 0 } = card.rolesOffer || {};
  const why = !may ? 'owner' : free < need ? 'full' : '';
  return { names: card.roleNames.join(', '), possible: !why, why, free, need };
}

/** T2593: pages and tabs "of whoever is signed in" that will show everybody's entries, because
 *  the workspace already has its own list of people. '' = nothing to say. */
export function everyonesNames(card, lang) {
  const names = card?.personalNames || [];
  if (!card?.ownPeople || !names.length) return '';
  return new Intl.ListFormat(lang, { type: 'conjunction' }).format(names);
}

/** What "Use this template" can do here.
 *   app template                  -> create new tables (always possible);
 *     + tenant has tables and the bundle reuses page templates the picker
 *       offers -> ALSO "use my own tables" (pick one of those pages, map it)
 *   page template, tenant has tables -> the mapping flow
 *   page template, no tables         -> blocked, with the app template that
 *                                       brings the tables named as the way out
 * `tableCount` null = still unknown: nothing that depends on it is offered yet. */
export function useOptions(card, { tableCount, cards }) {
  if (!card) return { mode: 'none' };
  if (card.broken) return { mode: 'broken' };
  if (card.kind === 'app') {
    const offered = new Set((cards || []).filter(c => c.kind === 'page' && !c.broken).map(c => c.id));
    const mappable = (card.pageTemplates || []).filter(id => offered.has(id));
    return {
      mode: 'app',
      sampleDefault: tableCount === 0,
      canUseOwnTables: (tableCount || 0) > 0 && mappable.length > 0,
      mappablePages: mappable,
    };
  }
  if (tableCount === null || tableCount === undefined) return { mode: 'unknown' };
  if (tableCount === 0) {
    const via = card.previewFrom?.app
      ? (cards || []).find(c => c.kind === 'app' && c.id === card.previewFrom.app) : null;
    return { mode: 'page-blocked', appInstead: via || null };
  }
  return { mode: 'page-map' };
}

/** The server's refusal of an app apply, as the three things the UI shows. */
export function applyFailure(err) {
  const d = err?.detail && typeof err.detail === 'object' ? err.detail : (err?.body?.detail || null);
  if (err?.status === 409 && !(d && d.error)) return { busy: true, rolledBack: true, leftovers: [], message: '' };
  if (d && d.error === 'template_apply_failed') {
    return { busy: false, rolledBack: d.rolledBack !== false, leftovers: d.leftovers || [], message: d.message || '' };
  }
  // No structured answer (timeout, network): we do NOT know that it was rolled
  // back, so we must not say so.
  return { busy: false, rolledBack: null, leftovers: [], message: err?.message || '' };
}

/** The end of a background job (`last` of /api/templates/status) in the same shape. */
export function jobFailure(last) {
  return { busy: false, rolledBack: last.rolledBack ?? null, leftovers: last.leftovers || [], message: last.message || '' };
}

/** How far a job is, 0-100; null = no number to show (an undo has none). */
export function jobPercent(progress) {
  if (!progress?.total) return null;
  return Math.max(0, Math.min(100, Math.round((progress.done / progress.total) * 100)));
}

const SILENCE_MS = 180000;      // a restart of the server takes under a minute

/** Ask until the job is over -> its `last`. A question without an answer is asked
 *  again (the server may be restarting); after three minutes of silence it throws,
 *  and nobody claims to know how the job ended. `jobId` null = whatever is running. */
export async function followJob({ ask, jobId, onProgress, sleep, now = Date.now, alive = () => true }) {
  let heard = now();
  while (alive()) {
    let s = null;
    try { s = await ask(); heard = now(); } catch (e) {
      if (now() - heard > SILENCE_MS) throw e;
    }
    if (s && !s.running) {
      if (s.last && (!jobId || s.last.jobId === jobId)) return s.last;
      return { ok: false, rolledBack: null, leftovers: [], message: '' };
    }
    if (s) onProgress(s.progress || null);
    await sleep(1000);
  }
  return null;
}
