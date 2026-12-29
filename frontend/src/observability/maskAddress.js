// SPDX-License-Identifier: AGPL-3.0-or-later
// T2719: page addresses in error reports are written like the server's access log writes
// them (backend/access_log.py). Pure, so frontend/scripts/test_mask_address.cjs can run it.
const AFTER = /(\/(?:public-form|f|invite|webhooks?|webhook-test|mcp|newsletter\/(?:confirm|unsubscribe))\/)(?!\[hidden\])[^/?#]+/gi;

export function maskAddress(address) {
  if (typeof address !== "string") return address;
  return address.replace(AFTER, "$1[hidden]");
}

export function maskBreadcrumb(crumb) {
  const data = crumb?.data;
  if (data) for (const key of ["url", "from", "to"]) if (data[key]) data[key] = maskAddress(data[key]);
  return crumb;
}

export function maskEvent(event) {
  const req = event?.request;
  if (req?.url) req.url = maskAddress(req.url);
  if (req?.headers?.Referer) req.headers.Referer = maskAddress(req.headers.Referer);
  for (const crumb of event?.breadcrumbs || []) maskBreadcrumb(crumb);
  return event;
}
