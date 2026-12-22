// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/clipboardFiles.js
// Extract files from a clipboard paste event and rename each to a timestamp.
// Pasted screenshots arrive as a generic "image.png"; renaming to a sortable
// timestamp gives every pasted attachment a stable, meaningful name.
// Used by attachment fields (inline editor + expanded modal) for Ctrl+V upload.

const MIME_EXT = {
  'image/png': 'png',
  'image/jpeg': 'jpg',
  'image/jpg': 'jpg',
  'image/gif': 'gif',
  'image/webp': 'webp',
  'image/bmp': 'bmp',
  'image/svg+xml': 'svg',
  'image/tiff': 'tiff',
  'image/heic': 'heic',
  'application/pdf': 'pdf',
};

function extForMime(mime) {
  if (!mime) return 'bin';
  if (MIME_EXT[mime]) return MIME_EXT[mime];
  const sub = mime.split('/')[1] || 'bin';
  return sub.replace(/^x-/, '').replace(/\+.*$/, '').split(';')[0] || 'bin';
}

function timestampName(date) {
  const p = (n) => String(n).padStart(2, '0');
  return date.getFullYear()
    + '-' + p(date.getMonth() + 1)
    + '-' + p(date.getDate())
    + '_' + p(date.getHours())
    + '-' + p(date.getMinutes())
    + '-' + p(date.getSeconds());
}

// Returns File[] extracted from a clipboard paste, each renamed to a timestamp.
// Empty array when the clipboard holds no files (e.g. a plain-text paste).
export function clipboardFilesWithTimestamp(clipboardData) {
  if (!clipboardData) return [];

  const raw = [];
  // Prefer items: screenshots surface here even when .files stays empty.
  if (clipboardData.items && clipboardData.items.length) {
    for (const item of clipboardData.items) {
      if (item.kind === 'file') {
        const f = item.getAsFile();
        if (f) raw.push(f);
      }
    }
  }
  // Fallback only when items yielded nothing, to avoid double-counting.
  if (!raw.length && clipboardData.files && clipboardData.files.length) {
    for (const f of clipboardData.files) raw.push(f);
  }
  if (!raw.length) return [];

  const base = timestampName(new Date());
  return raw.map((f, i) => {
    const ext = extForMime(f.type);
    const name = raw.length > 1 ? base + '-' + (i + 1) + '.' + ext : base + '.' + ext;
    try {
      return new File([f], name, { type: f.type || 'application/octet-stream' });
    } catch {
      return f; // Ancient browsers without the File constructor: keep original.
    }
  });
}
