# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/chart_field_ids.py -- T2214: store a chart's field references in ONE spelling.
#
# The field schema answers ids as `field_8704`, and every editor compares against
# that. A chart config written by a script could carry the bare number ("8704"):
# the chart engine accepted it (router_chart._fid strips the prefix), so nothing
# looked wrong until the designer called the field "no longer available" and
# offered to clear a working config. Measured 2026-11-12 on the northwind project card
# (table 857): 11 progress bars, all bare.
#
# Normalising -- not refusing -- on save, because configs like that already exist
# and a designer re-saving one must not be blocked over a spelling the engine has
# always read. Applies to every dict that carries `chartType` (a page chart widget
# config, or a chart VIEW's typeConfig inside a linked widget on a record card).

import logging

_log = logging.getLogger(__name__)

_AXES = ('x', 'group', 'y', 'y2')


def _canon(v):
    if isinstance(v, bool):
        return v
    if isinstance(v, int) and v >= 0:
        return 'field_%d' % v
    if isinstance(v, str) and v.isdigit():
        return 'field_' + v
    return v


def canonicalize_chart_field_ids(node):
    """Rewrite bare axis fieldIds of every chart config inside `node`, in place.
    Returns how many were rewritten."""
    changed = 0
    stack = [node]
    while stack:
        cur = stack.pop()
        if isinstance(cur, dict):
            if 'chartType' in cur:
                for k in _AXES:
                    ax = cur.get(k)
                    if isinstance(ax, dict) and 'fieldId' in ax:
                        new = _canon(ax['fieldId'])
                        if new != ax['fieldId']:
                            ax['fieldId'] = new
                            changed += 1
            stack.extend(cur.values())
        elif isinstance(cur, list):
            stack.extend(cur)
    if changed:
        _log.info('chart_field_ids: canonicalised %d bare chart fieldId(s)', changed)
    return changed
