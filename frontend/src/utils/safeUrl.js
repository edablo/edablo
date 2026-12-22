// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/safeUrl.js -- T2413
// ONE protocol check for every address that reaches an <a href>, window.open or
// location.assign from CONFIG or DATA (button urls, image links, action results).
// A `javascript:` / `data:` / `vbscript:` value there is script in the panel's
// origin; the server-side validators are a second line, this is the first one a
// future caller cannot forget (they import it instead of writing a regex).
//   safeHttpUrl(u)  -> the trimmed address when it is http(s), else ''
//   safeHref(u)     -> same, and ALSO a site-relative path ('/x', never '//x')
export function safeHttpUrl(u) {
  const v = typeof u === 'string' ? u.trim() : '';
  return /^https?:\/\/\S/i.test(v) ? v : '';
}

// T2448: what people TYPE is not always an http(s) address. mailto: and tel:
// stay clickable, and an address typed without a scheme (www.firma.pl,
// firma.pl/x) opens as https://. Everything else with a scheme stays refused
// (javascript:, data:, vbscript:, file: ...), also when the scheme is split by
// spaces/tabs/newlines/control characters, written in capitals or spelled with
// entities. A refused value is plain text: callers render no <a> for ''.
const ENT = { colon: ':', tab: '\t', newline: '\n', lpar: '(', rpar: ')', sol: '/', amp: '&' };
// T2514: fromCodePoint throws outside Unicode, and a throw here is a view that does not render.
const codePoint = (n) => (n > 0 && n <= 0x10ffff ? String.fromCodePoint(n) : '\ufffd');
function decodeEntities(v) {
  return v.replace(/&(?:#x([0-9a-f]+)|#(\d+)|([a-z]+));?/gi, (m, hx, dec, nm) => {
    if (hx) return codePoint(parseInt(hx, 16));
    if (dec) return codePoint(parseInt(dec, 10));
    const r = ENT[String(nm).toLowerCase()];
    return r === undefined ? m : r;
  });
}

function hrefOf(v) {
  if (!v) return '';
  if (/^\/(?![/\\])/.test(v)) return v;
  // T2448: an anchor or a relative reference inside the panel stays as typed (#section, ?tab=2, ./x, ../x).
  if (/^(?:#|\?|\.{1,2}\/)[^\s\u0000-\u001f]*$/.test(v) && !/[:\\]/.test(v.split(/[?#]/)[0])) return v;
  if (/^[/\\]{2}/.test(v) || /^\\/.test(v)) return '';
  // Browsers drop control characters and spaces inside the scheme, so judge a compacted copy.
  const compact = v.replace(/[\u0000-\u0020\u007f-\u009f\u200b-\u200d\u2028\u2029\ufeff]/g, '');
  const m = /^([a-z][a-z0-9+.\-]*):/i.exec(compact);
  if (m) {
    const scheme = m[1].toLowerCase();
    const rest = compact.slice(m[0].length);
    if (/^\d{1,5}(?:[/?#]|$)/.test(rest) && scheme.includes('.')) {
      /* host:port typed without a scheme -> handled below */
    } else if (scheme === 'mailto' || scheme === 'tel') {
      return /^(?:mailto|tel):/i.test(v) && rest ? v : '';
    } else if (scheme === 'http' || scheme === 'https') {
      return /^https?:\/\/\S/i.test(v) ? v : '';
    } else {
      return '';
    }
  }
  if (/\s/.test(v)) return '';
  if (/^(?:[\p{L}\p{N}-]+\.)+[\p{L}\p{N}-]{2,}(?::\d{1,5})?(?:[/?#]\S*)?$/u.test(v)) return 'https://' + v;
  return '';
}

export function safeHref(u) {
  const v = typeof u === 'string' ? u.trim() : '';
  const d = decodeEntities(v);
  if (d !== v) {
    // an entity-spelled value is judged decoded, and must pass in both spellings
    const a = hrefOf(d.trim());
    return a && hrefOf(v) ? a : '';
  }
  return hrefOf(v);
}

// T2448: the designer is told WHY an address is not used, in one sentence, next to the field.
export const HREF_REFUSED_HINT = 'This link is not used. Start it with https://, http://, mailto:, tel:, / (a page of this panel) or # (an anchor on this page). www.firma.pl alone is opened as https://www.firma.pl.';
export function hrefRefusal(u) {
  const v = typeof u === 'string' ? u.trim() : '';
  return v && !safeHref(v) ? HREF_REFUSED_HINT : '';
}

// T2491: what the PDF viewer may put in an iframe, a download anchor or a new tab:
// a blob: of THIS origin or our own /api/ address. Anything else -> ''.
export function safePdfSrc(u, origin = window.location.origin) {
  const v = typeof u === 'string' ? u.trim() : '';
  if (!v) return '';
  try {
    const p = new URL(v, origin);
    if (p.origin !== origin) return '';            // a blob: address carries its creator's origin
    return p.protocol === 'blob:' || /^\/api\//.test(p.pathname) ? v : '';
  } catch { return ''; }
}
