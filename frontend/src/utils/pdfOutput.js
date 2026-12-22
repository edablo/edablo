// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/pdfOutput.js -- the Print and Download buttons of the PDF viewer. `src` has
// been through safePdfSrc (T2491), so '' = an address we do not open.
export function printPdf(src) {
  if (!src) return;
  const ifr = document.createElement('iframe');
  ifr.style.cssText = 'position:fixed;right:0;bottom:0;width:0;height:0;border:0;';
  ifr.src = src;
  ifr.onload = () => { try { ifr.contentWindow.focus(); ifr.contentWindow.print(); } catch { window.open(src, '_blank', 'noopener,noreferrer'); } };
  document.body.appendChild(ifr);
  setTimeout(() => ifr.remove(), 60000);
}

export function downloadPdf(src, fileName) {
  if (!src) return;
  const a = document.createElement('a');
  a.href = src; a.download = fileName;
  document.body.appendChild(a); a.click(); a.remove();
}
