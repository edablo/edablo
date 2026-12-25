# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/pdf_record_synth.py -- T1440: the record path's SYNTHESIZED linked-view
# state, lifted out of pdf_record.py.
#
# WHY IT MOVED. pdf_record.py sat at 896 lines against a 900 cap and is not in the
# size baseline, so the next change there hits a wall. check_file_size says the
# right thing about that: a cap stops regrowth, it cannot tell a real seam from
# one that merely moves lines -- so this block was MEASURED before it was moved.
# It reads exactly one name from the module it left (_SYNTH_COL_LIMIT, which came
# with it) and NOTHING defined below it; every other name it needs comes from
# pdf_common, pdf_views and router_export, which it now imports directly. No new
# import cycle: pdf_views does not import pdf_record.
#
# WHAT DID NOT MOVE, and why that is the interesting half: the section-condition
# family (_stat_section_condition / _eval_stat_rule / _section_condition) is just
# as self-contained by the same measurement -- and moving it would have been a
# trap. pdf_conditions reaches _stat_section_condition through a DEFERRED import
# from pdf_record, and test_pdf_page_condition.py patches it AS pdf_record.
# _stat_section_condition; re-exported from another module, that patch would bind
# a name nobody reads, the deferred import would fetch the original, and the test
# would pass while testing nothing. A clean seam by dependencies is not
# automatically a clean seam by how the rest of the tree REACHES the name.
#
# The T1415 precedent (pdf_widget out of pdf_render) is the shape to repeat when
# this file fills again: take the next coherent piece out, never raise the cap.
import json

from .pdf_common import _backend_filter, widget_config, widget_id_of
from .pdf_limits import doc_note
from .pdf_views import _CARD_CFG_PX
from .router_export import _fid_int, _field_map

_SYNTH_COL_LIMIT = 40


def _synth_linked_state(w, ctx):
    """T306: print-state for a linked view SYNTHESIZED from the widget's own
    envelope, used when the client snapshot has no entry (collapsed section,
    never-mounted view, or a print without a browser at all). The envelope is
    the SAME definition the on-screen LinkedViewWidget renders from, so the
    printout matches the designer's view; what the config cannot know -- the
    user's live filters / search / calendar cursor -- simply takes defaults
    (cursor -> current month). Scope comes from the HOST record's link cell
    (already role-stripped in ctx.record), so the trust model is unchanged.

    Known limits, deliberate for v1: condition-based colour rules are not
    re-serialized here (the client sends them print-ready; server-side they
    would need a second conditions serializer) -- fromField colour channels and
    the link scope carry the visual identity. Kanban needs the client-resolved
    column list and stays snapshot-only. The widget's developerFilter/userFilter
    ARE honoured (T308): they define which rows the widget is about, not merely
    how it looks."""
    cfg = widget_config(w)
    env = cfg.get('envelope') or {}
    shared = env.get('shared') or {}
    tid = shared.get('tableId')
    views = [v for v in (env.get('views') or []) if isinstance(v, dict)]
    if tid is None or not views:
        return None
    want = cfg.get('defaultViewType')
    view = next((v for v in views if want and v.get('type') == want), views[0])
    vt = str(view.get('type') or 'table').lower()
    tc = view.get('typeConfig') or {}

    # Host record's linked row ids -> the widget's scope. Empty links print the
    # honest 'No records', exactly like the mounted widget with no rows.
    scope = []
    fid = _fid_int(str(cfg.get('fieldId') or ''))
    if fid is not None and fid in ctx.fmap:
        val = (ctx.record or {}).get(ctx.fmap[fid][0])
        for e in (val if isinstance(val, list) else []):
            if isinstance(e, dict) and e.get('id') is not None:
                scope.append(e['id'])
            elif isinstance(e, (int, str)) and str(e).isdigit():
                scope.append(int(e))

    fmap = _field_map(int(tid))
    ok = lambda f: _fid_int(str(f)) in fmap
    sort = [{'fieldId': s.get('id'), 'desc': bool(s.get('desc'))}
            for s in (view.get('sort') or []) if isinstance(s, dict) and ok(s.get('id'))]

    # T308: the widget's OWN filters define WHICH rows it is about -- three sections
    # of layout 859 share one link field (field_8628 -> table 868) and differ ONLY by
    # shared.developerFilter (daily entries / monthly summaries / leave requests).
    # Dropping them (T306 called this a v1 limit) made every section print the SAME
    # full set, which reads as the content repeating.
    dev = _backend_filter(shared.get('developerFilter'), fmap)
    usr = _backend_filter(view.get('userFilter'), fmap)
    if dev is False or usr is False:
        return None                      # untranslatable -> honest placeholder, never wrong rows
    if dev and usr:
        flt = {'filter_type': 'AND',
               'filters': [{**dev, 'type': 'group', 'conditions': dev['filters']},
                           {**usr, 'type': 'group', 'conditions': usr['filters']}]}
    else:
        flt = dev or usr

    base = {'kind': 'view', 'viewType': vt, 'tableId': tid,
            'filters': json.dumps(flt, ensure_ascii=False) if flt else '',
            'scopeRowIds': scope, 'sort': sort, 'search': '',
            'actionWidgetId': widget_id_of(w) or None}

    cr = tc.get('colorRules') or {}
    channels = [cr.get('backgroundField'), cr.get('leftBorderField')]

    if vt == 'calendar':
        if not tc.get('dateFieldId'):
            return None
        base['fieldIds'] = [f for f in [tc.get('dateFieldId'), tc.get('endFieldId'), tc.get('titleFieldId'),
                                        tc.get('colorByFieldId'), tc.get('labelImageFieldId'),
                                        *channels] if f and ok(f)]
        base['calendar'] = {
            'dateFieldId': tc.get('dateFieldId'), 'endFieldId': tc.get('endFieldId') or None,   # T2151: this path still printed a run as its first day
            'specialDays': tc.get('specialDays') or None,   # T2151: the same marks as the mounted calendar
            'titleFieldId': tc.get('titleFieldId'),
            'colorByFieldId': tc.get('colorByFieldId'),
            'labelImageFieldId': tc.get('labelImageFieldId') or None,
            'labelImageSide': 'right' if tc.get('labelImageSide') == 'right' else 'left',
            'colorRules': {'backgroundField': cr.get('backgroundField') or None,
                           'leftBorderField': cr.get('leftBorderField') or None},
            'cursor': None, 'scale': 'month', 'days': None,
        }
        return base

    if vt == 'timeline':
        if not tc.get('startFieldId'):
            return None
        base['fieldIds'] = [f for f in [tc.get('startFieldId'), tc.get('endFieldId'),
                                        tc.get('labelFieldId'), tc.get('groupFieldId'),
                                        *channels] if f and ok(f)]
        base['timeline'] = {k: tc.get(k) for k in
                            ('startFieldId', 'endFieldId', 'labelFieldId', 'groupFieldId')}
        return base

    if vt in ('list', 'gallery', 'miniatures'):
        _cs = _CARD_CFG_PX.get(str(tc.get('cardSize') or 'M').strip().upper()) or {}
        card = {'photoFieldId': tc.get('photoFieldId'),
                'photoSide': 'top' if vt == 'gallery' else (tc.get('photoSide') or 'left'),
                # T795/T802: the gallery's own photo box and column floor (CARD_CFG in
                # Gallery/index.jsx), so a linked gallery prints at its configured size
                # and column count like the mounted one.
                'photoHeight': _cs.get('photoHeight') if vt == 'gallery' else None,
                'minW': _cs.get('minW') if vt == 'gallery' else None,
                'photoFit': tc.get('photoFit') if vt == 'gallery' else None,
                'slot1FieldId': tc.get('slot1FieldId'),
                'slot2Fields': tc.get('slot2Fields') if isinstance(tc.get('slot2Fields'), list) else None,
                'lines': tc.get('lines') if isinstance(tc.get('lines'), list) else None}
        fids = ([card['slot1FieldId']] +
                [f.get('fieldId') for f in (card['slot2Fields'] or []) if isinstance(f, dict)] +
                [f.get('fieldId') for ln in (card['lines'] or []) for f in (ln.get('fields') or [])
                 if isinstance(f, dict)] +
                [card['photoFieldId'], *channels])
        base['fieldIds'] = [f for f in dict.fromkeys(fids) if f and ok(f)]
        if not base['fieldIds']:
            return None
        base['card'] = card
        return base

    if vt == 'table' or vt == '':
        # T306 follow-up: honour COLUMN VISIBILITY. typeConfig.columns is a
        # {fieldId: {visible, …}} map where a missing `visible` means shown
        # (TableGrid's own reading), and colOrder lists EVERY field of the table,
        # not the visible ones. Taking colOrder raw printed 110 columns where the
        # screen shows ~19: two such tables per document (278 rows each) pushed
        # Chromium past Gotenberg's api-timeout -> 503 on the whole PDF.
        colcfg = tc.get('columns') if isinstance(tc.get('columns'), dict) else {}
        shown = lambda f: (colcfg.get(f) or {}).get('visible') is not False
        cols = [f for f in (view.get('visibleFields') or []) if ok(f)]   # explicit list wins
        if not cols:
            cols = [f for f in (tc.get('colOrder') or []) if ok(f) and shown(f)]
        if not cols:
            cols = [f for f in ('field_%d' % k for k in fmap) if shown(f)]
        if not cols:
            return None
        base['viewType'] = 'table'
        if len(cols) > _SYNTH_COL_LIMIT:         # T2493: a print never drops a column silently
            doc_note('A linked list that was not open on screen prints its first %d of %d columns' % (_SYNTH_COL_LIMIT, len(cols)))
        base['columns'] = [{'fieldId': f} for f in cols[:_SYNTH_COL_LIMIT]]
        base['groupBy'] = []
        base['aggregations'] = []
        base['rowOrder'] = []
        base['rowNumbers'] = 'none'
        # T2151: no client, so no open state: the hierarchy prints fully open, indented.
        if isinstance(tc.get('hierarchy'), dict) and tc['hierarchy'].get('parentFieldId'):
            base['hierarchy'] = {'parentFieldId': tc['hierarchy']['parentFieldId'], 'lead': 'none'}
        return base

    if vt == 'chart':
        return _synth_chart_state(tc, base)

    return None                                            # kanban i inne: snapshot-only


def _synth_chart_state(tc, base):
    """T2169 S2: a linked CHART view (and so the Progress bar on a record card)
    printed without a client snapshot. The chart keeps its axes in typeConfig --
    the same keys ChartWidget reads -- and its print state is the chart's own
    (kind 'chart', chartBody = the chart-aggregate body), which pdf_chart paints.
    The host record's link scope and the widget's own filters come from `base`,
    exactly as for the views above. Deliberate v1 limit: a link-dimension filter
    (x.filter / group.filter, a tree the client serializes) is not re-serialized
    here; a chart that has one prints only from the snapshot."""
    x = tc.get('x') if isinstance(tc.get('x'), dict) else {}
    if not x.get('fieldId') or x.get('filter') or (tc.get('group') or {}).get('filter'):
        return None
    y = tc.get('y') if isinstance(tc.get('y'), dict) else {}
    body = {'filters': base['filters'], 'scopeRowIds': base['scopeRowIds'],
            'x': {k: x.get(k) for k in ('fieldId', 'dateBucket', 'sort', 'order', 'includeEmpty', 'limit')
                  if x.get(k) not in (None, '')},
            'y': {'fieldId': y.get('fieldId') or None, 'agg': y.get('agg') or 'count', 'label': y.get('label') or None}}
    g = tc.get('group') if isinstance(tc.get('group'), dict) else {}
    if g.get('fieldId'):
        body['group'] = {'fieldId': g['fieldId']}
    y2 = tc.get('y2') if isinstance(tc.get('y2'), dict) else {}
    if y2.get('agg'):
        body['y2'] = {'fieldId': y2.get('fieldId') or None, 'agg': y2['agg'], 'label': y2.get('label') or None}
    return {'kind': 'chart', 'tableId': base['tableId'], 'chartBody': body,
            'chartType': tc.get('chartType') or 'bar', 'orientation': tc.get('orientation') or 'vertical',
            'stacking': tc.get('stacking') or 'none', 'y2Type': tc.get('y2Type'),
            'progress': tc.get('progress') or None, 'legend': tc.get('legend') or 'bottom',
            'colors': tc.get('colors') or {}, 'barColor': tc.get('barColor') or None,
            'title': '', 'actionWidgetId': base.get('actionWidgetId')}
