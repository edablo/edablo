#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_template_entry.cjs -- T1740 / T2294: ONE place applies a
 * template, and the mapping step still reads the API the way it answers.
 *
 * WHERE THE OLD ASSERTIONS WENT. Until T2294 this file guarded two helpers in
 * sidebarDraft.js that decided which menu section a template page lands in
 * (existing section / new section on an empty tenant / never a system section).
 * That decision moved to the SERVER (app_template_apply.add_page_to_menu), so
 * the same three cases are guarded in backend/scripts/test_app_template_apply.py
 * against the function that now makes it. What stays here is what is still true
 * of the browser:
 *
 *  1. THERE IS NO SECOND PICKER. The Sidebar Setup button opens the gallery; it
 *     applies nothing itself. Two places that apply a template drift.
 *  2. THE MAPPING STEP READS THE REAL PAYLOAD SHAPES. Each of these was wrong
 *     once and none failed loudly (an empty dropdown, blank options, a 500
 *     instead of the named 422) -- T1740.
 */
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');
const { stripComments } = require('./lib/freeVars.cjs');
const read = (rel) => stripComments(fs.readFileSync(path.join(SRC, rel), 'utf8'));

let pass = 0, fail = 0;
const ok = (l, c, x) => { c ? pass++ : fail++; console.log((c ? 'PASS' : 'FAIL') + '  ' + l + (c ? '' : '  => ' + String(x).slice(0, 300))); };

console.log('== one place applies a template ==');
{
  ok('the old second picker is gone', !fs.existsSync(path.join(SRC, 'components/TemplatePickerModal.jsx')));
  const btn = read('components/TemplateEntryButton.jsx');
  ok('the Sidebar Setup button opens the gallery', /openTemplateGallery\(\)/.test(btn));
  ok('...after the setup has saved and closed (its menu copy would be stale)',
     /await onBeforeOpen\?\.\(\);\s*openTemplateGallery\(\)/.test(btn), 'order matters: save, then open');
  ok('...and applies nothing itself', !/applyTemplate|setDraft|mintPageId/.test(btn));
  const draft = read('components/sidebarDraft.js');
  ok('the client no longer decides where a template page lands',
     !/templatePageTarget|addTemplatePageIn/.test(draft));
  const start = read('components/StartScreen.jsx');
  ok('the Start screen opens the same gallery', /openTemplateGallery/.test(start) && !/open-template-picker/.test(start));
  const api = read('api/system.js');
  ok('page-template apply asks the server to add the menu entry',
     /applyTemplate = \(templateId, mapping, lang\)[\s\S]{0,160}addToMenu: true/.test(api));
  const layout = read('components/Layout.jsx');
  ok('the gallery is mounted once, in the shell', (layout.match(/<TemplateGallery \/>/g) || []).length === 1);
  const gal = read('components/templates/TemplateGallery.jsx');
  const body = read('components/templates/TemplateGalleryBody.jsx');
  ok('the gallery renders nothing for a non-designer', /const allowed = canDesign\(user\)/.test(gal) && /if \(!allowed \|\| !open\) return null/.test(gal));
  ok('the window loads on first open, not with every page', /lazyWithReload\(\(\) => import\('\.\/TemplateGalleryBody'\)/.test(gal));
  ok('Escape goes through the shared stack', /useEscapeKey\(onClose\)/.test(body) && !/addEventListener\('keydown'/.test(body));
}

console.log('\n== the mapping step reads the payloads as the API answers them ==');
{
  const pick = read('components/templates/TemplateMappingForm.jsx');
  ok('"still asking" is a state of its own', /useState\(null\)/.test(pick));
  ok('a failed lookup also ends the spinner', /catch\(\(\) => \{ if \(live\) setTables\(\[\]\); \}\)/.test(pick));
  ok('the table list is read as r.tables, not the raw envelope',
     /getBrTables\(\)\.then\(r => \{ if \(live\) setTables\(r\?\.tables \|\| \[\]\); \}\)/.test(pick),
     'r.list || r yields {tables:[...]}, and tables.map is not a function');
  ok('the field list is read as r.fields', /setFields\(f => \(\{ \.\.\.f, \[tableId\]: \(r\?\.fields \|\| \[\]\) \}\)\)/.test(pick));
  ok('options are labelled from `title`, the key the endpoint answers with',
     /value=\{tb\.id\}>\{tb\.title\}/.test(pick) && /value=\{f\.id\}>\{f\.title\}/.test(pick),
     'reading .name drew a list of BLANK options -- looks broken, not empty');
  ok('the field id is sent bare, as the server reads it',
     /String\(fieldId \|\| ''\)\.replace\(\/\^field_\/, ''\)/.test(pick),
     'router_templates does int(fid); "field_15459" raises, and a 500 replaces the named 422');
  ok('the type filter translates model -> uidt instead of comparing across vocabularies',
     /\.map\(modelTypeToUidt\)/.test(pick),
     "'singleselectfield' never equals 'SingleSelect', so every requirement read as unsatisfiable");
  ok('a requirement that accepts several types offers all of them (T1762)', /r\.fieldTypeAnyOf \|\|/.test(pick));
  ok("the server's refusal is rendered verbatim", /e\?\.detail\?\.problems/.test(pick) && /problems\.map/.test(pick));
}

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
