// SPDX-License-Identifier: AGPL-3.0-or-later
// test_ui_wording.cjs — T1468
//
// Seven small things found in one pass. Each on its own is a detail; together
// they are the difference between a panel that is finished and one that is
// nearly finished. What they share is a single shape: THE SCREEN SPEAKS OUR
// LANGUAGE INSTEAD OF THE READER'S — an operator key where a sentence belongs,
// an escape that never was one, an infrastructure word in a message written for
// a tenant's user, a storage id where a field name belongs.
//
// A wording test is worth writing only if it pins the RULE rather than the
// string. Each block below names what must not come back, not what the sentence
// currently reads.
//
// Run: node frontend/scripts/test_ui_wording.cjs
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');
const rd = (p) => fs.readFileSync(path.join(SRC, p), 'utf8');

let pass = 0; const fails = [];
const ok = (c, w) => { if (c) pass++; else fails.push(w); };

// ── 1. the alert board says the comparison, not its storage key
const alert = rd('widgets/AlertBoard/index.jsx');
ok(/import \{ fires, OPS \} from '\.\/alertModel'/.test(alert), 'AlertBoard reads the operator labels from alertModel, not a second copy');
ok(/const opLabel =/.test(alert), 'AlertBoard maps the stored key to its sentence form');
ok(!/'Threshold ' \+ \(r\.op/.test(alert), "the raw key is gone from the rule line ('Threshold gt 0')");
// T1447: the rule line now goes through opText(), which asks t() for the operator
// and hands opLabel's English SENTENCE to it as the defaultValue. The invariant this
// assertion defends is unchanged -- the line renders a sentence, never the stored key
// -- so it checks the CHAIN rather than the one call it used to name. Anchoring on a
// literal call would have made a correct translation look like a regression.
ok(/opText\(t, r\.op\)/.test(alert), 'the rule line resolves the operator, not the raw key');
ok(/const opText = \(t, op\) =>[\s\S]{0,200}opLabel\(op\)/.test(alert),
   'and it still falls back to the sentence alertModel carries, never to the key');
// The labels have to exist on the other side, or opLabel silently falls back to
// the key it was meant to replace.
const model = rd('widgets/AlertBoard/alertModel.js');
for (const k of ['gt', 'gte', 'lt', 'lte', 'eq', 'ne']) {
  ok(new RegExp(`value: '${k}', label: '[^']+'`).test(model), `alertModel still carries a sentence for '${k}'`);
}

// ── 2. refresh is an action, dressed as one
ok(!/>refresh</.test(alert), 'the lowercase text link is gone');
// T1447: the name is translated, so it is no longer a literal in this file. What
// must hold is that the icon button HAS an accessible name and a tooltip at all.
ok(/RefreshCw/.test(alert) && /aria-label=\{?[^}\n]*t\('alertBoard\.recheck'\)/.test(alert)
   && /title=\{?[^}\n]*t\('alertBoard\.recheck'\)/.test(alert),
   'it is an icon button with an accessible name');
ok(/data-alert-checked/.test(alert), 'and it says when the board last checked');

// ── 3. a backslash in JSX text is not an escape
const matrix = rd('widgets/Matrix/index.jsx');
ok(!/\{rowF\.title\} \\\\ \{colF\.title\}/.test(matrix), 'the two literal backslashes are gone from the Matrix header');
ok(/\{rowF\.title\} × \{colF\.title\}/.test(matrix), 'the axes are joined by a crossing sign');

// ── 4. one heading per section
const ldf = rd('components/widgetConfig/LinkedDimensionFilter.jsx');
ok(/toolbarLabel=""/.test(ldf), 'the inner filter no longer prints a second uppercase heading');
// ...but the toolbar itself stays: hiding it would take copy / paste / clear with it.
// Read the CODE, not the prose: the comment beside this line explains why the
// toolbar stays and names `showToolbar={false}` while doing so. The first draft
// of this assertion matched its own explanation and reported the fix as missing.
const codeOnly = (src) => src.replace(/\/\*[\s\S]*?\*\//g, '').replace(/^\s*\/\/.*$/gm, '');
ok(!/showToolbar=\{false\}/.test(codeOnly(ldf)), 'the copy / paste / clear buttons are NOT hidden along with the duplicate word');

// ── 5. the beta notice speaks to whoever is reading it
const notice = rd('components/BetaWidgetNotice.jsx');
ok(!/is not available on this channel yet/.test(notice), '"this channel" is gone from the reader-facing sentence');
ok(/still being tested and is not available here yet/.test(notice), 'the reader is told what is true for them');
ok(/canDesign\(user\)/.test(notice), 'and the designer, who can act on it, gets the word that names the mechanism');

// ── 6. the designer is told when a beta view fell back
const router = rd('widgets/ViewRouter.jsx');
ok(/const betaFellBack = activeView !== currentView/.test(router),
   'the fallback notice is bound to the fallback HAVING HAPPENED');
// `!onBetaChannel` is also true while the channel is unknown (null !== 'beta'),
// and T1434 deliberately says nothing in that state. Binding to the fallback
// keeps that true no matter how the blocks are ordered later.
ok(!/betaFellBack = !onBetaChannel/.test(router), 'not to `!onBetaChannel`, which is also true while the channel is unknown');
ok(/canDesign\(user\)/.test(router), 'and only for someone who can change the default view');
ok(/_chan == null && isBetaViewType\(currentView\.type\)\) return/.test(router), "T1434's unknown-channel hold is untouched");

// ── 7. the health panel names a field, not a storage key
const health = rd('components/HealthPill.jsx');
ok(/a deleted field \(id \$\{m\[1\]\}\)/.test(health), 'a storage key is rewritten as words, keeping the id');
ok(/data-health-hint/.test(health), 'and the panel says its rows are clickable, instead of hiding it in a title attribute');

// ── 8. a wizard step stops stacking three titles
const wizard = rd('widgets/Wizard/index.jsx');
const form = rd('components/RecordFormModal.jsx');
const canvas = rd('components/SectionedCanvas.jsx');
const header = rd('widgets/SectionHeader/index.jsx');
ok(/hideTitleBar=\{hasHeader\}/.test(wizard), 'the wizard tells the form when it is already showing a title');
ok(/hideTitleBar && !designMode && !canRename/.test(form),
   'the form drops its bar only when the bar would carry nothing else (rename and Edit/Preview keep it)');
ok(/collapsible=\{!wizard\}/.test(form), 'a wizard step is not collapsible');
ok(/collapsible = true/.test(canvas), 'SectionedCanvas takes the flag and defaults to today\'s behaviour');
ok(/onToggle=\{collapsible \? /.test(canvas), 'and passes no toggle when it is off');
ok(/\{onToggle && \(/.test(header), 'SectionHeader draws no chevron without a toggle -- the control goes with the action');

console.log(fails.length ? `FAIL ${fails.length}/${pass + fails.length}` : `PASS ${pass}/${pass}`);
for (const f of fails) console.log('  ✗ ' + f);
process.exit(fails.length ? 1 : 0);
