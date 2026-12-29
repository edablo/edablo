# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/page_templates.py -- T1542: page templates ("start from a ready layout").
#
# A template is a page_config with the tenant-specific parts punched out, plus a
# DECLARATION of what the tenant must actually have for the layout to mean
# anything. Applying one is: check the declaration, then substitute.
#
# THE DECLARATION IS THE POINT, not the layout (the maintainer, 2026-09-08): "a silent
# template that attaches itself to the wrong table is worse than an empty page".
# A layout whose widgets quietly point at a table with no status field does not
# fail -- it renders, emptily, and the owner concludes the panel does not work.
# So refusal comes first here and in the tests: every requirement is checked
# against the tenant's REAL field catalogue, and a failure NAMES the thing that
# is missing in the words the template used ("Status field"), not as an id.
#
# Placeholders inside pageConfig, substituted only after validation passes:
#   "{{table:main}}"    -> the mapped table id, as a STRING (page configs carry
#                          shared.tableId as a string -- see any real config)
#   "{{field:status}}"  -> "field_<id>", the key page configs use for columns
#   "{{fieldId:status}}"-> the bare numeric id, for the few places that want it
#
# A template does NOT carry `_gridRes`. The write path stamps it (router_templates
# -> GRID_RES), so a value here would be overwritten -- and a number that looks
# authoritative while being ignored is worse than an absent one. Coordinates are
# in the same 24-column units every real page config uses (24 = full width);
# verified against live configs 2026-09-11, which all read _gridRes=2 with widths
# of 24 and 12. The resolution marker and the column count are different things.
#
# PURE: no DB, no HTTP. The caller passes the tenant's field catalogue in, which
# is what lets the whole refusal path be tested without a server or a tenant.

import json
import os
import re

TEMPLATES_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'templates')

_PLACEHOLDER = re.compile(r'\{\{(table|field|fieldId|operator|uidt):([A-Za-z0-9_]+)\}\}')

# T1762: a requirement may accept SEVERAL field types, and the filter the
# template ships has to match whichever the tenant actually mapped. An
# assignee is a Collaborator in one workspace and a LINK to a people table
# in the next; the rows are the same rows, but `user_is` and `link_row_has`
# are not interchangeable and picking the wrong one does not fail loudly --
# it drops the condition and shows everybody everything (measured in T1744).
# So the operator and the uidt are PLACEHOLDERS too, resolved from the type
# of the field the tenant chose, and the table below is the only place that
# pairing is written down.
_OPERATOR_FOR_MODEL = {
    'multiplecollaboratorsfield': ('user_is', 'MultipleCollaborators'),
    'createdbyfield':             ('user_is', 'CreatedBy'),
    'lastmodifiedbyfield':        ('user_is', 'LastModifiedBy'),
    'linkrowfield':               ('link_row_has', 'LinkToAnotherRecord'),
}


class TemplateProblem(Exception):
    """Refusal with a list of human-readable reasons (the router maps it to 422)."""

    def __init__(self, problems):
        self.problems = list(problems)
        super().__init__('; '.join(self.problems))


def load_catalog(lang='en'):
    """Every template on disk, without its pageConfig -- the picker's list.
    A malformed file is SKIPPED LOUDLY (named in the returned list) rather than
    dropped: a template that silently stops being offered is the same class of
    quiet as the one this module exists to prevent."""
    out = []
    if not os.path.isdir(TEMPLATES_DIR):
        return out
    for name in sorted(os.listdir(TEMPLATES_DIR)):
        if not name.endswith('.json'):
            continue
        path = os.path.join(TEMPLATES_DIR, name)
        try:
            with open(path, encoding='utf-8') as f:
                t = localized(json.load(f), lang)
            out.append({'id': t['id'], 'label': t['label'],
                        'category': t.get('category') or 'other',
                        'description': t.get('description', ''),
                        # T1740: the template's own icon. On a tenant with no
                        # non-system section, applying a template CREATES the
                        # section it lands in, and that section wears this icon --
                        # so the picker has to carry it out of the file.
                        'icon': t.get('icon') or None,
                        'visibility': t.get('visibility') or 'all',
                        'requires': t.get('requires', [])})
        except Exception as e:      # noqa: BLE001 -- reported, never swallowed
            out.append({'id': name[:-5], 'label': name[:-5], 'broken': str(e),
                        'category': 'other', 'description': '', 'icon': None, 'visibility': 'all', 'requires': []})
    return out


# T2090 (the maintainer, 2026-10-29): a template may be kept OUT of the panel's picker and
# still be applied. `"visibility": "ai_only"` marks the three industry templates
# T2070 wrote for the AI builder (catering, service, warehouse): the customer's
# AI may propose them -- template.apply stays open, proposal.py allows it -- but
# no customer sees them in "From template" until the pilot (T2074) and the maintainer's
# separate decision. The filter is on the SERVER, in the catalogue the picker
# receives, not a CSS-hidden row: a hidden-in-the-UI template is still one
# request away for anyone who reads the network tab.
# load_catalog() stays the WHOLE catalogue on purpose -- tests and the AI side
# must keep seeing what exists; only the picker's view is narrowed.
PICKER_HIDDEN = {'ai_only'}


def picker_catalog(lang='en'):
    """load_catalog() minus the templates the panel's picker must not offer."""
    return [t for t in load_catalog(lang) if t.get('visibility') not in PICKER_HIDDEN]


def load_template(template_id):
    """One template in full, or None. `template_id` is used as a FILE NAME, so it
    is restricted to a safe alphabet -- a template id is picked from our own
    catalogue, but it arrives over HTTP and must not be able to leave the dir."""
    if not template_id or not re.fullmatch(r'[a-z0-9_-]{1,64}', str(template_id)):
        return None
    path = os.path.join(TEMPLATES_DIR, f'{template_id}.json')
    if not os.path.exists(path):
        return None
    with open(path, encoding='utf-8') as f:
        return json.load(f)


# T2294: a page template's own words in another language. The file keeps English
# as the source and may carry `"pl": {label, description, requires: {key: label},
# texts: {<english string>: <polish string>}}`. `texts` is applied to the
# human-readable keys of pageConfig (widget titles, view names, field captions)
# by EXACT match -- never to ids, operators or placeholders, which live under
# other keys. Returns a copy; an unknown language or a template with no block
# for it comes back unchanged, so English stays the fallback, not an error.
_TEXT_KEYS = ('title', 'label', 'name', '_fieldLabel', 'fieldLabel')


def _is_text_key(key):
    """_TEXT_KEYS, and every caption of a chosen field: titleFieldLabel,
    dateFieldLabel, endFieldLabel ... (T2594). The setup shows it when the field is
    gone, so an English one in a Polish panel names a field nobody has."""
    return key in _TEXT_KEYS or str(key).endswith('FieldLabel')

# T2297: the interface languages a template's words must exist in. The panel has
# five (frontend/src/i18n/locales); a template that knows two showed a German
# user a German gallery over English names. app_templates.LANGS is THIS tuple.
LANGS = ('en', 'pl', 'de', 'es', 'it')


def page_config_texts(template):
    """Every human-readable string of a page template's pageConfig -- exactly the
    strings localized() would look up in `texts`."""
    found = set()

    def walk(node):
        if isinstance(node, dict):
            for k, v in node.items():
                if _is_text_key(k) and isinstance(v, str) and v.strip():
                    found.add(v)
                else:
                    walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk((template or {}).get('pageConfig') or {})
    return found


def missing_translations(template):
    """T2297: what a page template does NOT say in every language of LANGS --
    label, description, every requirement label and every pageConfig text. []
    means complete. The runtime still falls back to English (localized), so the
    catalogue test is what refuses an incomplete file, loudly, at commit time."""
    out = []
    texts = page_config_texts(template)
    keys = [r.get('key') for r in (template or {}).get('requires') or []]
    for lang in LANGS[1:]:
        block = (template or {}).get(lang)
        if not isinstance(block, dict):
            out.append(f'{lang}: no "{lang}" block')
            continue
        for k in ('label', 'description'):
            if not (isinstance(block.get(k), str) and block[k].strip()):
                out.append(f'{lang}: {k}')
        req = block.get('requires') or {}
        out += [f'{lang}: requires.{k}' for k in keys if not (isinstance(req.get(k), str) and req[k].strip())]
        tx = block.get('texts') or {}
        out += [f'{lang}: texts["{t}"]' for t in sorted(texts) if not (isinstance(tx.get(t), str) and tx[t].strip())]
    return out


def localized(template, lang, words=None):
    """`words` = {english string: replacement} on top of the template's own `texts` (T2701: an app
    template that reuses the page says "Deals" where the page says "Orders")."""
    block = (template or {}).get(lang) if lang and lang != 'en' else None
    if not isinstance(block, dict):
        if not words:
            return template
        block = {}
    out = json.loads(json.dumps(template))
    if block.get('label'):
        out['label'] = block['label']
    if block.get('description'):
        out['description'] = block['description']
    labels = block.get('requires') or {}
    for req in out.get('requires') or []:
        if labels.get(req.get('key')):
            req['label'] = labels[req['key']]
    texts = {**(block.get('texts') or {}), **(words or {})}

    def walk(node):
        if isinstance(node, dict):
            for k, v in node.items():
                if _is_text_key(k) and isinstance(v, str) and v in texts:
                    node[k] = texts[v]
                else:
                    walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    if texts:
        walk(out.get('pageConfig') or {})
    return out


def _accepted_types(req):
    """The field models a requirement accepts. `fieldTypeAnyOf` wins when both
    are present; a requirement with neither accepts anything."""
    any_of = req.get('fieldTypeAnyOf')
    if isinstance(any_of, list) and any_of:
        return [t for t in any_of if t]
    return [req['fieldType']] if req.get('fieldType') else []


def validate_mapping(template, mapping, field_types, link_targets=None,
                     people_table_id=None):
    """Return the list of PROBLEMS with this mapping; empty list = usable.

    `mapping`    {'tables': {key: tableId}, 'fields': {key: fieldId}}
    `field_types` {tableId(int): {fieldId(int): baserow_model_string}} -- the
                  tenant's real catalogue, passed in so this stays pure.

    Every problem names the requirement the way the template phrases it, because
    the person reading it is choosing a table in a picker, not debugging ids.
    """
    problems = []
    tables = {str(k): v for k, v in (mapping or {}).get('tables', {}).items()}
    fields = {str(k): v for k, v in (mapping or {}).get('fields', {}).items()}

    for req in (template or {}).get('requires', []):
        key, label = req.get('key'), req.get('label') or req.get('key')
        if req.get('kind') == 'table':
            if not tables.get(key):
                problems.append(f'Pick a table for "{label}"')
            continue
        # a field requirement: it must be mapped, live in the declared table, and
        # be of the declared TYPE -- the type is what stops a plausible-looking
        # text column standing in for the status a stage widget will read.
        host = req.get('table') or 'main'
        tid = tables.get(host)
        fid = fields.get(key)
        if not fid:
            problems.append(f'Pick a field for "{label}"')
            continue
        if not tid:
            continue                     # already reported as a missing table
        catalog = (field_types or {}).get(int(tid)) or {}
        actual = catalog.get(int(fid))
        if actual is None:
            problems.append(f'"{label}": the chosen field is not in the chosen table')
            continue
        accepted = _accepted_types(req)
        if accepted and actual not in accepted:
            problems.append(
                f'"{label}" needs a {" or a ".join(_human(t) for t in accepted)} field, '
                f'but the chosen one is {_human(actual)}')
            continue
        # T1762: a LINK is only an identity when it points at the table this
        # workspace declared as its people table. Without that the template
        # would ship a filter comparing a row id to nothing in particular --
        # and the failure would be an empty panel, not an error.
        if actual == 'linkrowfield' and req.get('linkMustBePeopleTable'):
            target = ((link_targets or {}).get(int(tid)) or {}).get(int(fid))
            if not people_table_id:
                problems.append(
                    f'"{label}": this workspace has not said which table holds its '
                    f'people, so a link cannot identify the person signed in. Map it '
                    f'under Workspace > Roles > Row visibility, or pick a '
                    f'Collaborator field instead')
            elif target is None or int(target) != int(people_table_id):
                problems.append(
                    f'"{label}": that link points at another table. It has to point '
                    f'at the people table this workspace mapped, or the filter '
                    f'cannot mean "mine"')
    return problems


_HUMAN = {
    'textfield': 'text', 'longtextfield': 'long text', 'numberfield': 'number',
    'singleselectfield': 'single select', 'multipleselectfield': 'multiple select',
    'datefield': 'date', 'booleanfield': 'checkbox', 'linkrowfield': 'link to table',
    'filefield': 'file', 'formulafield': 'formula', 'emailfield': 'email',
}


def _human(model):
    """The field type in the words the panel uses, falling back to the raw model
    name -- an unknown type must still be NAMED, not rendered as an empty gap."""
    return _HUMAN.get(model, model)


def render(template, mapping, field_models=None):
    """The template's pageConfig with every placeholder substituted.

    Raises TemplateProblem if a placeholder has no mapping: reaching here with an
    unmapped key means validate_mapping was skipped or a template declares a
    placeholder it never required, and writing "{{field:status}}" into a live page
    config would produce a page that looks configured and reads nothing.
    """
    tables = {str(k): v for k, v in (mapping or {}).get('tables', {}).items()}
    fields = {str(k): v for k, v in (mapping or {}).get('fields', {}).items()}
    missing = []

    def sub(m):
        kind, key = m.group(1), m.group(2)
        if kind in ('operator', 'uidt'):
            # T1762: which operator this filter needs depends on the TYPE of the
            # field the tenant picked, not on the template. Unknown type -> the
            # placeholder is reported missing rather than guessed, because a
            # wrong operator here is the silent-widening failure.
            model = (field_models or {}).get(str(fields.get(key)))
            pair = _OPERATOR_FOR_MODEL.get(model)
            if not pair:
                missing.append(f'{{{{{kind}:{key}}}}}')
                return m.group(0)
            return pair[0] if kind == 'operator' else pair[1]
        if kind == 'table':
            v = tables.get(key)
            if not v:
                missing.append(f'{{{{table:{key}}}}}')
                return m.group(0)
            return str(v)
        v = fields.get(key)
        if not v:
            missing.append(f'{{{{{kind}:{key}}}}}')
            return m.group(0)
        return str(v) if kind == 'fieldId' else f'field_{v}'

    raw = json.dumps((template or {}).get('pageConfig') or {}, ensure_ascii=False)
    out = _PLACEHOLDER.sub(sub, raw)
    if missing:
        raise TemplateProblem([f'Template placeholder with no mapping: {p}' for p in sorted(set(missing))])
    return json.loads(out)
