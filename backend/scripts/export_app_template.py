#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/export_app_template.py -- T2294 S6: "Save as template".
#
# Turns a set of tables and pages a tenant ALREADY HAS into an app-template
# file for the gallery (app_templates/<id>.json), so adding a template is a
# matter of building it once in a tenant (sandbox) and exporting it -- minutes,
# not programming. Internal tool (the maintainer / sessions): not a customer feature and
# not reachable from the panel.
#
# WHAT IS EXPORTED: STRUCTURE ONLY. Table names, fields (type, select options,
# links between the exported tables, number/date settings) and the page layouts,
# with every table and field id replaced by a placeholder. NOT ONE ROW of data
# is read -- the script never calls a rows endpoint, so a customer's data cannot
# leak into a template by construction. Sample rows are written by hand (or
# generated) into the "rows" lists afterwards; the file is valid without them.
#
# WHAT IS NOT CARRIED, and is listed on stderr rather than dropped in silence:
#   - field types a template cannot create (formula, lookup, file, created_on,
#     collaborators, ...): skipped, named;
#   - a link to a table that is not part of the export: skipped, named;
#   - anything in a page that still points at a field or table that was not
#     exported: left as it was and named (the page would show an empty column).
#
# Run ON PRODUCTION from a serving tree -- it needs the tenant's data dir
# and Baserow:
#   cd /path/to/edablo && set -a && . ./.env && set +a \
#     && PANEL_DATA_DIR=/path/to/edablo-data \
#        python3 backend/scripts/export_app_template.py --tenant sandbox \
#          --tables 1234,1235 --pages x_abc,x_def --id my-app \
#          --label "My app" --category other [--out FILE]
# Then copy the JSON into app_templates/ in the edit tree, add "pl" texts and
# sample rows, and run: python3 backend/scripts/test_app_templates.py

import argparse
import json
import os
import re
import sys

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

# Baserow REST type -> template type (app_templates.FIELD_TYPES). Anything not
# here cannot be created by a template and is reported.
_TYPES = {'text': 'text', 'long_text': 'long_text', 'number': 'number', 'boolean': 'boolean',
          'date': 'date', 'email': 'email', 'phone_number': 'phone_number', 'url': 'url',
          'single_select': 'single_select', 'multiple_select': 'multiple_select',
          'link_row': 'link_row'}


def slug(name, taken, fallback):
    """A template key ([a-z][a-z0-9_]*) from a human name, unique in `taken`."""
    base = re.sub(r'[^a-z0-9]+', '_', _ascii(name).lower()).strip('_')
    if not base or not base[0].isalpha():
        base = f'{fallback}_{base}'.strip('_')
    base = base[:28]
    key, n = base, 1
    while key in taken:
        n += 1
        key = f'{base}_{n}'
    taken.add(key)
    return key


def _ascii(s):
    table = str.maketrans('ąćęłńóśźżĄĆĘŁŃÓŚŹŻ', 'acelnoszzACELNOSZZ')
    return str(s or '').translate(table).encode('ascii', 'ignore').decode()


def build_template(tables, pages, *, template_id, label, description, category, icon=None):
    """Pure: the template dict from already-fetched structure.

    tables: [{'id': int, 'name': str, 'fields': [<Baserow field json>]}]
    pages:  [{'pageId': str, 'label': str, 'icon': str|None, 'config': {...}}]
    Returns (template, warnings)."""
    warnings = []
    tkeys, taken = {}, set()
    for t in tables:
        tkeys[int(t['id'])] = slug(t['name'], taken, 'table')
    fkeys = {}                                  # field id -> (tableKey, fieldKey)
    out_tables = []
    for t in tables:
        tk = tkeys[int(t['id'])]
        used = set()
        primary = next((f for f in t['fields'] if f.get('primary')), None)
        if primary is None:
            raise SystemExit(f'table {t["id"]} has no primary field')
        pk = slug(primary['name'], used, 'field')
        fkeys[int(primary['id'])] = (tk, pk)
        if primary.get('type') != 'text':
            warnings.append(f'{t["name"]}: primary field "{primary["name"]}" is {primary.get("type")}; '
                            f'a template creates it as text')
        fields = []
        for f in t['fields']:
            if f.get('primary'):
                continue
            kind = _TYPES.get(f.get('type'))
            if not kind:
                warnings.append(f'{t["name"]}: field "{f["name"]}" ({f.get("type")}) cannot be created by a template -- skipped')
                continue
            spec = {'key': slug(f['name'], used, 'field'), 'name': f['name'], 'type': kind}
            if kind == 'link_row':
                target = f.get('link_row_table_id')
                if int(target or 0) not in tkeys:
                    used.discard(spec['key'])
                    warnings.append(f'{t["name"]}: field "{f["name"]}" links to table {target}, which is not exported -- skipped')
                    continue
                spec['to'] = tkeys[int(target)]
            elif kind == 'number':
                spec['decimals'] = int(f.get('number_decimal_places') or 0)
                if f.get('number_negative'):
                    spec['negative'] = True
            elif kind == 'date' and f.get('date_include_time'):
                spec['time'] = True
            elif kind in ('single_select', 'multiple_select'):
                oids = set()
                spec['options'] = [{'id': slug(o.get('value'), oids, 'opt'), 'label': o.get('value') or '',
                                    'color': o.get('color') or 'gray'}
                                   for o in f.get('select_options') or []]
                if not spec['options']:
                    used.discard(spec['key'])
                    warnings.append(f'{t["name"]}: select "{f["name"]}" has no options -- skipped')
                    continue
            fkeys[int(f['id'])] = (tk, spec['key'])
            fields.append(spec)
        out_tables.append({'key': tk, 'name': t['name'],
                           'primary': {'key': pk, 'name': primary['name']},
                           'fields': fields, 'rows': []})

    # A two-way link is ONE thing in a template: apply creates the reverse side
    # itself. When both sides were exported, one has to go -- and which one
    # matters, because the survivor keeps its name and its place in the pages.
    # Keep the side the exported pages refer to more; on a tie, drop the side
    # that carries the panel's automatic reverse name ("<table> - <field>"),
    # i.e. keep the one a person named.
    by_id = {int(f['id']): f for t in tables for f in t['fields']}
    table_name = {int(t['id']): t['name'] for t in tables}
    owner = {int(f['id']): int(t['id']) for t in tables for f in t['fields']}
    pages_raw = json.dumps([p['config'] for p in pages])

    def weight(fid):
        f = by_id[fid]
        auto = str(f.get('name') or '').startswith(str(table_name.get(int(f.get('link_row_table_id') or 0), '\0')) + ' - ')
        return (len(re.findall(r'\bfield_%d\b' % fid, pages_raw)), 0 if auto else 1)

    drop = set()
    for fid, f in by_id.items():
        rel = f.get('link_row_related_field_id')
        if f.get('type') != 'link_row' or not rel or int(rel) not in fkeys or fid not in fkeys:
            continue
        rel = int(rel)
        if fid in drop or rel in drop or owner[fid] == owner.get(rel):
            continue
        drop.add(rel if (weight(fid), -fid) >= (weight(rel), -rel) else fid)
    for fid in drop:
        tk, fk = fkeys.pop(fid)
        ot = next(x for x in out_tables if x['key'] == tk)
        ot['fields'] = [x for x in ot['fields'] if x['key'] != fk]

    out_pages = []
    for p in pages:
        raw = json.dumps(p['config'], ensure_ascii=False)
        for tid, tk in tkeys.items():
            raw = re.sub(r'("(?:tableId|table_id|recordTableId)":\s*)"?%d"?(?=[,}\s])' % tid,
                         r'\1"{{table:%s}}"' % tk, raw)
        for fid, (tk, fk) in fkeys.items():
            raw = re.sub(r'\bfield_%d\b' % fid, '{{field:%s__%s}}' % (tk, fk), raw)
        cfg = json.loads(raw)
        for k in ('pageId', '_rev', '_gridRes', '_missing'):
            cfg.pop(k, None)
        left = sorted(set(re.findall(r'field_\d+', raw)))
        if left:
            warnings.append(f'page {p["pageId"]}: still refers to fields that were not exported: {", ".join(left[:8])}')
        for m in sorted(set(re.findall(r'"(?:tableId|table_id)":\s*"?(\d+)"?', raw))):
            warnings.append(f'page {p["pageId"]}: still refers to table {m}, which is not exported')
        out_pages.append({'label': p.get('label') or p['pageId'], 'icon': p.get('icon') or None,
                          'pageConfig': cfg})

    template = {'id': template_id, 'label': label, 'description': description or label,
                'category': category or 'other', 'icon': icon or None,
                'tables': out_tables, 'pages': out_pages,
                'menu': {'label': label, 'icon': icon or None}}
    return template, warnings


def _fetch(tenant, table_ids, page_ids):
    """The live structure -- field definitions and page configs only, no rows."""
    from backend.baserow_admin import _br_j
    from backend.tenant_context import require_table_in_tenant
    from backend.tenant_paths import page_configs_dir, sidebar_config_dir, NS_DRAFT, NS_LIVE
    tables = []
    for tid in table_ids:
        require_table_in_tenant(int(tid), tenant)          # never another tenant's table
        meta = _br_j(f"/api/database/tables/{int(tid)}/")
        tables.append({'id': int(tid), 'name': meta['name'],
                       'fields': _br_j(f"/api/database/fields/table/{int(tid)}/")})
    labels = {}
    for ns in (NS_LIVE, NS_DRAFT):                         # draft wins
        path = os.path.join(sidebar_config_dir(tenant, ns), 'full_config.json')
        if os.path.exists(path):
            with open(path, encoding='utf-8') as f:
                for sec in (json.load(f).get('sections') or []):
                    for sub in sec.get('subs') or []:
                        labels[sub.get('id')] = (sub.get('label'), sub.get('icon'))
    pages = []
    for pid in page_ids:
        if not re.fullmatch(r'[A-Za-z0-9_-]+', pid):
            raise SystemExit(f'bad page id: {pid}')
        path = next((p for p in (os.path.join(page_configs_dir(tenant, ns), f'{pid}.json')
                                 for ns in (NS_DRAFT, NS_LIVE)) if os.path.exists(p)), None)
        if not path:
            raise SystemExit(f'page {pid} has no config in tenant {tenant}')
        with open(path, encoding='utf-8') as f:
            cfg = json.load(f)
        label, icon = labels.get(pid, (pid, None))
        pages.append({'pageId': pid, 'label': label, 'icon': icon, 'config': cfg})
    return tables, pages


def main(argv=None):
    ap = argparse.ArgumentParser(description='Export tables + pages of a tenant as an app template (structure only).')
    ap.add_argument('--tenant', required=True)
    ap.add_argument('--tables', required=True, help='comma-separated table ids')
    ap.add_argument('--pages', default='', help='comma-separated page ids')
    ap.add_argument('--id', required=True, dest='template_id')
    ap.add_argument('--label', required=True)
    ap.add_argument('--description', default='')
    ap.add_argument('--category', default='other')
    ap.add_argument('--icon', default=None)
    ap.add_argument('--out', default=None, help='file to write (default: stdout)')
    a = ap.parse_args(argv)
    if not re.fullmatch(r'[a-z0-9_-]{1,64}', a.template_id):
        raise SystemExit('--id must match [a-z0-9_-]{1,64}')
    tables, pages = _fetch(a.tenant, [int(x) for x in a.tables.split(',') if x.strip()],
                           [x.strip() for x in a.pages.split(',') if x.strip()])
    template, warnings = build_template(tables, pages, template_id=a.template_id, label=a.label,
                                        description=a.description, category=a.category, icon=a.icon)
    from backend import app_templates
    problems = app_templates.validate_template(template)
    for w in warnings:
        print('WARN  ' + w, file=sys.stderr)
    for p in problems:
        print('INVALID  ' + p, file=sys.stderr)
    text = json.dumps(template, ensure_ascii=False, indent=1) + '\n'
    if a.out:
        with open(a.out, 'w', encoding='utf-8') as f:
            f.write(text)
        print(f'wrote {a.out}: {len(template["tables"])} table(s), {len(template["pages"])} page(s), '
              f'{len(warnings)} warning(s), {len(problems)} problem(s)', file=sys.stderr)
    else:
        sys.stdout.write(text)
    return 1 if problems else 0


if __name__ == '__main__':
    sys.exit(main())
