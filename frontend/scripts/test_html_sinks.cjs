// SPDX-License-Identifier: AGPL-3.0-or-later
// T2413: every dangerouslySetInnerHTML / innerHTML assignment in frontend/src is a
// REVIEWED one. A new sink fails here until someone writes down why its input is
// safe (static, escaped, or through an explicit DOMPurify allow-list). Also checks
// the protocol guard (utils/safeUrl.js) and that htmlToInlineMd parses inertly.
// Run: node frontend/scripts/test_html_sinks.cjs
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');

// file -> why it is safe. Counts are the number of sink lines in the file.
const REVIEWED = {
  'help/HelpArticleModal.jsx': [1, 'html from helpMarkdown.manualToHtml (marked + DOMPurify allow-list)'],
  'components/FieldDisplay.jsx': [1, 'mdToHtml of RichTextCell (DOMPurify allow-list)'],
  'components/RichTextCell.jsx': [2, 'html from mdToHtml (DOMPurify allow-list, _DP)'],
  'components/HelpPanel.jsx': [1, 'helpMarkdown.mdToHtml'],
  'components/FormulaEditor.jsx': [1, 'text passed through escapeHtml before any span is added'],
  'components/AiInstructionEditor.jsx': [1, 'text passed through escapeHtml before any span is added'],
  'components/InlineMd.jsx': [1, 'inlineMdToHtml: marked inline + DOMPurify, 8 tags'],
  'components/assistant/AssistantMessages.jsx': [1, 'helpMarkdown.mdToHtml'],
  'components/BacklogPanel.jsx': [2, 'renderMd -> helpMarkdown.mdToHtml'],
  'components/IconPicker/SvgIcon.jsx': [1, 'DOMPurify svg profile'],
};
// innerHTML assignments: editors write sanitised markdown-derived html, or clear.
const INNER_OK = {
  'utils/inlineMd.js': 'stripInlineMd/htmlToInlineMd use an inert DOMParser; the editor path writes inlineMdToHtml',
  'components/RichTextCell.jsx': 'inert document (decodeHtmlEntities, sanitizePastedHtml)',
  'components/RichTextEditor.jsx': 'writes mdToHtml output; reads innerHTML back',
  'components/InlineMdInput.jsx': 'writes inlineMdToHtml output',
  'widgets/CadViewer/StepView.jsx': 'numbers only (fmtMm/fmtNum)',
  'widgets/recordWidgets/CommentsWidget.jsx': 'reads the editor html / clears it',
};

function walk(d, out = []) {
  for (const n of fs.readdirSync(d)) {
    const p = path.join(d, n);
    if (fs.statSync(p).isDirectory()) walk(p, out);
    else if (/\.(js|jsx)$/.test(n)) out.push(p);
  }
  return out;
}
let fails = 0;
const bad = (m) => { fails++; console.log('FAIL', m); };
const ok = (m) => console.log('  ok  ', m);

const seenSink = {};
for (const f of walk(SRC)) {
  const rel = path.relative(SRC, f);
  const lines = fs.readFileSync(f, 'utf8').split('\n');
  lines.forEach((l) => {
    if (/^\s*(\/\/|\*)/.test(l)) return;
    if (/dangerouslySetInnerHTML=/.test(l)) seenSink[rel] = (seenSink[rel] || 0) + 1;
    if (/\.(innerHTML|outerHTML)\s*=[^=]|insertAdjacentHTML|document\.write\(/.test(l) && !INNER_OK[rel]) bad('unreviewed innerHTML write in ' + rel);
  });
}
for (const [rel, n] of Object.entries(seenSink)) {
  const r = REVIEWED[rel];
  if (!r) bad('unreviewed dangerouslySetInnerHTML in ' + rel);
  else if (n > r[0]) bad(rel + ' has ' + n + ' sinks, reviewed ' + r[0]);
  else ok(rel + ' (' + r[1] + ')');
}

// safeUrl
const src = fs.readFileSync(path.join(SRC, 'utils/safeUrl.js'), 'utf8').replace(/export /g, '');
const { safeHttpUrl, safeHref, hrefRefusal } = new Function(src + '; return { safeHttpUrl, safeHref, hrefRefusal };')();
const eq = (n, a, b) => (a === b ? ok(n) : bad(n + ': ' + JSON.stringify(a) + ' != ' + JSON.stringify(b)));
eq('https passes', safeHttpUrl(' https://a.pl/x '), 'https://a.pl/x');
eq('javascript: refused', safeHttpUrl('javascript:alert(1)'), '');
eq('JaVaScRiPt: refused', safeHref('JaVaScRiPt:alert(1)'), '');
eq('data: refused', safeHref('data:text/html,<script>'), '');
// T2448: anchors and relative paths of our own panel keep working; script never does
eq('#anchor stays', safeHref('#section-2'), '#section-2');
eq('?query stays', safeHref('?tab=2'), '?tab=2');
eq('./relative stays', safeHref('./x/1'), './x/1');
eq('../relative stays', safeHref('../x'), '../x');
eq('#javascript: is only an anchor name, but a colon before it is refused', safeHref('?x=javascript:1'), '?x=javascript:1');
eq('.\\ backslash refused', safeHref('.\\evil'), '');
eq('www is normalised', safeHref('www.firma.pl'), 'https://www.firma.pl');
eq('refusal says why', hrefRefusal('javascript:alert(1)').length > 20, true);
eq('refusal silent for a good link', hrefRefusal('https://a.pl') + hrefRefusal('#a') + hrefRefusal(''), '');
eq('vbscript: refused', safeHref('vbscript:x'), '');
eq('protocol-relative refused', safeHref('//evil.com'), '');
eq('backslash host refused', safeHref('/\\evil.com'), '');
eq('site path passes', safeHref('/panel/page-1'), '/panel/page-1');
eq('non-string refused', safeHref(null), '');
eq('bare "https://" refused', safeHttpUrl('https://'), '');
// T2448
eq('mailto stays', safeHref('mailto:a@example.org'), 'mailto:a@example.org');
eq('tel stays', safeHref('tel:+48 123 456'), 'tel:+48 123 456');
eq('MAILTO capitals', safeHref('MAILTO:a@example.org'), 'MAILTO:a@example.org');
eq('www gets https', safeHref('www.firma.pl'), 'https://www.firma.pl');
eq('host/path gets https', safeHref('firma.pl/x?y=1'), 'https://firma.pl/x?y=1');
eq('host:port gets https', safeHref('firma.pl:8080/x'), 'https://firma.pl:8080/x');
eq('java\\tscript refused', safeHref('java\tscript:alert(1)'), '');
eq('spaces in scheme refused', safeHref(' j a v a script:alert(1)'), '');
eq('newline in scheme refused', safeHref('java\nscript:alert(1)'), '');
eq('entity colon refused', safeHref('javascript&colon;alert(1)'), '');
eq('numeric entity refused', safeHref('javascript&#58;alert(1)'), '');
eq('hex entity tab refused', safeHref('java&#x09;script:alert(1)'), '');
eq('DATA capitals refused', safeHref('DATA:text/html,x'), '');
eq('file: refused', safeHref('file:///etc/passwd'), '');
eq('plain word is text', safeHref('hello'), '');
eq('text with spaces is text', safeHref('see www.a.pl now'), '');
eq('empty mailto refused', safeHref('mailto:'), '');

// inert parse in htmlToInlineMd
const im = fs.readFileSync(path.join(SRC, 'utils/inlineMd.js'), 'utf8');
if (/createElement\('div'\);\s*\n\s*root\.innerHTML/.test(im)) bad('htmlToInlineMd parses into a live div again');
else ok('htmlToInlineMd does not assign innerHTML in the page document');
if (!/new DOMParser\(\)\.parseFromString\(String\(html\)/.test(im)) bad('htmlToInlineMd lost the DOMParser');

console.log(fails ? '\n' + fails + ' FAILED' : '\nall ok');
process.exit(fails ? 1 : 0);
