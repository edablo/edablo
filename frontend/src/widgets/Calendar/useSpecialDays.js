// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Calendar/useSpecialDays.js
// T2050: the read side of special days (rules and the why in specialDays.js).
//
// Fetched through the SAME guarded row endpoint as the events, with this
// calendar's pageId + widgetId: the widget's role gate applies, and the server's
// reachable-table set already counts `specialDays.tableId` because table_reach
// collects every nested `tableId` a widget config names. A role that may not
// read the holiday table gets a refusal here, never a back door.
//
// Window = the grid the user is looking at (the caller passes the first and the
// last visible day). A holiday table is a few rows a year, so re-asking per page
// step costs nothing worth a cache; the previous marks stay painted until the
// answer lands, so stepping a month does not flash.
//
// Its own SSE subscription: a holiday added in its table shows up here without a
// reload. The guard on the table id is not decoration -- subscribing to nothing
// (no special days configured) means "every event" in usePageSSE.
import { useCallback, useEffect, useMemo, useState } from 'react';
import { getBrFields, getBrTableData } from '../../api/baserow';
import { usePageSSE } from '../../hooks/usePageSSE';
import { EMPTY_OBJECT } from '../../utils/stableEmpty';
import { SERIES_COLORS, categoricalTone } from '../../utils/categoricalColors';
import { fieldByAnyId, overlapWhere } from './constants';
import { normSpecialDays, specialDayFields, buildSpecialDayMap } from './specialDays';

// Default marker colour = the series palette's red (same list the
// colour swatches in the config offer), so an unset colour still reads "day off".
const DEFAULT_COLOR = SERIES_COLORS[4];

export default function useSpecialDays({ specialDays, from, to, pageId, widgetId, t }) {
  const sdKey = JSON.stringify(specialDays ?? null);
  // eslint-disable-next-line react-hooks/exhaustive-deps -- keyed on the serialised config, not its identity
  const sd = useMemo(() => normSpecialDays(specialDays), [sdKey]);
  const sdTable = sd?.tableId ?? null;
  const { lastEvent } = usePageSSE(pageId, sdTable != null ? [sdTable] : []);
  const [tick, setTick] = useState(0);
  useEffect(() => {
    if (sdTable != null && lastEvent && Number(lastEvent.table) === Number(sdTable)) setTick((n) => n + 1);
  }, [lastEvent, sdTable]);

  const [marks, setMarks] = useState(EMPTY_OBJECT);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    if (!sd || !from || !to) { setMarks(EMPTY_OBJECT); setFailed(false); return undefined; }
    let alive = true;
    getBrFields(sd.tableId, pageId, widgetId).then((res) => {
      if (!alive) return null;
      const sm = {};
      (res?.fields ?? []).forEach((f) => { sm[f.id] = f; });
      const dateF = fieldByAnyId(sm, sd.dateFieldId);
      const endF = sd.endFieldId != null ? fieldByAnyId(sm, sd.endFieldId) : null;
      const labelF = sd.labelFieldId != null ? fieldByAnyId(sm, sd.labelFieldId) : null;
      if (!dateF) throw new Error('special-days date field not found');
      const win = overlapWhere(sd.dateFieldId, dateF.uidt, endF ? sd.endFieldId : null, endF?.uidt, from, to);
      return getBrTableData(sd.tableId, 0, specialDayFields(sd), win, pageId, widgetId).then((data) => {
        if (!alive) return;
        setMarks(buildSpecialDayMap(data?.list ?? [],
          { dateTitle: dateF.title, endTitle: endF?.title ?? null, labelTitle: labelF?.title ?? null }, from, to));
        setFailed(false);
      });
    }).catch(() => {
      if (!alive) return;
      // Fail LOUD, not empty: in 'block' mode an empty map would quietly allow
      // the very drop the designer asked to refuse. The widget shows the message.
      setMarks(EMPTY_OBJECT);
      setFailed(true);
    });
    return () => { alive = false; };
  }, [sd, from, to, pageId, widgetId, tick]);

  const blocks = sd?.mode === 'block';
  const isBlockedDay = useCallback((key) => blocks && !!key && !!marks[key], [blocks, marks]);
  return {
    dayMarks: marks,
    markColor: sd ? categoricalTone(sd.color || DEFAULT_COLOR) : null,
    isBlockedDay,
    sdErr: failed ? t('calendar.specialDays.loadFailed') : null,
  };
}
