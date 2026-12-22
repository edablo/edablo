// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * useFieldLanes.js (T1572)
 *
 * The distinct values of ONE field, as scheduler lanes -- deliberately fetched
 * apart from the rows the board draws.
 *
 * WHY THIS EXISTS AT ALL, since the widget already has rows. Until T1572 the
 * Scheduler derived its fallback lanes from the rows it had fetched, and that
 * was correct precisely because those rows were the WHOLE table. Narrowing the
 * fetch to the visible time window (which is what T1572 does) quietly breaks
 * that: lanes would then be "resources with something booked in the window",
 * so scrolling the timeline would make rows appear and disappear and the blocks
 * left on screen would seem to MOVE rather than to be hidden. T1404 chose the
 * opposite on purpose -- "lanes are the board's frame; filtering them too" is
 * the comment this hook exists to keep true.
 *
 * So: two requests, which is what the maintainer chose knowing the cost (2026-09-08,
 * "zrobic porzadnie od razu"). One asks which rows to DRAW, narrowed by the
 * window. This one asks what the board's FRAME is, and never carries the
 * window.
 *
 * It DOES carry the widget's own filter (`where`): a resource excluded by the
 * board's configuration is not part of the frame either. The window is the only
 * thing held back, because the window is the thing the user scrolls.
 *
 * T1378: only the resource field is read, so only it is requested. On a table
 * of any size this is one narrow column, not a second full fetch.
 *
 * `live` guards the unmount and the generation guard the race: the widget
 * re-runs this on every config edit, and a slow answer for a previous field
 * would otherwise paint a frame belonging to a column nobody selected.
 *
 * Returns `null` while unknown -- never `[]`, which the caller would read as
 * "this field has no values" and render an empty board.
 */
import { useState, useEffect, useRef } from 'react';

import { getBrFields, getBrTableData } from '../api/baserow';

export default function useFieldLanes(tableId, fieldId, where = '', enabled = true) {
  const [values, setValues] = useState(null);
  const gen = useRef(0);
  useEffect(() => {
    if (!enabled || !tableId || fieldId == null) { setValues(null); return undefined; }
    let live = true;
    const g = ++gen.current;
    getBrFields(tableId).then(fr => {
      if (!live || g !== gen.current) return null;
      const f = (fr?.fields ?? []).find(x => String(x.id) === String(fieldId));
      if (!f) return null;
      // `fields` takes ids; asking for one column is the whole point of this hook.
      return getBrTableData(tableId, 0, String(f.id), where, null, null)
        .then(dr => ({ f, dr }));
    }).then(res => {
      if (!live || g !== gen.current) return;
      if (!res) { setValues([]); return; }
      const { f, dr } = res;
      setValues((dr?.list ?? []).map(r => r[f.title]));
    }).catch(() => { if (live && g === gen.current) setValues([]); });
    return () => { live = false; };
  }, [tableId, fieldId, where, enabled]);
  return values;
}
