// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Calendar/fetchFields.js
// T1804 S1: which COLUMNS the calendar's windowed fetch asks for.
//
// Lifted out of index.jsx CHARACTER FOR CHARACTER -- the comment below is T794's
// and is the whole reason this list exists. The move was forced by
// check_file_size and is a real seam rather than lines pushed next door: nothing
// in the widget reads how the list is BUILT, only what it is, and the question
// ("which columns does a calendar actually need?") is answerable on its own --
// which is what test_calendar_window asserts.
import { _normRules, ruleConditionFieldIds } from '../../components/table/tableHelpers';
import { asFieldId } from './constants';

// T794: the ride-along list, assembled from every consumer that reads a row
// VALUE -- date anchor, label, legacy select colour, both colour-rule channel
// fields, label image, per-day sort, and the fields named inside colour-rule
// CONDITIONS. Before this the fetch asked for '' = every column: on the maintainer's
// calendar that is 110 fields per row (43 formulas, 20 lookups that are JSONB
// arrays, 8 links), which measured 1.11 MB for a one-month window against
// 0.05 MB for the fields below. The database was never the problem -- 126 ms
// for that window -- the payload and the client-side parse were.
// Empty list -> '' -> the pre-T794 "every column" fetch: a config we cannot
// read degrades to slow, never to a calendar quietly missing its colours.
export default function calendarFetchFields({ dateFieldId, endFieldId, titleFieldId,
                                              colorByFieldId, labelImageFieldId,
                                              colorRules, setupSort, lengthFieldId = null }) {

    const ids = [dateFieldId, endFieldId, titleFieldId, colorByFieldId,
                 colorRules?.backgroundField, colorRules?.leftBorderField, labelImageFieldId, lengthFieldId];   // T2608: the hour grid reads a length
    (Array.isArray(setupSort) ? setupSort : [])
      .forEach((s) => ids.push(asFieldId(typeof s === 'string' ? s : s?.id)));
    ['background', 'leftBorder'].forEach((ch) =>
      _normRules(colorRules?.[ch]).forEach((r) => ruleConditionFieldIds(r?.conditions, ids)));
    const uniq = [...new Set(ids.map(asFieldId).filter((v) => v != null))];
    return uniq.length ? uniq.map((id) => `field_${id}`).join(',') : '';
}
