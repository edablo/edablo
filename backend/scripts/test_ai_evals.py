#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_ai_evals.py
# T1753 S7 -- EVALS WITHOUT A MODEL, for nl-filter and the automation generator.
# Run from repo root:  python3 backend/scripts/test_ai_evals.py
#
# What a model-free eval can and cannot do, stated up front so nobody reads more
# into a green run than it says:
#
#   IT CANNOT check that the model answers a sentence well. That needs the model,
#   costs money per run, and is not something CI should do on every commit.
#
#   IT CAN check the two halves either side of the model, and between them they
#   are where regressions actually happen:
#     1. THE PROMPT -- pinned by (version, sha256 of the stable text). Editing a
#        prompt without bumping its *_PROMPT_VERSION fails here. This is the
#        tripwire: prompts are edited casually because nothing breaks when you
#        get them wrong, and the damage shows up as "the AI got worse lately".
#     2. THE TRANSFORM -- a recorded model reply for a real sentence, through
#        the real post-processing, against the exact expected output. This is
#        the Verify-1 parity contract ("the same sentence gives the same pills")
#        in executable form: the model's reply is fixed, so any change in the
#        pills is OUR change.
#
# Adding a case: put the sentence, the reply the model actually gave, and what
# the panel should produce. A reply you invented is a fine test of the
# transform and a poor eval -- mark it so, as the SYNTHETIC ones below are.
import hashlib
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend import ai_output                                          # noqa: E402
import backend.router_ai_nlfilter as nlf                               # noqa: E402
import backend.router_automations as autom                             # noqa: E402
import backend.router_help as helper                                   # noqa: E402
from backend import record_text_ai as rta                               # noqa: E402  (T2651)

FAILS = []


def check(name, cond):
    print(('PASS ' if cond else 'FAIL ') + name)
    if not cond:
        FAILS.append(name)


# ════════════════════════════════════════════════════════════════
# A fixed table. Ids and options are frozen here so a case's expected output is
# readable without a database.
# ════════════════════════════════════════════════════════════════
FIELDS = [
    {"id": "field_1", "fid": 1, "title": "Name", "uidt": "SingleLineText",
     "model": "textfield", "options": [], "lookup_options": [],
     "link_table_id": None, "link_primary_col": None},
    {"id": "field_2", "fid": 2, "title": "Amount", "uidt": "Number",
     "model": "numberfield", "options": [], "lookup_options": [],
     "link_table_id": None, "link_primary_col": None},
    {"id": "field_3", "fid": 3, "title": "Status", "uidt": "SingleSelect",
     "model": "singleselectfield", "options": ["New", "In progress", "Done"],
     "lookup_options": [], "link_table_id": None, "link_primary_col": None},
    {"id": "field_4", "fid": 4, "title": "Due", "uidt": "Date",
     "model": "datefield", "options": [], "lookup_options": [],
     "link_table_id": None, "link_primary_col": None},
    {"id": "field_5", "fid": 5, "title": "Paid", "uidt": "Checkbox",
     "model": "booleanfield", "options": [], "lookup_options": [],
     "link_table_id": None, "link_primary_col": None},
]
BY_ID = {f["id"]: f for f in FIELDS}


class _NoCursor:
    """_transform only touches a cursor for LINK fields; none of the cases below
    uses one, and this makes that a hard fact rather than an assumption."""
    def execute(self, *a, **kw):
        raise AssertionError("the transform reached the database for a non-link case")

    def fetchone(self):
        raise AssertionError("the transform reached the database for a non-link case")


# ════════════════════════════════════════════════════════════════
# 1. PROMPT PINS
# ════════════════════════════════════════════════════════════════
def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


NL_PROMPT = nlf._stable_system_prompt("Orders", FIELDS)
AUTOM_PROMPT = autom._nl_stable_prompt("1: Orders\n  2: Amount [number]\n")
HELP_PROMPT = helper._system_prompt([{"path": "views/kanban.md", "title": "Kanban"}])
RECORD_TEXT_PROMPT = rta.stable_prompt("Orders", FIELDS) + rta.edit_block("x") + rta.explain_prompt("Orders", FIELDS)

# THE PROMPT VERSION CONTRACT (the routers point here rather than each
# repeating it): every prompt-owning module exports a *_PROMPT_VERSION.
# Bump it whenever the prompt text changes in a way a model could notice,
# and update the hash below in the SAME commit. Edit a prompt without
# doing that and this fails -- which is the entire point, because a prompt
# regression is otherwise invisible until someone says "the AI got worse
# lately" and nobody can name the commit.
#   v1 = everything up to 94f72f92
#   v2 = T1753 S6 moved the date out of the cached prefix (no rule
#        changed, the ORDER did)
#   v3 = T1746 gave the generator the edablo_email action AND retracted the
#        line that told it email is impossible ("suggest an http_request to
#        the user's own webhook"). A rule the model was following was
#        REVERSED, which is exactly the kind of change this pin exists to
#        make someone acknowledge.
#   automations v4 = T2489: the trigger's values are read with the row number (`.0`); the
#        short form the prompt taught came out empty in every run.
#   automations v5 = T2495: a select / link value is read with .value / .*.value; the bare
#        form the prompt taught is an object and never equals an option name.
#   automations v6 = T2622: an apostrophe in a text is written \', the doubled one it taught
#        cannot be saved.
#   record-text v1 = T2651: the Text of a record card (write, edit and explain share one pin).
#   help v3 = T2380: answers from sections of the manual (found by a word search, plus a
#        search tool) instead of the whole help/ base pasted into the prompt.
PINS = {
    "nl-filter": (nlf.NL_FILTER_PROMPT_VERSION, 2, _sha(NL_PROMPT)),
    "automations": (autom.AUTOMATION_PROMPT_VERSION, 6, _sha(AUTOM_PROMPT)),
    "help": (helper.HELP_PROMPT_VERSION, 3, _sha(HELP_PROMPT)),
    "record-text": (rta.RECORD_TEXT_PROMPT_VERSION, 1, _sha(RECORD_TEXT_PROMPT)),
}
EXPECTED_HASH = {
    "nl-filter": "8c07389b0b1f446a",
    "automations": "ed11194420a1f7ef",
    "help": "3c6776f388487ae9",
    "record-text": "e84cda1de298d1e5",
}
for name, (got_v, want_v, got_hash) in PINS.items():
    check('%s prompt version is pinned at v%d' % (name, want_v), got_v == want_v)
    check('%s prompt text matches its pinned version (else: bump the version '
          'and update EXPECTED_HASH, deliberately)' % name,
          got_hash == EXPECTED_HASH[name])

# The contract the prompt must keep, independent of its wording. These are the
# things that, if silently dropped in an edit, produce a model reply the
# transform then throws away -- an empty filter with no error anywhere.
check('nl-filter prompt lists every field id',
      all(f["id"] in NL_PROMPT for f in FIELDS))
check('nl-filter prompt lists the select options verbatim',
      "In progress" in NL_PROMPT)
check('nl-filter prompt still demands a bare JSON object',
      "ONLY a JSON object" in NL_PROMPT)
check('nl-filter prompt still names the response keys',
      all(k in NL_PROMPT for k in ('"logicalOperator"', '"conditions"', '"operator"')))
check('nl-filter prompt forbids numeric ids in answers',
      "never numeric ids" in NL_PROMPT)
check('S6: today\'s date is NOT in the cached block', "Today is" not in NL_PROMPT)
check('S6: today\'s date IS sent, after the breakpoint',
      nlf._system_prompt("Orders", FIELDS)[1]["text"].startswith("Today is"))
check('S6: the cached block carries the breakpoint',
      nlf._system_prompt("Orders", FIELDS)[0]["cache_control"]["type"] == "ephemeral")
check('automations prompt still demands a bare JSON object',
      "ONLY a JSON object" in AUTOM_PROMPT)
check('automations prompt still carries the tenant catalogue',
      "TENANT TABLES:" in AUTOM_PROMPT)
check('S6: automations date is out of the cached block', "Today is" not in AUTOM_PROMPT)

check('help prompt names the manual as the only authority on the panel',
      "ONLY authority" in HELP_PROMPT and "never invent" in HELP_PROMPT)
check('help prompt asks for an English search when the sections do not answer',
      "call search_manual with English words" in HELP_PROMPT
      and helper._SEARCH_TOOL["name"] == "search_manual")
check('help prompt still demands the SOURCES line', "'SOURCES:'" in HELP_PROMPT)
check('help prompt carries the contents of the manual, not its text',
      HELP_PROMPT.endswith("views/kanban.md -- Kanban"))


# ════════════════════════════════════════════════════════════════
# 2. SENTENCE -> RECORDED MODEL REPLY -> EXPECTED PILLS
# ════════════════════════════════════════════════════════════════
def _pills(reply):
    parsed = ai_output.parse_json(reply, default={})
    raw = parsed.get("conditions") if isinstance(parsed, dict) else None
    conds, dropped = nlf._transform(_NoCursor(), raw if isinstance(raw, list) else [], BY_ID)
    logical = "or" if str(parsed.get("logicalOperator", "and")).lower() == "or" else "and"
    mode = "append" if str(parsed.get("mode", "replace")).lower() == "append" else "replace"
    return conds, dropped, logical, mode


NL_CASES = [
    # (name, sentence, recorded model reply, expected conditions, expected dropped, logical, mode)
    ("status done (PL)", "pokaż tylko zakończone",
     '{"logicalOperator":"and","mode":"replace","conditions":'
     '[{"field":"field_3","operator":"equal","value":"Done"}]}',
     [{"id": "ai_0", "field": "field_3", "fieldUidt": "SingleSelect",
       "operator": "equal", "value": "Done"}], [], "and", "replace"),

    ("amount over 1000", "amount greater than 1000",
     '{"conditions":[{"field":"field_2","operator":"higher_than","value":"1000"}]}',
     [{"id": "ai_0", "field": "field_2", "fieldUidt": "Number",
       "operator": "higher_than", "value": "1000"}], [], "and", "replace"),

    ("fenced reply survives", "unpaid",
     '```json\n{"conditions":[{"field":"field_5","operator":"boolean","value":"false"}]}\n```',
     [{"id": "ai_0", "field": "field_5", "fieldUidt": "Checkbox",
       "operator": "boolean", "value": "false"}], [], "and", "replace"),

    ("two conditions keep their order", "done and over 500",
     '{"logicalOperator":"and","conditions":['
     '{"field":"field_3","operator":"equal","value":"Done"},'
     '{"field":"field_2","operator":"higher_than","value":"500"}]}',
     [{"id": "ai_0", "field": "field_3", "fieldUidt": "SingleSelect",
       "operator": "equal", "value": "Done"},
      {"id": "ai_1", "field": "field_2", "fieldUidt": "Number",
       "operator": "higher_than", "value": "500"}], [], "and", "replace"),

    ("OR is preserved", "new or in progress",
     '{"logicalOperator":"or","conditions":['
     '{"field":"field_3","operator":"equal","value":"New"},'
     '{"field":"field_3","operator":"equal","value":"In progress"}]}',
     [{"id": "ai_0", "field": "field_3", "fieldUidt": "SingleSelect",
       "operator": "equal", "value": "New"},
      {"id": "ai_1", "field": "field_3", "fieldUidt": "SingleSelect",
       "operator": "equal", "value": "In progress"}], [], "or", "replace"),

    ("append mode", "add to existing: paid",
     '{"mode":"append","conditions":[{"field":"field_5","operator":"boolean","value":"true"}]}',
     [{"id": "ai_0", "field": "field_5", "fieldUidt": "Checkbox",
       "operator": "boolean", "value": "true"}], [], "and", "append"),

    # SYNTHETIC (invented replies): the transform's refusals. Each is a shape a
    # model does produce -- an option it made up, a field that is not there, an
    # operator borrowed from another type -- and each must be DROPPED WITH A
    # REASON rather than passed through as a filter that quietly matches nothing.
    ("invented option is dropped", "status shipped",
     '{"conditions":[{"field":"field_3","operator":"equal","value":"Shipped"}]}',
     [], ["option not found for Status"], "and", "replace"),

    ("unknown field is dropped", "filter by colour",
     '{"conditions":[{"field":"field_99","operator":"equal","value":"red"}]}',
     [], ["unknown field field_99"], "and", "replace"),

    ("operator from the wrong type is dropped", "amount contains 5",
     '{"conditions":[{"field":"field_2","operator":"multiple_select_has","value":"5"}]}',
     [], ['invalid operator "multiple_select_has" for Amount'], "and", "replace"),

    ("empty value is dropped", "name is",
     '{"conditions":[{"field":"field_1","operator":"equal","value":""}]}',
     [], ["empty value for Name"], "and", "replace"),

    ("unparseable reply yields no filter", "???",
     'I am not sure what you mean.', [], [], "and", "replace"),

    ("case-insensitive option still matches", "status DONE",
     '{"conditions":[{"field":"field_3","operator":"equal","value":"done"}]}',
     [{"id": "ai_0", "field": "field_3", "fieldUidt": "SingleSelect",
       "operator": "equal", "value": "Done"}], [], "and", "replace"),
]

for name, _sentence, reply, want_conds, want_dropped, want_logical, want_mode in NL_CASES:
    conds, dropped, logical, mode = _pills(reply)
    check('nl-filter eval: %s -- conditions' % name, conds == want_conds)
    check('nl-filter eval: %s -- dropped' % name, dropped == want_dropped)
    check('nl-filter eval: %s -- logical/mode' % name,
          (logical, mode) == (want_logical, want_mode))

# The date tokens the prompt promises must be the ones the transform accepts --
# the two lists are written in different functions and drifted apart once already.
for token in ("today", "yesterday", "tomorrow", "this_week", "last_month", "next_year"):
    check('date token "%s" is both offered and accepted' % token,
          token in NL_PROMPT and nlf._valid_date_sub(token) == token)
check('date token with an N offset is accepted',
      nlf._valid_date_sub("days_ago::7") == "days_ago::7")
check('an exact date is accepted', nlf._valid_date_sub("exact_date::2026-09-19")
      == "exact_date::2026-09-19")
check('a made-up date token is refused', nlf._valid_date_sub("next_fortnight") is None)


# ════════════════════════════════════════════════════════════════
# 3. AUTOMATION GENERATOR
# ════════════════════════════════════════════════════════════════
BY_TID = {11: {"name": "Orders", "fields": {}}, 12: {"name": "Invoices", "fields": {}}}

AUTOM_CASES = [
    ("periodic trigger keeps hour and minute",
     '{"name":"Nightly","trigger":{"type":"periodic","interval":"DAY","hour":8,"minute":30},'
     '"actions":[{"type":"http_request","method":"POST","url":"https://example.test/hook"}]}',
     lambda spec: spec["trigger"] == {"type": "periodic", "interval": "DAY",
                                      "hour": 8, "minute": 30}),

    ("row trigger resolves the table name",
     '{"name":"On new order","trigger":{"type":"local_baserow_rows_created","tableId":11},'
     '"actions":[{"type":"http_request","method":"POST","url":"https://example.test/h"}]}',
     lambda spec: spec["trigger"]["tableName"] == "Orders"),

    ("an out-of-range hour is clamped, not rejected",
     '{"name":"X","trigger":{"type":"periodic","interval":"DAY","hour":99,"minute":-4},'
     '"actions":[{"type":"http_request","method":"POST","url":"https://example.test/h"}]}',
     lambda spec: spec["trigger"]["hour"] == 23 and spec["trigger"]["minute"] == 0),

    ("an unknown interval falls back to DAY",
     '{"name":"X","trigger":{"type":"periodic","interval":"FORTNIGHT"},'
     '"actions":[{"type":"http_request","method":"POST","url":"https://example.test/h"}]}',
     lambda spec: spec["trigger"]["interval"] == "DAY"),

    ("notes survive to the user",
     '{"name":"X","trigger":{"type":"periodic","interval":"DAY"},'
     '"actions":[{"type":"http_request","method":"POST","url":"https://example.test/h"}],'
     '"notes":["Email is not available; use a webhook."]}',
     lambda spec: True),
]

for name, reply, predicate in AUTOM_CASES:
    raw = ai_output.parse_json(reply, default=None)
    try:
        spec, notes = autom._nl_normalize(raw, BY_TID)
        ok = predicate(spec)
    except Exception as e:
        ok = False
        print('   (%s raised %s)' % (name, e))
    check('automation eval: %s' % name, ok)

check('automation eval: notes are carried through',
      autom._nl_normalize(ai_output.parse_json(AUTOM_CASES[4][1]), BY_TID)[1]
      == ["Email is not available; use a webhook."])

# Refusals: a spec the panel cannot materialize must be a 4xx/5xx with a reason,
# never a half-built automation the user then has to debug.
for name, reply, want_status in [
    ("unknown trigger type", '{"trigger":{"type":"telepathy"},"actions":[]}', 422),
    ("trigger on a table of another tenant",
     '{"trigger":{"type":"local_baserow_rows_created","tableId":999},"actions":[]}', 422),
    ("not an object at all", '"just a sentence"', 502),
]:
    try:
        autom._nl_normalize(ai_output.parse_json(reply), BY_TID)
        got = None
    except Exception as e:
        got = getattr(e, "status_code", None)
    check('automation eval: %s -> %s' % (name, want_status), got == want_status)

# ════════════════════════════════════════════════════════════════
# T2070 (AI Builder B) -- GOLDEN EXAMPLES: sentence -> proposal.
# backend/ai_docs/examples.json is ALSO what the connector serves the model as
# edablo://docs/examples, so a case that stops passing here is a worked example
# that teaches the model something the panel refuses. All replies are SYNTHETIC
# (hand-written): they pin the contract, not a model's behaviour.
# ════════════════════════════════════════════════════════════════
import json                                                            # noqa: E402
import re as _re                                                       # noqa: E402
from backend import page_templates                                     # noqa: E402
from backend.pageconfig_schema import validate_page_config             # noqa: E402
from backend.proposal import validate_proposal, validate_proposal_semantic, OpError   # noqa: E402

with open(os.path.join(ROOT, 'backend', 'ai_docs', 'examples.json'), encoding='utf-8') as _f:
    GOLDEN = json.load(_f)

try:
    from backend.builder_schema import validate_strict, catalog_from_fields   # T2069 A
except ImportError:
    validate_strict = catalog_from_fields = None
    print('NOTE backend.builder_schema not on this tree yet (T2069): golden examples '
          'checked against the Proposal contract and page skeleton only')

_FIX_TABLES = {str(t['id']): t for t in GOLDEN['fixture']['tables']}
_FIX_TYPES = {int(tid): {f['id']: f['type'] for f in t['fields']} for tid, t in _FIX_TABLES.items()}
_STRICT_CATALOG = None
if catalog_from_fields:
    _STRICT_CATALOG = catalog_from_fields({
        tid: [dict({'id': 'field_%d' % f['id'], 'name': f['name'], 'type': f['type']},
                   # T2121: a map needs the Location setting, a tree the self-link target
                   **{k: f[k] for k in ('location', 'link_table_id') if k in f})
              for f in t['fields']]
        for tid, t in _FIX_TABLES.items()})

# keys EDABLO maintains itself; a proposal that carries one is teaching the model
# to write state it must never write (agreed with T2069 A, 2026-10-29)
_READ_ONLY = _re.compile(r'"(_rev|_gridRes|_fieldLabel|fieldLabel|\w+FieldLabel|fieldName|'
                         r'enabledTypes|userFilter|visibleFields|_initViewType)"\s*:')


def _field_refs_ok(page):
    """Every field_N a widget names must exist in the table that widget reads."""
    bad = []
    for view in page.get('views', []):
        for sec in view.get('sections', []):
            for w in sec.get('body', {}).get('layout', []):
                tid = str((w.get('shared') or {}).get('tableId') or (w.get('config') or {}).get('tableId') or '')
                if not tid:
                    continue
                known = {'field_%d' % f['id'] for f in _FIX_TABLES.get(tid, {}).get('fields', [])}
                for ref in set(_re.findall(r'field_\d+', json.dumps(w))):
                    if ref not in known:
                        bad.append('%s: %s not in table %s' % (w.get('id'), ref, tid))
    return bad


# T2070 / T2071: the server runs validate_proposal_semantic on every proposal
# before it stores it (POST /api/ai-builder/proposals). The golden set must pass
# the SAME check, against the fixture as the "live" workspace -- otherwise the
# docs teach a shape the server refuses (measured 2026-10-30: all seven new-page
# examples used page.save, which the server answers with "page does not exist
# -- use page.create").
_FIX_PAGES = set(GOLDEN['fixture'].get('pages') or [])
_FIX_MENU = GOLDEN['fixture'].get('menu') or {}
# Baserow's field type names, as POST /api/raw/tables/{id}/fields takes them
_BASEROW_TYPES = {'text', 'long_text', 'number', 'rating', 'boolean', 'date', 'email', 'url',
                  'phone_number', 'single_select', 'multiple_select', 'link_row', 'file',
                  'formula', 'lookup', 'rollup', 'count', 'autonumber', 'duration',
                  'multiple_collaborators', 'created_on', 'last_modified', 'uuid', 'password'}


class _FixtureContext:
    """proposal.LiveContext, answered from the golden fixture."""

    def visible_fields(self, tid):
        t = _FIX_TABLES.get(str(tid))
        return None if t is None else {f['id']: {'id': f['id'], 'title': f['name']} for f in t['fields']}

    def page_exists(self, page_id):
        return page_id in _FIX_PAGES

    # T2116: field_meta.save asks the field's Baserow type and its current settings.
    _MODEL_TYPE = {'textfield': 'text', 'longtextfield': 'long_text', 'numberfield': 'number',
                   'datefield': 'date', 'booleanfield': 'boolean', 'linkrowfield': 'link_row',
                   'singleselectfield': 'single_select', 'multipleselectfield': 'multiple_select'}

    def field_def(self, tid, fid):
        model = _FIX_TYPES.get(int(tid), {}).get(int(fid))
        return {'id': int(fid), 'type': self._MODEL_TYPE.get(model, model)} if model else None

    def field_meta_entry(self, tid, fid):
        return {}

    def structure_errors(self, skind, payload):
        if not validate_strict:
            return []
        return validate_strict(skind, payload, _STRICT_CATALOG).get('errors') or []


check('golden: exactly 16 cases', len(GOLDEN['cases']) == 16)
check('golden: case ids are unique', len({c['id'] for c in GOLDEN['cases']}) == len(GOLDEN['cases']))
check('golden: both languages present',
      {c['lang'] for c in GOLDEN['cases']} == {'pl', 'en'})
check('golden: the monthly-sales case is a chart and says not pivot',
      any(c['widget'] == 'chart' and c.get('not') == 'pivot' for c in GOLDEN['cases']))

for case in GOLDEN['cases']:
    name = 'golden %s' % case['id']
    try:
        prop = validate_proposal(case['proposal'], source='golden')
        ok = True
    except ValueError as e:
        prop, ok = None, False
        print('   (%s: %s)' % (name, e))
    check('%s: valid Proposal' % name, ok)
    check('%s: has a plain-words summary' % name, len(case['proposal'].get('summary', '')) > 20)
    check('%s: carries no read-only key' % name, not _READ_ONLY.search(json.dumps(case['proposal'])))
    if not prop:
        continue
    try:
        validate_proposal_semantic(case['proposal'], _FixtureContext(), source='golden')
        sem = None
    except OpError as e:
        sem = str(e)
    check('%s: passes the SERVER-SIDE semantic check (T2071)' % name, sem is None)
    if sem:
        print('   ' + sem.replace('\n', '\n   '))
    created_pages = [op['target'].get('pageId') for op in prop['ops'] if op['kind'] == 'page.create']
    for i, op in enumerate(prop['ops']):
        if op['kind'] == 'page.create':
            check('%s op%d: page.create names a page that does not exist yet' % (name, i),
                  op['target'].get('pageId') not in _FIX_PAGES)
            check('%s op%d: a new page is also put in the menu (else nobody sees it)' % (name, i),
                  any(o['kind'] == 'sidebar.save' for o in prop['ops']))
        if op['kind'] == 'sidebar.save':
            subs = [sub.get('id') for sec in op['payload'].get('sections', []) for sub in sec.get('subs', [])]
            old = [sub.get('id') for sec in _FIX_MENU.get('sections', []) for sub in sec.get('subs', [])]
            check('%s op%d: menu keeps every existing entry (additive)' % (name, i), set(old) <= set(subs))
            check('%s op%d: menu links every page this proposal creates' % (name, i),
                  set(created_pages) <= set(subs))
            check('%s op%d: no `system` key on menu sections (read-only)' % (name, i),
                  not any('system' in sec for sec in op['payload'].get('sections', [])))
            continue
        if op['kind'] == 'field.create':
            check('%s op%d: field type is a Baserow type name' % (name, i),
                  op['payload'].get('type') in _BASEROW_TYPES)
            continue
        if op['kind'] == 'table.create':
            check('%s op%d: a new table travels alone (its id is not known yet)' % (name, i),
                  len(prop['ops']) == 1)
            continue
        if op['kind'] == 'field_meta.save':
            # T2116: the semantic check above already held the field, its type and
            # each value to the meta schema; here only that it names an EXISTING field.
            check('%s op%d: field_meta.save names a field of the fixture' % (name, i),
                  int(op['target'].get('fieldId')) in _FIX_TYPES.get(int(op['target'].get('tableId')), {}))
            continue
        if op['kind'] in ('page.save', 'page.create'):
            page = op['payload']
            check('%s op%d: pageId matches target' % (name, i), page.get('pageId') == op['target'].get('pageId'))
            errs = validate_page_config(page)
            check('%s op%d: page skeleton valid' % (name, i), errs == [])
            bad = _field_refs_ok(page)
            check('%s op%d: every field exists in its table' % (name, i), not bad)
            for b in bad:
                print('   ' + b)
            if validate_strict:
                res = validate_strict('page', page, _STRICT_CATALOG)
                check('%s op%d: strict builder validation (T2069)' % (name, i), res.get('ok'))
                for e in res.get('errors', []):
                    print('   ' + e)
        elif op['kind'] == 'template.apply':
            tpl = page_templates.load_template(op['target'].get('templateId'))
            check('%s op%d: template exists' % (name, i), tpl is not None)
            if not tpl:
                continue
            mapping = op['payload'].get('mapping', {})
            problems = page_templates.validate_mapping(tpl, mapping, _FIX_TYPES)
            check('%s op%d: mapping fits the template' % (name, i), problems == [])
            for p in problems:
                print('   ' + p)
            cfg = page_templates.render(tpl, mapping)
            cfg['pageId'] = op['payload'].get('pageId')
            # the RENDER is not put through strict validation: a template is server-side
            # content shaped like any designer config (it carries _fieldLabel and the
            # like); the AI authors only the mapping, which validate_mapping just checked
            check('%s op%d: rendered page valid' % (name, i), validate_page_config(cfg) == [])
        else:
            check('%s op%d: kind %s is one the golden set covers' % (name, i, op['kind']), False)

print()
if FAILS:
    print('FAILED %d:' % len(FAILS))
    for f in FAILS:
        print('  - ' + f)
    sys.exit(1)
print('eval suite passed (%d cases, no model involved)'
      % (len(NL_CASES) + len(AUTOM_CASES) + len(GOLDEN['cases'])))
