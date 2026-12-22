#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T1746 -- the "Send email (EDABLO)" action is built in TWO languages and they
must agree exactly.

Python (router_automations) builds the node when it is created; JavaScript
(editorSerde) re-reads it every time the editor opens and re-composes it on
every save. If the marker strings drift by one character the editor simply stops
recognising the node -- it falls back to the raw HTTP card, which is the DESIGNED
behaviour for a hand-edited node and therefore looks deliberate. Nothing errors.
That is the failure this file exists to catch, and it is the same shape as the
T1758 parity gate: two halves of one rule, each correct on its own.

It also pins the two credential hazards, because both are invisible until a
workflow actually runs:
  · the composed body must pass every authored part through to_json(), or one
    apostrophe in a customer name produces malformed JSON at run time;
  · draftToService must fall back to the NODE's url/headers, or the generate-spec
    path saves a mail step whose key has been erased.
"""
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

# Imported from the module that OWNS the wire format (T1746 moved them there);
# router_automations re-exports them, and importing from the owner is what keeps
# this guard pointed at the definition rather than at a re-export that could
# quietly start pointing somewhere else.
from backend.router_automation_email import (compose_email_body,   # noqa: E402
                                             parse_email_body, EDABLO_EMAIL_TYPE)

PASS, FAIL = 0, []


def check(label, cond, extra=None):
    global PASS
    if cond:
        PASS += 1
    else:
        FAIL.append(label + (f'  [{extra}]' if extra is not None else ''))


auto_pre_late = open(os.path.join(ROOT, 'backend', 'router_automations.py'), encoding='utf-8').read()
auto_pre = auto_pre_late
keys_src_early = open(os.path.join(ROOT, 'backend', 'router_automation_keys.py'), encoding='utf-8').read()
SERDE = os.path.join(ROOT, 'frontend', 'src', 'components', 'automations', 'editorSerde.js')
serde_src = open(SERDE, encoding='utf-8').read()

CASES = [
    ("get('previous_node.1.field_2')", "'New order'", "'Thanks'", False),
    ("''", "''", "''", False),
    ("concat('a','b')", "get('previous_node.9.field_1')", "'x'", True),
    # An apostrophe in the AUTHORED literal: doubled by the formula quoting rules
    # upstream, but it must survive composition and parse back unchanged.
    ("'O''Brien@example.com'", "'It''s ready'", "'done'", False),
]

# ── the two composers agree, character for character ─────────────────────────
js = """
const src = require('fs').readFileSync(process.argv[1], 'utf8');
const start = src.indexOf('export const EMAIL_URL_MARK');
const end = src.indexOf('function nodeKind');
eval(src.slice(start, end).replace(/export /g, ''));
const cases = JSON.parse(process.argv[2]);
console.log(JSON.stringify(cases.map(c => {
  const composed = composeEmailBody(c[0], c[1], c[2], c[3]);
  return [composed, parseEmailBody(composed)];
})));
"""
import json                                                                     # noqa: E402
out = subprocess.run([ 'node', '-e', js, SERDE, json.dumps(CASES) ],
                     capture_output=True, text=True, cwd=ROOT)
check('the JS half runs at all', out.returncode == 0, out.stderr[:300])
js_results = json.loads(out.stdout) if out.returncode == 0 else []

for i, c in enumerate(CASES):
    py = compose_email_body(*c)
    check(f'case {i}: Python and JS compose the SAME body_content',
          js_results and js_results[i][0] == py,
          (py, js_results[i][0] if js_results else None))
    back = parse_email_body(py)
    check(f'case {i}: Python parses its own output back',
          back == {"to": c[0], "subject": c[1], "body": c[2], "html": c[3]}, back)
    check(f'case {i}: JS parses the SAME body into the same parts',
          js_results and js_results[i][1] == {"to": c[0], "subject": c[1],
                                              "body": c[2], "html": c[3]},
          js_results[i][1] if js_results else None)

# ── every authored part is escaped ───────────────────────────────────────────
body = compose_email_body("A", "B", "C", False)
check('⚠ all three authored parts go through to_json()', body.count('to_json(') == 3, body)
check('the composed value is valid JSON in shape (keys present, in order)',
      re.search(r'\{"to":.*"subject":.*"body":.*"html":', body) is not None, body)

# ── a node we did not write is NOT claimed ───────────────────────────────────
for hostile, why in ((("concat('x')"), 'a hand-written body'),
                     ('', 'an empty body'),
                     (compose_email_body("A", "B", "C", False)[:-5], 'a truncated body')):
    check(f'{why} is refused by the parser (-> the plain HTTP card, not a rewrite)',
          parse_email_body(hostile) is None, hostile[:60])

# ── the credential must survive a save ───────────────────────────────────────
check('⚠ draftToService falls back to the NODE url/headers when the draft has none '
      '(else the generate-spec path erases the key)',
      "url: draft.url ?? node?.service?.url" in serde_src and
      "headers: draft.headers ?? node?.service?.headers" in serde_src)
check('the edablomail reader carries url + headers through untouched',
      re.search(r"kind: 'edablomail',[\s\S]{0,400}url: svc\.url, headers: svc\.headers", serde_src)
      is not None)

# ── a mint that cannot be attached is given back ─────────────────────────────
# The key is minted before the node can carry it, so a failed PATCH strands a
# live credential. Not hypothetical: the polymorphic-type 500 fixed in this same
# ticket left exactly one such orphan, still active afterwards.
_mat_full = auto_pre_late[auto_pre_late.index('def _materialize_email_node'):
                          auto_pre_late.index('@router.post("/{wf_id}/nodes")')]
check('⚠ a failed materialisation revokes the key it just minted',
      'revoke_key_by_value(key, tenant_id)' in _mat_full)
check('...and still re-raises, so the caller is not told it worked',
      'raise' in _mat_full.split('revoke_key_by_value(key, tenant_id)')[1][:300])

# ── a deleted mail step takes its credential with it ─────────────────────────
# The step carries its own key in its config; deleting it without revoking would
# leave a live credential nothing points at -- the state T1743 spent a migration
# getting out of. T2448: the key is READ before the delete (afterwards the config is
# gone) but REVOKED after it succeeded -- a failed delete must not leave live mail
# steps answering 401.
_del = auto_pre[auto_pre.index('def delete_node('):auto_pre.index('def delete_node(') + 1800]
check('⚠ deleting a node revokes its mail key', '_revoke_collected(' in _del)
check('...the key is read before the delete', _del.index('_collect_email_keys(') < _del.index('"DELETE")'))
check('...and revoked only after the delete', _del.index('"DELETE")') < _del.index('_revoke_collected('))
check('the revoke is tenant-scoped, so a guessed value cannot revoke elsewhere',
      'AND tenant_id=%s' in keys_src_early)

# ── the service Baserow is asked to build must name its own type ─────────────
# Measured: omitting it gives HTTP 500 "Unable to determine the `type` of the
# polymorphic data", from Baserow, not a validation error we could read.
auto_src = open(os.path.join(ROOT, 'backend', 'router_automations.py'), encoding='utf-8').read()
_mat = auto_src[auto_src.index('def _materialize_email_node'):]
check('⚠ the materialised service declares type=http_request',
      '"type": "http_request",' in _mat[:1600])

# ── the schema a caller depends on is ensured where it is USED ───────────────
# Measured on beta: mint_key did not call _ensure_table(), because the only
# caller before T1746 happened to call it first. The first mail step on a fresh
# process then died with `column "scope" does not exist`. A migration that runs
# only when somebody takes the other door is not a migration.
keys_src = open(os.path.join(ROOT, 'backend', 'router_automation_keys.py'), encoding='utf-8').read()
_mint = keys_src[keys_src.index('def mint_key'):keys_src.index('@router.post("/api/automation-keys")')]
check('⚠ mint_key ensures the schema itself, not via whoever calls it',
      '_ensure_table()' in _mint)

# ── the two sides name the same things ───────────────────────────────────────
check('the panel action type matches on both sides',
      EDABLO_EMAIL_TYPE == 'edablo_email' and "'edablo_email'" in
      open(os.path.join(ROOT, 'frontend', 'src', 'components', 'automations',
                        'StepCards.jsx'), encoding='utf-8').read())
check('the URL marker the editor recognises matches the route the backend writes',
      "EMAIL_URL_MARK = '/api/automations/email'" in serde_src and
      '"/api/automations/email"' in open(os.path.join(ROOT, 'backend',
          'router_automation_email.py'), encoding='utf-8').read())

print(f'{PASS} passed, {len(FAIL)} failed')
for f in FAIL:
    print('FAIL: ' + f)
sys.exit(1 if FAIL else 0)
