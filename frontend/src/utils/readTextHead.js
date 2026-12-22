// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/readTextHead.js -- T2514 (R3-13-02)
// The first part of a text file, for a preview. An attachment may have hundreds of MB:
// read as a whole it froze the tab. The rest is not downloaded (the reader is cancelled).
export const TEXT_HEAD_BYTES = 2 * 1024 * 1024;

/** -> { text, cut }: `cut` says that the file is longer than what is shown. */
export async function readTextHead(url, { signal, limit = TEXT_HEAD_BYTES } = {}) {
  const res = await fetch(url, { signal });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  if (!res.body) return { text: '', cut: false };
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let text = '';
  let left = limit;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) return { text: text + decoder.decode(), cut: false };
    if (value.length > left) {
      // stream:true holds back a character cut in half, instead of showing a broken one
      text += decoder.decode(value.subarray(0, left), { stream: true });
      reader.cancel().catch(() => {});
      return { text, cut: true };
    }
    text += decoder.decode(value, { stream: true });
    left -= value.length;
  }
}
