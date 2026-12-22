# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/pdf_conditions.py
# T1334: conditional visibility for the RECORD PDF -- one evaluator for both
# levels that carry a `visibleWhen` rule (the section header and the individual
# widget), split out of pdf_record.py when the new gate pushed that file past
# its size cap (check_file_size, T1333).
#
# The seam is clean by MEASUREMENT, not by preference: nothing here reads
# anything defined in pdf_record. It takes a ctx (record + fmap) and a rule and
# answers show/hide. pdf_record keeps what is genuinely its own -- the `stat`
# arm and the collapse outcome, which only a SECTION has.
"""Record-scoped visibleWhen evaluation for the PDF renderer."""
from .observability.swallow import swallow
from .pdf_common import widget_config, widget_id_of


def _drop_unreadable(node, readable):
    """Prune every leaf whose controller field is not in the record we hold. [T1334]

    THE reason this exists, and it is a recorded trap (T1081, INSTRUKCJA): the
    row we evaluate against is ALREADY role-stripped -- `router_baserow` does
    `d.pop(title, None)`, so a field the requester may not read is ABSENT, not
    empty. Fed to eval_leaf that absence arrives as raw=None, which `equal`
    compares against "" and answers a confident, wrong FALSE. Measured:
    equal/"UW" over a masked field returns False, not None, so an outer
    `hit is None` fail-open never sees it and the element silently disappears
    for exactly the roles that cannot read the controller.

    T1081's rule (b) is the operative one -- fail-open has to be IMPLEMENTED,
    not assumed. A rule naming a field we do not hold drops out of the verdict
    instead of evaluating; a node left with nothing returns None, which every
    caller reads as SHOW. Note the distinction this keeps: a field that is
    PRESENT and empty still evaluates normally, because "" is a real answer.
    """
    if not isinstance(node, dict):
        return None
    kept = []
    for c in node.get('conditions') or []:
        if not isinstance(c, dict):
            continue
        if c.get('type') == 'group':
            g = _drop_unreadable(c, readable)
            if g is not None:
                kept.append(g)
            continue
        fid = c.get('field') if c.get('field') is not None else c.get('fieldId')
        if fid in readable:
            kept.append(c)
    if not kept:
        return None
    return dict(node, conditions=kept)


def _condition_hit(vw, ctx, where, page_id=None, **tags):
    """True / False / None for ONE record-scoped `visibleWhen` tree.

    T1334: ONE evaluator for both levels that have such a rule -- the section
    header and, since this ticket, the individual widget. They ask about the
    same mounted record with the same operators, so a second copy here would
    drift the way every copy in this codebase has; the two CALLERS differ only
    in what they do with the answer (a section can collapse, a widget can only
    print or not).

    `None` means NO ANSWER -- no conditions, no record to ask about, or the rule
    raised -- and every caller must read it as SHOW. That is the fail-open the
    screen also implements (RecordLayoutEngine's sectionCondition and
    widgetCondition, useSectionStatVisibility): something that disappears from a
    document because its controller field was deleted, or was stripped by
    field_meta.roleAccess, or because an operator this build cannot run, looks
    like a bug and looks like a permission while being neither -- and unlike the
    screen, nobody can click a PDF to find out which.
    """
    if not vw.get('conditions') or ctx is None or getattr(ctx, 'record', None) is None:
        return None
    try:
        from .form_visibility import eval_node, upgrade_visible_when
        by_title = {}
        for fid, entry in (getattr(ctx, 'fmap', None) or {}).items():
            try:
                by_title['field_%d' % int(fid)] = entry[0]
            except Exception:
                # T1125: a field dropped here answers as None, and eval_node
                # reads None as "does not match" -- so an element that should
                # have been hidden prints instead. Fail-open is the intent for
                # the WHOLE rule (see the outer handler); silently losing ONE
                # field of it is not.
                swallow(where + ".fmap", page_id=page_id, field_id=fid, **tags)
                continue

        def value_of(field_id):
            title = by_title.get(field_id)
            return (ctx.record or {}).get(title) if title else None

        # T1334: only fields we actually HOLD may vote -- see _drop_unreadable.
        rec = ctx.record or {}
        readable = {fid for fid, title in by_title.items() if title in rec}
        tree = _drop_unreadable(upgrade_visible_when(vw) or vw, readable)
        if tree is None:
            return None
        return eval_node(tree, value_of)
    except Exception:
        # T1300: same fail-open intent as the stat arm; the inner loop was
        # already loud (T1125), the outer arm was not.
        swallow(where, page_id=page_id, **tags)
        return None


def _widget_visible(w, ctx, page_id=None):
    """Whether ONE record widget's own condition lets it print. [T1334]

    Reported by the maintainer: a leave form carries three Text widgets, one per leave
    type, each conditional on `Rodzaj`. The screen shows one; the PDF printed
    all three. The widget loop filtered on the Print flag alone, so
    `config.visibleWhen` -- which RecordLayoutEngine has honoured since T1141 S2
    -- reached the document unread. Sections had their gate here; widgets, the
    other half of the same pair, never got one.

    No `stat` arm and no `collapse`, matching the front end's reasoning: a
    widget in a record layout is always anchored to the row, so there is no
    second source to aggregate from, and it has no header to fold into.
    """
    vw = (widget_config(w) or {}).get('visibleWhen')
    if not isinstance(vw, dict):
        return True
    hit = _condition_hit(vw, ctx, "pdf_record._widget_visible",
                         page_id=page_id, widget_id=widget_id_of(w))
    return hit is None or bool(hit)


def _page_widget_visible(w, current, page_id):
    """T1342: the widget arm of `visibleWhen`, on the PAGE path.

    The screen hides such a widget (SectionedCanvas via useSectionStatVisibility,
    T1141 S10) and the record PDF hides it (pdf_conditions._widget_visible,
    T1334); the page PDF filtered on the Print flag and the role cascade alone,
    so a widget the reader never sees printed anyway. Second half of the pair
    KL-653 names.

    Only the STAT arm can be answered here, and that is not a shortcut: a page
    has no mounted record, which is exactly why WidgetVisibleWhenCfg offers a
    page widget nothing else. Anything else -- a record-arm rule that travelled
    in with a copied config, an unknown source -- prints, which is the same
    fail-open the record path takes when it holds no row.

    The aggregate is the one /api/stat computes, called in-process under the
    CALLER's identity, so a widget cannot become a hole through which a reader
    counts rows they may not see. _stat_section_condition already answers True on
    every failure, so a query that raises or times out prints the widget rather
    than silently dropping it (T1081 rule (b): fail-open is implemented here, not
    assumed). No collapse outcome: a widget has no header to fold into.
    """
    # Deferred: both names live in pdf_record, which imports THIS module -- a
    # top-level import would close the cycle. Same pattern pdf_record uses for
    # the renderers it needs from the hub.
    from .pdf_record import _stat_section_condition, _PageCondCtx
    vw = (widget_config(w) or {}).get('visibleWhen')
    if not isinstance(vw, dict) or vw.get('source') != 'stat':
        return True
    return _stat_section_condition(vw, _PageCondCtx(current), page_id, widget_id_of(w))


def _page_section_visible(header, current, page_id=None, section_id=None):
    """Whether ONE page section's own condition lets it print. [T1342]

    The SECTION arm of the pair KL-653 names, on the page path. `_section_condition`
    already knows both arms; what a PAGE adds is that `_PageCondCtx` carries no
    record, so a record-arm rule fails open there exactly as the screen does, and
    only the stat arm has anything to compute.

    Returns a BOOL, not the tri-state: 'collapse' still prints the section's
    heading (that is what the screen shows for it), so only 'hide' is an answer
    the caller acts on. Folding that here keeps the hub free of the distinction.
    """
    from .pdf_record import _section_condition, _PageCondCtx      # deferred: cycle
    return _section_condition(header, _PageCondCtx(current), page_id, section_id) != 'hide'

