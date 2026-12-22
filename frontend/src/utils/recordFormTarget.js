// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/recordFormTarget.js
// T1639: where a record-form submit is going, as query parameters.
//
// `POST /api/record-forms/{id}/submit` used to ask only "are you logged in",
// while creating the same row through a widget has asked "may your role add
// here" since T1269. Measured on the running build: one role1 account, one
// table, 403 on the widget path and 200 here -- and 200 even on a table with no
// page, no widget and no form at all, where no configuration grants that
// account anything. The maintainer's decision 2026-09-12: parity, covering the wizard
// and linked forms too; the PUBLIC form stays out (an anonymous surface has no
// role to check).
//
// ⚠ The path is concatenated in the SAME shape the call site used before
// ('/api/record-forms/' + id + '/submit'), and deliberately not hoisted into a
// constant: check_route_parity reads the literal, and a constant ending
// mid-path leaves it looking at "/api/record-forms", which matches no route.
// Measured -- the first version of this file failed the gate exactly there.
import { recordOpCtxOf } from '../state/recordOpCtx';   // T1846

export function recordFormSubmitUrl(tableId, ctx) {
  const p = new URLSearchParams();
  if (ctx?.pageId) p.set('pageId', String(ctx.pageId));
  if (ctx?.widgetId) p.set('widgetId', String(ctx.widgetId));
  // T1846: a widget inside a RECORD layout (a calendar in the employee panel)
  // is found by the server only with the host table -- the same hint every
  // other write sends through api/baserow.js _ctxQS (T1243). Without it the
  // gate resolved nothing and refused: "does not say which widget".
  // T1958: an explicit host table (a record-card action button) wins over the
  // registry, which only knows widgets that publish themselves while mounted.
  const rec = ctx?.recordTableId ?? (ctx?.widgetId ? recordOpCtxOf(ctx.widgetId) : null);
  if (rec) p.set('recordTableId', String(rec));
  const q = p.toString();
  return '/api/record-forms/' + tableId + '/submit' + (q ? '?' + q : '');
}
