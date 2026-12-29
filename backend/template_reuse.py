# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/template_reuse.py -- a page of an app template that REUSES a page template
# ({"template", "map"}): the mapping, the check and the build. Pure, like app_templates.py.
#
# T2701: the app template may give such a page its own words and columns. The page
# template itself stays as it is -- on somebody's own table it asks for nothing more.
#   "words":   {<english text of the page template>: {en, pl, de, es, it}}
#   "columns": [fieldKey...]   the columns of its lists of the "main" table

from . import page_templates
from .template_fields import FIELD_TYPES, tr


def _split_ref(ref):
    parts = str(ref or '').split('.')
    return (parts[0], parts[1]) if len(parts) == 2 else (None, None)


def page_mapping(tpl, page, tids, fids):
    """The {tables, fields} mapping a page-template page needs, from this
    template's `map` and a set of ids (fake for preview, real for apply).
    Returns None when the map does not resolve."""
    pt = page_templates.load_template(page.get('template')) or {}
    pmap = page.get('map') or {}
    tables, fields = {}, {}
    for req in pt.get('requires') or []:
        key = req.get('key')
        ref = pmap.get(key)
        if req.get('kind') == 'table':
            if ref not in tids:
                return None
            tables[key] = tids[ref]
        else:
            tk, fk = _split_ref(ref)
            if (tk, fk) not in fids:
                return None
            fields[key] = fids[(tk, fk)]
    return {'tables': tables, 'fields': fields}


def _synthetic_mapping(tpl, page, index, tids, fids):
    mapping = page_mapping(tpl, page, tids, fids)
    if mapping is None:
        return None, None, None, None
    catalog, link_targets = {}, {}
    for tk, cols in index.items():
        catalog[tids[tk]] = {fids[(tk, fk)]: FIELD_TYPES[s['type']][1]
                             for fk, s in cols.items() if s.get('type') in FIELD_TYPES}
        link_targets[tids[tk]] = {fids[(tk, fk)]: tids.get(s.get('to'))
                                  for fk, s in cols.items() if s.get('type') == 'link_row'}
    people = tpl.get('people') or {}
    return mapping, catalog, link_targets, tids.get(people.get('table'))


def problems(tpl, page, where, index, ids, is_text):
    """A page that reuses a page template must satisfy what THAT template
    declares -- checked with the real validate_mapping against synthetic ids
    (`ids` = (tids, fids)), so the rule is the one apply will meet and not a
    second copy of it."""
    pt = page_templates.load_template(page.get('template'))
    if not pt:
        return [f'{where}: page template "{page.get("template")}" does not exist']
    mapping, catalog, link_targets, people_tid = _synthetic_mapping(tpl, page, index, *ids)
    if mapping is None:
        return [f'{where}: map must give a table key for every table requirement and '
                f'"table.field" for every field requirement']
    out = [f'{where} ({page["template"]}): {p}' for p in page_templates.validate_mapping(
        pt, mapping, catalog, link_targets=link_targets, people_table_id=people_tid)]
    said = page_templates.page_config_texts(pt)
    for text, v in (page.get('words') or {}).items():
        if text not in said:
            out.append(f'{where}: words: the page template "{page["template"]}" does not say "{text}"')
        elif not is_text(v):
            out.append(f'{where}: words["{text}"] is missing')
    cols = index.get((page.get('map') or {}).get('main')) or {}
    out += [f'{where}: column "{c}" is not a field of the mapped table'
            for c in page.get('columns') or [] if c not in cols]
    return out


def _own_columns(cfg, table_id, field_ids):
    """The lists of `table_id` on a rendered page show these fields, in this order."""
    cols = [f'field_{int(f)}' for f in field_ids]
    for view in cfg.get('views') or []:
        for sec in view.get('sections') or []:
            for w in (sec.get('body') or {}).get('layout') or []:
                if w.get('type') != 'data' or str((w.get('shared') or {}).get('tableId')) != str(table_id):
                    continue
                for v in w.get('views') or []:
                    v.setdefault('typeConfig', {}).update(
                        columns={c: {'visible': True} for c in cols}, colOrder=list(cols))
    return cfg


def build(tpl, page, ids, index):
    """The page config of such a page against a set of ids (template_layouts.Ids)."""
    tids, fids, lang = ids.tables, ids.fields, ids.lang
    pt = page_templates.localized(page_templates.load_template(page['template']), lang,
                                  {k: tr(v, lang) for k, v in (page.get('words') or {}).items()})
    mapping = page_mapping(tpl, page, tids, fids)
    if not pt or mapping is None:
        raise page_templates.TemplateProblem([f'page template "{page.get("template")}" cannot be mapped'])
    models = {str(fids[(tk, fk)]): FIELD_TYPES[s['type']][1]
              for tk, cols in index.items() for fk, s in cols.items()
              if s.get('type') in FIELD_TYPES and (tk, fk) in fids}
    cfg = page_templates.render(pt, mapping, field_models=models)
    if page.get('columns'):
        tk = page['map']['main']
        cfg = _own_columns(cfg, tids[tk], [fids[(tk, c)] for c in page['columns']])
    return cfg
