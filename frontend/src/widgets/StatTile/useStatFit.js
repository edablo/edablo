// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/StatTile/useStatFit.js -- T2614: a cut number reads as a different number, so in a tile
// that is too small for everything the number is the last thing to give way.
//
// ONE search over a few layouts of the same DOM; the first one that shows the number in full wins:
//   place   none    the ordinary tile, centred, nothing reserved
//           beside  the number keeps out of the icons' columns
//           below   everything starts under the icons
//   caption 0 as configured, 1 one line each, 2 no description (a chapter tile: see trimChapters)
//   tight   icons in the corner, thinner padding -- only when the number would come out unreadably
//           small otherwise. The 40 px tap area (T1457) is then allowed to reach over the number,
//           which is not clickable; the drawn icon never is.
// What is left after that is FitText's: the number's box shrinks and the number is scaled into it.
//
// The layout is written straight to the DOM (two data attributes, two lengths) because every try has
// to be measured before the paint; React never sets these, so a re-render leaves them alone. An
// ordinary tile passes the first try and is left untouched. Runs on SIZE changes and on `deps`,
// not on every render (T2292).
import { useLayoutEffect } from 'react';
import { fitScale } from '../../utils/fitScale';

const READABLE_PX = 16;   // under this the tight layout is tried too
const BETTER = 1.1;       // a later layout has to be clearly better than an earlier one

const over = (a, b, gap = 0) => a.left < b.right + gap && a.right > b.left - gap && a.top < b.bottom + gap && a.bottom > b.top - gap;

// A tile with a goal, a sparkline or a comparison runs from the top down and its end gives way
// (T1527: number, chapter, caption last). What gives way is a whole line, never half of one: first the
// caption gets shorter, then every line that still crosses the edge is left out. `visibility`, so
// nothing else moves and the line can be measured again when there is more room. Returns what is left out.
function trimChapters(root, head, setCaption) {
  const end = root.getBoundingClientRect().bottom - root.clientTop + 0.5;
  const out = (e) => e.getBoundingClientRect().bottom > end;
  for (const caption of head ? [0, 1, 2] : []) { setCaption(caption); if (!out(head)) break; }
  const lines = [...root.querySelectorAll('[data-stat-goal] > *, [data-stat-compare], [data-stat-head]')];
  lines.forEach((e) => { e.style.visibility = out(e) ? 'hidden' : ''; });
  return lines.filter(out).map((e) => (e === head ? [...e.querySelectorAll('.stat-title, .stat-desc')].map((p) => p.textContent).join('\n') : e.textContent));
}

function paintedNumber(box, line, scale, align, k) {
  const b = box.getBoundingClientRect();
  const w = line.scrollWidth * scale * k, h = line.offsetHeight * scale * k;
  const left = align === 'left' ? b.left : align === 'right' ? b.right - w : (b.left + b.right - w) / 2;
  const top = (b.top + b.bottom - h) / 2;
  return { left, right: left + w, top, bottom: top + h };
}

export function fitStatTile(root, align, chapters) {
  const box = root.querySelector('[data-fit-box]'), line = box?.firstElementChild;
  const head = root.querySelector('[data-stat-head]');
  const icons = [...root.querySelectorAll('[data-stat-icons] button')];
  const k = root.getBoundingClientRect().width / root.offsetWidth || 1;   // a zoomed canvas

  const setCaption = (n) => { if (n) root.dataset.caption = n; else delete root.dataset.caption; };
  const apply = ({ tight, caption, place }) => {
    root.toggleAttribute('data-tight', tight);
    setCaption(caption);
    root.style.removeProperty('--stat-top');
    root.style.removeProperty('--stat-side');
    if (place === 'none') return;
    const r = root.getBoundingClientRect();
    const marks = icons.map((b) => (tight ? b.firstElementChild : b).getBoundingClientRect());
    if (place === 'below') root.style.setProperty('--stat-top', `${(Math.max(...marks.map((m) => m.bottom)) - r.top) / k + 3}px`);
    else root.style.setProperty('--stat-side', `${(r.right - Math.min(...marks.map((m) => m.left))) / k + 4 - parseFloat(getComputedStyle(root).paddingRight)}px`);
  };

  const rate = (tight) => {
    const scale = fitScale(box, line);
    const n = paintedNumber(box, line, scale, align, k);
    const drawn = icons.map((b) => b.firstElementChild.getBoundingClientRect());
    const end = root.getBoundingClientRect().bottom;
    const clear = n.bottom <= end && !(tight ? drawn : icons.map((b) => b.getBoundingClientRect())).some((m) => over(n, m, 1))
      && !(head && drawn.some((m) => over(head.getBoundingClientRect(), m)));
    // The goal bar, the line or the change was asked for: a layout that pushes it out of the tile
    // is worth less than one with a smaller number.
    const lost = [...root.querySelectorAll('[data-stat-goal], [data-stat-spark], [data-stat-compare]')]
      .some((c) => (c.firstElementChild ?? c).getBoundingClientRect().bottom > end);
    return (clear ? scale : scale / 100) * (lost ? 0.3 : 1);
  };

  if (box && line) {
    const px = parseFloat(getComputedStyle(line).fontSize);
    let best = null;
    search: for (const tight of [false, true]) {
      if (tight && best.score * px >= READABLE_PX) break;
      for (const place of icons.length ? ['none', 'beside', 'below'] : ['none']) {
        let layout;
        for (const caption of chapters || !head ? [0] : [0, 1, 2]) {
          layout = { tight, place, caption };
          apply(layout);
          if (box.clientHeight >= line.offsetHeight) break;   // the caption gave way enough
        }
        const score = rate(tight);
        if (!best || score > best.score * BETTER) best = { score, layout };
        if (score === 1) break search;
      }
    }
    apply(best.layout);
  } else apply({ tight: false, caption: 0, place: 'none' });
  const leftOut = chapters ? trimChapters(root, head, setCaption) : [];

  // A shortened or left-out line is readable in full on hover.
  const [title, desc] = ['title', 'desc'].map((n) => root.querySelector(`.stat-${n}`));
  const cut = (e) => e && [e, ...e.children].some((c) => c.scrollHeight > c.clientHeight + 1 || c.scrollWidth > c.clientWidth + 1);
  const gone = desc && !desc.offsetHeight;
  const tip = (e, text) => { if (e) { if (text) e.title = text; else e.removeAttribute('title'); } };
  tip(root, leftOut.join('\n'));
  tip(title, cut(title) || gone ? [title.textContent, gone ? desc.textContent : ''].filter(Boolean).join('\n') : '');
  tip(desc, !gone && cut(desc) ? desc.textContent : '');
}

export default function useStatFit(rootRef, { align, chapters, deps }) {
  useLayoutEffect(() => {
    const root = rootRef.current;
    if (!root || typeof ResizeObserver === 'undefined') return;
    const ro = new ResizeObserver(() => fitStatTile(root, align, chapters));
    // observe() reports once at the start: that is the first measurement, before the paint.
    [root, root.querySelector('[data-fit-box]')?.firstElementChild, root.querySelector('[data-stat-icons]'), root.querySelector('[data-stat-head]')]
      .forEach((e) => e && ro.observe(e));
    return () => ro.disconnect();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- `deps` = what adds, removes or rewrites a part of the tile
  }, [align, chapters, ...deps]);
}
