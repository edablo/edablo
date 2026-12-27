// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/copyUpload.js -- T2436 stage 3: open a copy here and send the plain .zip in parts.
// The private key stays in this browser; the copy is never in memory as a whole.
import { apiFetch, apiPost, resolveErrPayload } from '../api/client';
import { openCopy } from './copyKey';

const TRIES = 4;

async function sendPart(url, bytes) {
  for (let n = 1; ; n += 1) {
    let res = null;
    try {
      res = await apiFetch(url, { method: 'PUT', body: bytes, timeoutMs: 300000, noOfflineReport: true,
        headers: { 'Content-Type': 'application/octet-stream' } });
    } catch (e) { if (n === TRIES) throw e; }
    if (res?.ok) return;
    if (res && (res.status < 500 || n === TRIES)) {
      const body = await res.json().catch(() => ({}));
      throw new Error(resolveErrPayload(body?.detail) || `HTTP ${res.status}`);
    }
    await new Promise(r => setTimeout(r, 1000 * 2 ** n));      // the same part again, at the same place
  }
}

/** Send a stream in parts of `size` bytes. -> how many bytes it was. */
export async function sendStream(stream, size, send) {
  const reader = stream.getReader();
  let part = new Uint8Array(size), filled = 0, offset = 0;
  for (;;) {
    const { done, value } = await reader.read();
    for (let at = 0; value && at < value.length;) {
      const n = Math.min(size - filled, value.length - at);
      part.set(value.subarray(at, at + n), filled);
      filled += n; at += n;
      if (filled === size) { await send(offset, part); offset += size; filled = 0; part = new Uint8Array(size); }
    }
    if (done) break;
  }
  if (filled || !offset) { await send(offset, part.subarray(0, filled)); offset += filled; }
  return offset;
}

/** Open the copy, send it, ask the server to check it. Throws DecryptError for a wrong key. */
export async function uploadCopy(identity, file, onProgress) {
  let plain;
  try { plain = await openCopy(identity, file); }
  catch (e) { throw Object.assign(new Error('decrypt'), { name: 'DecryptError', cause: e }); }
  const { id, part } = await apiPost('/api/copy-uploads', { size: file.size });
  const size = await sendStream(plain, part, async (offset, bytes) => {
    await sendPart(`/api/copy-uploads/${id}/part?offset=${offset}`, bytes);
    onProgress(Math.min(1, (offset + bytes.length) / file.size));
  });
  await apiPost(`/api/copy-uploads/${id}/check`, { size });
}

/** Attachments of a daily copy: one encrypted file each. -> how many were sent. */
export async function uploadAttachments(identity, id, part, wanted, files, onProgress) {
  const need = new Set(wanted);
  const found = files.filter(f => need.delete(f.name.replace(/\.age$/i, '')));
  for (let i = 0; i < found.length; i += 1) {
    const f = found[i], name = f.name.replace(/\.age$/i, '');
    const plain = f.name === name ? f.stream() : await openCopy(identity, f);
    await sendStream(plain, part, (offset, bytes) => sendPart(`/api/copy-uploads/${id}/part?offset=${offset}&name=${encodeURIComponent(name)}`, bytes));
    onProgress((i + 1) / found.length);
  }
  return found.length;
}
