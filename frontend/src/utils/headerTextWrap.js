// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/headerTextWrap.js — canvas-based text-wrap line counter for HeaderRow.
// Mirrors the header cell's real CSS (Tailwind `text-xs font-medium`, break-words)
// so the computed line count matches what the browser actually renders. Used to
// size the header row from ALL columns (not just the ones currently inside the
// horizontal-virtualization window) so the row height stays fixed across
// horizontal scroll instead of jumping between 2/3-line heights (T128).

let _ctx = null;
function getCtx() {
  if (!_ctx) _ctx = document.createElement('canvas').getContext('2d');
  return _ctx;
}

// Tailwind `text-xs font-medium` with the app's configured sans stack
// (tailwind.config.js theme.fontFamily.sans).
export const HEADER_FONT = "500 12px Inter, ui-sans-serif, system-ui, -apple-system, sans-serif";
export const HEADER_LINE_HEIGHT = 16; // Tailwind text-xs default line-height (1rem)

// Greedy word-wrap line count, mimicking CSS `overflow-wrap: break-word`:
// words wrap at spaces; a single word wider than maxWidth is hard-broken
// character by character (same fallback the browser uses for break-words).
export function countWrappedLines(text, maxWidth, font = HEADER_FONT) {
  if (!text) return 1;
  if (maxWidth <= 0) return 1;
  const ctx = getCtx();
  ctx.font = font;
  const words = String(text).split(/(\s+)/).filter(Boolean);
  let lines = 1;
  let lineWidth = 0;
  for (const word of words) {
    const w = ctx.measureText(word).width;
    if (w > maxWidth) {
      let chunk = '';
      for (const ch of word) {
        const next = chunk + ch;
        if (ctx.measureText(next).width > maxWidth && chunk !== '') {
          lines++;
          chunk = ch;
        } else {
          chunk = next;
        }
      }
      lineWidth = ctx.measureText(chunk).width;
      continue;
    }
    if (lineWidth + w > maxWidth) {
      lines++;
      lineWidth = w;
    } else {
      lineWidth += w;
    }
  }
  return lines;
}
