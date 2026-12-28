// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/apiPath.js -- T2693: a request goes to the route its caller wrote. Ids
// that come from stored settings are put into paths, so the path part may hold
// only what the browser sends unchanged: no "." or ".." segment (encoded or
// not), no backslash, no "#", no tab or line break.
const ALTERED = /[\\#\t\r\n]|(^|\/)(\.|%2e){1,2}(\/|$)/i;

export function assertApiPath(path) {
  if (ALTERED.test(String(path).split('?')[0])) {
    const e = new Error('Invalid request path');
    e.status = 400;
    throw e;
  }
  return path;
}
