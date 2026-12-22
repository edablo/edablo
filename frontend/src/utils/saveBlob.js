// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/saveBlob.js -- hand a Blob to the browser as a download (T2436).
export function saveBlob(blob, filename) {
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 60_000);
}
