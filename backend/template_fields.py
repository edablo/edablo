# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/template_fields.py -- T2593 E1: what one template FIELD becomes.
#
# The spec of a field in app_templates/<id>.json has three readers: the validator,
# apply (a Baserow request body plus the panel's own field settings) and the
# preview (the shape the panel's schema endpoint answers). They live side by side
# here so that they cannot drift apart. Pure: no database, no disk.
#
# Beyond {key, name, type}, a field may carry:
#   number, formula   decimals, negative, money: true, prefix, suffix, thousands: true
#   date              time: true, format: "EU" | "US" | "ISO"
#   link_row          to, reverse: {key, name}   the field the other table gets
#   select, formula   options: [{id, label, color}]
#   formula           formula, result  (template_compute.py)
#   lookup, count     through, target
#   file              rows name files of the template (template_files.py)
#   any               settings: {required, unique, default, transitions}
#                     (default: an option id of a single select, or a number)

from . import template_compute as tc

# template type -> (Baserow REST type, Baserow model name, panel uidt).
# The model name is what page-template requirements are written in
# (page_templates.validate_mapping); the uidt is what the browser's schema
# endpoint answers, needed by the preview. One table so the three never drift.
FIELD_TYPES = {
    'text':            ('text', 'textfield', 'SingleLineText'),
    'long_text':       ('long_text', 'longtextfield', 'LongText'),
    'number':          ('number', 'numberfield', 'Number'),
    'boolean':         ('boolean', 'booleanfield', 'Checkbox'),
    'date':            ('date', 'datefield', 'Date'),
    'email':           ('email', 'emailfield', 'Email'),
    'phone_number':    ('phone_number', 'phonenumberfield', 'PhoneNumber'),
    'url':             ('url', 'urlfield', 'URL'),
    'single_select':   ('single_select', 'singleselectfield', 'SingleSelect'),
    'multiple_select': ('multiple_select', 'multipleselectfield', 'MultiSelect'),
    'link_row':        ('link_row', 'linkrowfield', 'LinkToAnotherRecord'),
    'autonumber':      ('autonumber', 'autonumberfield', 'AutoNumber'),
    'formula':         ('formula', 'formulafield', 'Formula'),
    'lookup':          ('lookup', 'lookupfield', 'Lookup'),
    'count':           ('count', 'countfield', 'Count'),
    'file':            ('file', 'filefield', 'Attachment'),
}

# How each language writes numbers: (Baserow separator, currency goes in front).
_NUMBER_STYLE = {'en': ('COMMA_PERIOD', True), 'pl': ('SPACE_COMMA', False),
                 'de': ('PERIOD_COMMA', False), 'es': ('PERIOD_COMMA', False),
                 'it': ('PERIOD_COMMA', False)}
CURRENCY = '€'          # the sample data's currency; the owner changes it in the field's settings
_SETTINGS = ('required', 'unique', 'default', 'transitions')
_FORMULA_UIDT = {'number': 'FormulaNumber', 'date': 'FormulaDate', 'boolean': 'FormulaBoolean'}


def tr(value, lang):
    """A template string in `lang`: plain strings pass through, {"en","pl",...}
    objects pick the language and fall back to English. The fallback is for a
    language the panel may add later; a SHIPPED template that needs it fails
    missing_translations() and the catalogue test (T2297)."""
    if isinstance(value, dict):
        v = value.get(lang)
        if v is None:
            v = value.get('en')
        if v is None and value:
            v = next(iter(value.values()))
        return '' if v is None else v
    return value


def reverse_specs(tables):
    """{table: [field spec]} of the reverse links this template names. They exist as
    soon as the link does, so apply records their id instead of creating them."""
    out = {}
    for t in tables or []:
        for f in (t.get('fields') or []) if isinstance(t, dict) else []:
            rev = f.get('reverse') if isinstance(f, dict) else None
            if isinstance(rev, dict) and f.get('type') == 'link_row':
                out.setdefault(f.get('to'), []).append({
                    'key': rev.get('key'), 'name': rev.get('name'), 'type': 'link_row',
                    'to': t.get('key'), 'reverse_of': f.get('key')})
    return out


# --------------------------------------------------------------- validation --

def _check_settings(spec):
    st = spec.get('settings')
    if st is None:
        return []
    if not isinstance(st, dict):
        return ['settings is not an object']
    out = [f'unknown setting "{k}"' for k in st if k not in _SETTINGS]
    if spec['type'] in tc.COMPUTED:
        out.append('a computed field has no settings')
    out += [f'{k} is true or left out' for k in ('required', 'unique') if st.get(k) not in (None, True)]
    ids = {o.get('id') for o in spec.get('options') or [] if isinstance(o, dict)}
    if 'default' in st and spec['type'] == 'number':
        v = st['default']
        if (isinstance(v, bool) or not isinstance(v, (int, float)) or round(v, tc.places(spec)) != v
                or (v < 0 and not spec.get('negative'))):
            out.append('default of a number is a number the field can hold')
    elif 'default' in st and (spec['type'] != 'single_select' or st['default'] not in ids):
        out.append('default is an option id of a single select, or a number')
    for step in st.get('transitions') or []:
        if (spec['type'] != 'single_select' or not isinstance(step, dict)
                or step.get('to') not in ids or step.get('from', '*') not in ids | {'*'}):
            out.append('a transition is {from, to} with option ids of a single select')
            break
    return out


def check_field(tk, spec, index):
    """Problems of one field beyond its key, name and type; [] = fine."""
    kind = spec['type']
    out = _check_settings(spec)
    for affix in ('prefix', 'suffix'):          # Baserow refuses a longer one in the middle of the install (T2619)
        v = spec.get(affix)
        long = [x for x in (v.values() if isinstance(v, dict) else [v]) if isinstance(x, str) and len(x) > 10]
        out += [f'{affix} "{x}" is longer than 10 characters' for x in long]
    if kind in tc.COMPUTED:
        out += tc.check_field(tk, spec, index)
    if any(spec.get(k) for k in ('money', 'prefix', 'suffix', 'thousands')) and not (
            kind == 'number' or (kind == 'formula' and spec.get('result') == 'number')):
        out.append('money, prefix, suffix and thousands belong to a number')
    if spec.get('format') not in (None, 'EU', 'US', 'ISO'):
        out.append('format is EU, US or ISO')
    if 'shift' in spec and (kind != 'date' or spec['shift'] not in ('month', False)):
        out.append('shift is "month" or false, on a date')
    rev = spec.get('reverse')
    if rev is not None and (kind != 'link_row' or not isinstance(rev, dict) or spec.get('to') == tk):
        out.append('reverse {key, name} belongs to a link to ANOTHER table')
    return out


# -------------------------------------------------------------------- apply --

def number_format(spec, lang):
    """Baserow's number settings. Money follows the language: €1,234.50 or 1.234,50 €."""
    separator, front = _NUMBER_STYLE.get(lang, _NUMBER_STYLE['en'])
    prefix, suffix = tr(spec.get('prefix') or '', lang), tr(spec.get('suffix') or '', lang)
    if spec.get('money'):
        prefix, suffix = (CURRENCY, '') if front else ('', CURRENCY)
    return {'number_decimal_places': tc.places(spec),
            'number_separator': separator if spec.get('money') or spec.get('thousands') else '',
            'number_prefix': prefix, 'number_suffix': suffix}


def body(spec, lang):
    """The Baserow request body, without its name and without ids and formula text,
    which exist only once the other fields do."""
    kind = spec['type']
    out = {'type': FIELD_TYPES[kind][0]}
    if kind == 'number' or (kind == 'formula' and spec.get('result') == 'number'):
        out.update(number_format(spec, lang))
    if kind == 'number':
        out['number_negative'] = bool(spec.get('negative', False))
        if (spec.get('settings') or {}).get('default') is not None:
            # filled in by the database, so also for a role that does not see the field (T2665)
            out['number_default'] = spec['settings']['default']
    if kind == 'date' or (kind == 'formula' and spec.get('result') == 'date'):
        out['date_format'] = spec.get('format') or 'ISO'
        if spec.get('time'):
            out['date_include_time'] = True
            out['date_time_format'] = '24'
    if kind in ('single_select', 'multiple_select'):
        out['select_options'] = [{'value': tr(o['label'], lang), 'color': o['color']}
                                 for o in spec['options']]
    return out


def settings(spec, lang):
    """The panel's own settings of this field (field_meta), or {}. Option ids become
    labels: that is what field_meta stores."""
    st, out = spec.get('settings') or {}, {}
    labels = {o['id']: tr(o['label'], lang) for o in spec.get('options') or []}
    for k in ('required', 'unique'):
        if st.get(k):
            out[k] = True
    if st.get('transitions'):
        out['transitions'] = [{'role': '*', 'from': labels.get(s.get('from', '*'), '*'), 'to': labels[s['to']]}
                              for s in st['transitions']]
    if spec['type'] == 'formula' and labels:
        out['selectStyle'] = {'options': [{'value': labels[o['id']], 'color': o['color']}
                                          for o in spec['options']]}
    return out


# ------------------------------------------------------------------ preview --

def preview_field(fid, title, spec, lang, index):
    """One field as the panel's schema endpoint describes it (without select options
    and link targets, which need the preview's own ids)."""
    kind = spec['type']
    result = tc.result_of(spec, index) if kind in tc.COMPUTED else kind
    uidt = base = FIELD_TYPES[kind][2]
    if kind in ('formula', 'lookup'):
        uidt = _FORMULA_UIDT.get(result, base)
    out = {'id': f'field_{fid}', 'title': title, 'uidt': uidt, 'base_uidt': base,
           'primary': False, 'system': False}
    shape = spec
    if kind == 'lookup':        # a lookup looks like the field it shows
        shape = index[index[spec['_table']][spec['through']]['to']][spec['target']]
    if result == 'number' and kind not in ('count', 'autonumber'):
        nf = number_format(shape, lang)
        out.update({k: v for k, v in nf.items() if k != 'number_decimal_places'})
        out['number_decimal_places'] = nf['number_decimal_places']
        out['dtxs'] = str(nf['number_decimal_places'])
    if result == 'date':
        out['date_format'] = shape.get('format') or 'ISO'
        out['date_include_time'] = bool(shape.get('time'))
        if kind == 'date' and shape.get('time'):
            out['uidt'] = 'DateTime'            # as the schema endpoint names it: the hour is shown
    return out
