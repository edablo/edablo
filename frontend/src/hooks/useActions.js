// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/useActions.js
// E2 (action buttons), slice 1. Runs a widget-level action button through the
// server-authoritative endpoint POST /api/actions/run. The client sends only
// identifiers (pageId / widgetId / buttonId) + optional context; the server
// re-derives the action, the role gate and the URL from the page config on
// disk. The hook owns the pending state and turns the typed response into a
// user-visible effect (slice 1: kind 'url' -> open in a new tab).
//
// Later slices add kinds (n8n / endpoint / built-in CRUD); their results will
// be dispatched here too (toast + optional SSE refresh) without touching the
// button component.

import { useState, useCallback, useRef } from 'react';
import { useTranslation } from 'react-i18next';
import { apiPost } from '../api/client';
import { getBrRecord, patchBrRecord } from '../api/baserow';   // T1528: setValues writes the ORDINARY way
import { undoStore } from '../state/undoStore';
import { writeLinked, undoGap } from '../utils/alsoSet';   // T2602
import { pressWritten, PRESS_TIMEOUT_MS } from '../utils/buttonPress';   // T2700
import { showToast } from '../utils/toast';
import { showActionResult } from '../utils/actionResult';   // T2328: result window
import { isReadDraft } from '../state/interfaceView';
import { safeHttpUrl, safeHref } from '../utils/safeUrl';

export default function useActions({ pageId, widgetId, recordLayout = null, prefillRef = null } = {}) {
  // T1958: on a RECORD surface the write events below must name the record
  // widget and its host table -- that is the pair the server's record branch
  // resolves (resolve_op_context 'record'). The page pair alone cannot find a
  // widget that lives in record_layouts/<table>.json, and before this ticket a
  // record-card strip passed no page pair at all, so every delete / setValues /
  // form create from a card went out anonymous and the T1269 gate refused it.
  const recordTableId = recordLayout?.tableId ?? null;
  const writeWidgetId = recordLayout ? (recordLayout.widgetId ?? null) : widgetId;
  const [pendingId, setPendingId] = useState(null);  // buttonId currently running
  const pendingRef = useRef(null);
  const { t } = useTranslation('common');

  const run = useCallback(async (button, context = {}) => {
    if (!button) return;
    const buttonId = button.buttonId || button.id;
    if (!buttonId) { showToast(t('actions.noId')); return; }
    // Guard against double-fire while a run is in flight.
    if (pendingRef.current) return;
    pendingRef.current = buttonId;
    setPendingId(buttonId);
    try {
      const named = recordLayout ? { recordLayout, buttonId, context } : { pageId, widgetId, buttonId, context };
      const res = await apiPost('/api/actions/run', recordLayout ? named : { ...named, draft: isReadDraft() }, { timeoutMs: PRESS_TIMEOUT_MS });
      // Typed dispatch on the server response.
      // T2413: the address comes from the server (button config / a record) -- a
      // protocol check here is the first line, whatever the server validated.
      // T2448: open the NORMALISED address (www.firma.pl -> https://www.firma.pl), never the raw one --
      // the raw value is a path inside the panel to the browser.
      const target = res && res.kind === 'url' && res.url ? (safeHttpUrl(res.url) || safeHref(res.url)) : '';
      if (res && res.kind === 'url' && res.url && !target) {
        showToast(t('actions.blockedUrl'));
      } else if (res && res.kind === 'url' && res.url) {
        // T1956: an address taken from the record that points back INTO the panel
        // (same host) opens in this tab -- it is navigation, not an external site.
        let sameHost = false;
        try { sameHost = res.source && res.source !== 'static' && new URL(target, window.location.href).host === window.location.host; } catch { sameHost = false; }
        if (sameHost) window.location.assign(target);
        else window.open(target, '_blank', 'noopener,noreferrer');
      } else if (res && res.kind === 'form' && res.tableId) {
        // T915: carry the parent record into the form. `context` is what the
        // strip already sends to /api/actions/run: on a record surface it holds
        // {tableId, rowId} of the RECORD the button sits on -- not res.tableId,
        // which is the table the form CREATES into. Without this, a form opened
        // from a record had no idea which record it came from, and a link field
        // pointing back at that record's table stayed empty. Omitted (null) on a
        // page canvas, where there is no parent row.
        const parentCtx = (context?.tableId != null && context?.rowId != null)
          ? { tableId: context.tableId, rowId: context.rowId }
          : null;
        // T930: seed the form from the ACTIVE filters of the widget the button
        // belongs to, the same way the view's own "Create record" has done
        // since T863. An action button is the path people actually use, and it
        // was the one path with no filter seed at all -- a record created from
        // a filtered view came out not matching that filter.
        // The layers live INSIDE the view renderer (user + quick conditions are
        // built by useTableFilters within TableGrid) while this button sits in
        // the widget header ABOVE it, so the renderer publishes a resolver into
        // prefillRef and it gets called here. Passing a function rather than the
        // layer data keeps ONE definition of what an active filter is -- the
        // renderer's -- instead of a copy that drifts. Best-effort by design:
        // any failure opens the form unseeded rather than blocking the click.
        let initialValues = null;
        if (typeof prefillRef?.current === 'function') {
          try {
            const seed = await prefillRef.current();
            if (seed && Object.keys(seed).length) initialValues = seed;
          } catch { initialValues = null; }
        }
        window.dispatchEvent(new CustomEvent('edablo:open-record-form', { detail: {
          tableId: res.tableId, formId: res.formId || null, parentCtx, pageId, widgetId: writeWidgetId, recordTableId,   // T1639: widget context; T1958: record context
          button: res.byButton ? named : null,   // T2700
          ...(initialValues ? { initialValues } : {}) } }));
      } else if (res && res.kind === 'delete' && res.tableId && res.rowId) {
        // T775: the server only RESOLVED the target (role gate + tableId read
        // from the record layout, never from the client). The write itself runs
        // in RecordDeleteHost through the ordinary row-delete endpoint, so it
        // keeps that endpoint's permissions, audit entry and SSE fan-out and
        // lands on the session undo stack -- there is no second delete path.
        // T1269: carry the origin with the event. RecordDeleteHost performs the
        // write, but it is a global listener with no idea which widget asked --
        // so the identity has to travel WITH the request or the server's
        // per-widget delete gate has nothing to check and waves it through.
        window.dispatchEvent(new CustomEvent('edablo:delete-record', { detail: {
          tableId: res.tableId, rowId: res.rowId, pageId, widgetId: writeWidgetId, recordTableId,   // T1958
        } }));
      } else if (res && res.kind === 'setValues' && res.written) {
        // T2700: who may press may do all the button does, so the server did it.
        pressWritten(res, button.label || t('actions.defaultName'));
        if (res.failed) { showToast(t('actions.partly')); return res; }
        showToast(button.label ? t('actions.done', { name: button.label }) : t('actions.doneGeneric'), 'success');
      } else if (res && res.kind === 'setValues' && res.tableId && res.rowId && res.values) {
        // The old way: a designer trying a draft.
        // T1528: the server RESOLVED the target and the values (both read from
        // the record layout on disk, never from this client) and gated the role
        // on the button. The write itself runs here through patchBrRecord -- the
        // SAME per-row PATCH a cell edit uses -- so it keeps that endpoint's
        // field-level write gate, its audit diff and its SSE fan-out. One write
        // path, not two, exactly as kind='delete' keeps one delete path.
        //
        // pageId/widgetId ride along for the reason T1269 records: the per-widget
        // gate has nothing to judge when the request does not say which placement
        // it speaks for, and a write that cannot be judged used to be waved
        // through. On a record surface the ids come from the host page.
        //
        // A field the caller's role may not write is REFUSED by the server, all
        // or nothing -- measured 2026-09-11, see the router branch. So a partly
        // permitted set leaves the record untouched and the catch below turns the
        // 403 into the "not allowed" toast, rather than half-applying in silence.
        // T1958: on a record surface the ids name the record widget + host table.
        // recordTableId rides in the undo ctx too, because undo can run after the
        // card is closed and must present the same identity the write did.
        const ids = { pageId: pageId ?? null, widgetId: writeWidgetId ?? null, recordTableId };
        // Read the current values FIRST, so the step can be undone. Best-effort:
        // if the read fails the write still runs, because refusing a write the
        // user asked for on account of undo bookkeeping would be the wrong trade
        // -- but the step is then NOT recorded, and the message says so (undoGap).
        let before = null;
        // The read stays context-free on a record surface: the GET route resolves
        // only page widgets, and a record widget id there would refuse the read.
        try { before = await getBrRecord(res.tableId, res.rowId, recordTableId ? null : ids.pageId, recordTableId ? null : ids.widgetId, { silent: true }); }
        catch { before = null; }
        await patchBrRecord(res.tableId, res.rowId, res.values, ids.pageId, ids.widgetId, ids.recordTableId);
        const linked = await writeLinked(res.also);   // T2602: the linked records, checked by the server beforehand
        if (before) {
          const items = Object.keys(res.values).map((ft) => ({
            tableId: res.tableId, rowId: res.rowId, ft,
            oldVal: before[ft] ?? null, newVal: res.values[ft],
          })).concat(linked.items);
          if (items.length) undoStore.record(items, button.label || t('actions.defaultName'), { ctx: ids, op: 'cell' });
        }
        const gap = undoGap(t, before ? linked.noUndo : [...new Set([res.rowId, ...linked.items.map(i => i.rowId), ...linked.noUndo])]);
        if (!linked.ok || gap) { showToast([linked.ok ? '' : t('actions.linkedFailed'), gap].filter(Boolean).join(' ')); return res; }
        showToast(button.label ? t('actions.done', { name: button.label }) : t('actions.doneGeneric'), 'success');
      } else if (res && res.kind === 'n8n') {
        // Background webhook. queued = fire-and-forget; otherwise it awaited a result.
        // An awaited n8n action may answer {openUrl: 'https://...'} -- open it in a new
        // tab, the same way kind 'url' does (e.g. a one-time link minted server-side by
        // the workflow, so no secret ever reaches the browser or the button config).
        // https only; anything else is ignored and the button just reports success.
        const openUrl = (!res.queued && res.result && typeof res.result.openUrl === 'string')
          ? res.result.openUrl.trim() : '';
        const name = button.label || t('actions.defaultName');
        // T2328: a workflow that describes a result window (`result.dialog`) gets
        // it instead of the toast, and its file link becomes a button the user
        // clicks there. window.open here runs AFTER the await, when the click's
        // gesture has expired, so the popup blocker drops it (2026-12-09: the
        // download webhook never ran). Without `dialog` nothing changes.
        if (!res.queued && res.result && showActionResult(res.result.dialog, { fallbackTitle: name, fallbackUrl: openUrl })) {
          return res;
        }
        if (openUrl && /^https:\/\//i.test(openUrl)) {
          window.open(openUrl, '_blank', 'noopener,noreferrer');
        }
        showToast(res.queued ? t('actions.started', { name }) : t('actions.done', { name }), 'success');
      } else if (res && res.ok) {
        showToast(button.label ? t('actions.done', { name: button.label }) : t('actions.doneGeneric'), 'success');
      }
      return res;
    } catch (err) {
      const status = err?.status;
      let msg = err?.message || t('actions.failed');
      if (status === 403) msg = t('actions.forbidden');
      else if (status === 501) msg = t('actions.unavailable');
      else if (status === 404) msg = t('actions.notFound');
      showToast(msg);
    } finally {
      pendingRef.current = null;
      setPendingId(null);
    }
  }, [pageId, widgetId, recordLayout, recordTableId, writeWidgetId, prefillRef, t]);

  return { run, pendingId };
}
