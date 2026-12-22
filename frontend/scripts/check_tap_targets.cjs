#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * check_tap_targets.cjs (T1551) -- the 40 px touch rule, enforced at commit
 * time instead of counted by hand at audit time.
 *
 * The rule itself is T711 and it is already implemented, once, in CSS: an
 * element marked `data-toolbar` (or `data-tap`) gets a touch-sized hit area on
 * a finger device. What has never existed is anything that makes a NEW widget
 * carry the marker. So every audit re-counts the misses by eye -- seven places
 * this time, sixteen the time before -- and the number goes down only for as
 * long as someone is looking.
 *
 * WHAT IS CHECKED (widgets/** and, since T2148, components/**: the assistant panel
 * shipped 20-30 px controls with no marker because the scan stopped at widgets/). An element that is CLICKABLE
 * (<button>, or an onClick/onPointerDown/onMouseDown handler, or
 * role="button") and carries a height class BELOW 40 px (Tailwind h-1..h-9,
 * or an arbitrary h-[Npx] with N < 40) must be reachable by a finger: either
 * it has `data-tap` itself, or an ANCESTOR carries `data-toolbar` (which is
 * how a toolbar covers its own buttons), or it is marked `tap-ok:` with a
 * reason on the line above.
 *
 * A toolbar that forgot `data-toolbar` surfaces as its BUTTONS being
 * unreachable, which is both true and the place the fix goes.
 *
 * SECOND RULE, because the first one has a blind spot that a control run found
 * rather than a reading: strip `data-toolbar` off ListView's bar and NOTHING
 * goes red, because that bar holds <WidgetActionButtons>, a component -- the
 * small buttons are inside it, not inline, so no element under the bar carries
 * a height class this scan can see. A gate that only catches inline buttons
 * would let every component-built toolbar lose its marker in silence. So: a
 * BAR (a flex row with items-center and a border-b/border-t, i.e. the shape
 * every toolbar in this tree has) that holds controls -- a clickable
 * descendant, or a child component whose name contains Button, Toolbar,
 * Actions, Nav, Tabs or Menu -- must carry `data-toolbar`.
 *
 * The measurement in mobile_measure.cjs stays the final proof -- it renders the
 * page and measures real boxes, which no static reading can replace. This gate
 * exists to make that measurement stop finding NEW things.
 *
 * Usage: check_tap_targets.cjs [--root <abs>] [files...]
 *   No files -> widgets and components. Always says which root it used and how
 *   many files it read: a gate that checked nothing must not read as a pass.
 * Exit: 0 ok, 1 violations, 2 setup problem.
 */
const fs = require('fs');
const path = require('path');

let ROOT = process.cwd();
const files = [];
for (let i = 2; i < process.argv.length; i++) {
  const a = process.argv[i];
  if (a === '--root') { ROOT = path.resolve(process.argv[++i] || '.'); continue; }
  files.push(a);
}
const FRONT = path.join(ROOT, 'frontend');
const SCAN_DIRS = [path.join(FRONT, 'src', 'widgets'), path.join(FRONT, 'src', 'components')];
const BASELINE = path.join(ROOT, 'backend', 'scripts', 'tap_targets_baseline.txt');

let parser;
try { parser = require(path.join(FRONT, 'node_modules', '@babel', 'parser')); }
catch (e) { console.error('check_tap_targets: @babel/parser not installed in frontend/ (%s)', e.message); process.exit(2); }

function walkDir(dir, out) {
  for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
    const p = path.join(dir, e.name);
    if (e.isDirectory()) walkDir(p, out);
    else if (/\.jsx?$/.test(e.name)) out.push(p);
  }
  return out;
}

const targets = files.length
  ? files.map(f => path.resolve(f)).filter(f => SCAN_DIRS.some(d => f.startsWith(d + path.sep)) && /\.jsx?$/.test(f))
  : SCAN_DIRS.flatMap(d => (fs.existsSync(d) ? walkDir(d, []) : []));

if (!targets.length) {
  console.log('check_tap_targets: nothing checked -- no files in %s', SCAN_DIRS.join(', '));
  process.exit(files.length ? 0 : 2);   // no-args with an empty tree is a setup problem
}

// Tailwind h-N is N*4 px, so anything under h-10 is under 40 px. The lookahead
// matters: `h-1/2` is HALF THE PARENT, not 4 px, and a bare \b after the digit
// happily matched it (measured on RouteMap's map pane, which is not a control
// at all). `h-1.5` is 6 px and does count, so the fractional step is matched
// explicitly rather than excluded with the ratios.
const SMALL_CLASS = /\bh-([1-9](?:\.5)?)(?![\d./])/;
const SMALL_ARBITRARY = /\bh-\[(\d+)px\]/;
const CLICK_PROPS = new Set(['onClick', 'onPointerDown', 'onMouseDown']);
// T1461: a text field is a target a finger has to hit, and it sat OUTSIDE this
// scan's idea of "clickable" -- which is exactly how the Scanner's "type a code"
// input and the Tree's search kept h-7 (28 px) beside 40 px buttons in their own
// toolbars, measured on beta at 181x28 and 140x28. The blind spot was the same
// shape as the component one described above: true, and invisible to the rule.
// checkbox/radio/range/file/hidden are excluded for the reason the CSS rule
// excludes them -- for those the box IS the appearance, not the hit area.
const NON_TEXT_INPUT = new Set(['checkbox', 'radio', 'range', 'file', 'hidden']);
const BAR_SHAPE = /items-center/;
const BAR_EDGE = /\bborder-[bt]\b/;
const CONTROL_COMPONENT = /(Button|Toolbar|Actions|Nav|Tabs|Menu)/;

function attrs(node) {
  const out = {};
  for (const a of node.openingElement.attributes) {
    if (a.type !== 'JSXAttribute' || !a.name || typeof a.name.name !== 'string') continue;
    let v = '';
    if (a.value && a.value.type === 'StringLiteral') v = a.value.value;
    else if (a.value && a.value.type === 'JSXExpressionContainer') v = src.slice(a.value.start, a.value.end);
    out[a.name.name] = v;
  }
  return out;
}

function tagName(node) {
  const n = node.openingElement.name;
  return n.type === 'JSXIdentifier' ? n.name : '';
}

// T1491: a height can now arrive through a HELPER instead of a literal class.
// `btnCls()` (components/fieldDensity.js) composes the ghost button from the
// DENSITY map, whose `inline` row is h-7 -- so nine buttons that this gate used
// to count stopped being visible to it the moment they were de-duplicated. The
// buttons did not grow; the SPELLING changed. A gate that answers "found 0"
// there invites exactly the wrong fix: lowering the baseline, which records a
// repayment that never happened.
const DENSITY_HELPER = /\bbtnCls\(\s*(?:'(\w+)'|"(\w+)")?/;
const DENSITY_HEIGHT = { inline: 'h-7', form: 'h-9' };

function smallHeight(cls) {
  const m = SMALL_CLASS.exec(cls);
  if (m) return `h-${m[1]}`;
  const a = SMALL_ARBITRARY.exec(cls);
  if (a && Number(a[1]) < 40) return `h-[${a[1]}px]`;
  const d = DENSITY_HELPER.exec(cls);
  if (d) return DENSITY_HEIGHT[d[1] || d[2] || 'inline'] || null;
  return null;
}

// T1461: THIRD RULE -- the two triggers must say the same thing.
// DOCS_mobile states the touch rules live under BOTH `(pointer: coarse)` and
// `html[data-pointer="touch"]` (the media query for the honest device, the
// attribute for Chrome's "Desktop site", where the query lies). Nothing checked
// it, and a selector added to one block only is invisible: it works on every
// device you happen to test on and fails on the other kind. Found exactly that
// while adding the input rule -- `[data-section-nav] > div > button` had its
// min-width under the media query and no twin -- so the check comes with the
// bug it was written for already fixed.
const CSS_FILE = path.join(ROOT, 'frontend', 'src', 'index.css');
const COARSE_AT = '@media (hover: none), (pointer: coarse) {';

function triggerParityGaps() {
  let css;
  try { css = fs.readFileSync(CSS_FILE, 'utf8'); }
  catch { return ['index.css could not be read -- the parity rule checked NOTHING']; }
  const gaps = [];
  for (let at = css.indexOf(COARSE_AT); at >= 0; at = css.indexOf(COARSE_AT, at + 1)) {
    let i = css.indexOf('{', at), depth = 0, j = i;
    for (; j < css.length; j++) {
      depth += (css[j] === '{') - (css[j] === '}');
      if (depth === 0) break;
    }
    const block = css.slice(i + 1, j).replace(/\/\*[\s\S]*?\*\//g, '');
    for (const rule of block.matchAll(/([^{}]+)\{[^{}]*\}/g)) {
      for (const sel of rule[1].split(',').map(x => x.trim()).filter(Boolean)) {
        if (!css.includes(`html[data-pointer="touch"] ${sel}`)) gaps.push(sel);
      }
    }
  }
  return gaps;
}

let src = '';
const violations = [];
let read = 0;

for (const file of targets) {
  src = fs.readFileSync(file, 'utf8');
  let ast;
  try {
    ast = parser.parse(src, { sourceType: 'module', plugins: ['jsx'], errorRecovery: true });
  } catch (e) {
    console.error('check_tap_targets: cannot parse %s -- %s', path.relative(ROOT, file), e.message);
    process.exit(2);
  }
  read++;
  const lines = src.split('\n');
  const stack = [];

  (function visit(node) {
    if (!node || typeof node !== 'object') return;
    const isEl = node.type === 'JSXElement';
    if (isEl) {
      const a = attrs(node);
      stack.push(a);
      const cls = a.className || a.class || '';
      const small = smallHeight(cls);
      const tag = tagName(node);
      const typedInput = tag === 'input'
        && !NON_TEXT_INPUT.has(String(a.type ?? 'text').replace(/[{}"'\s]/g, ''));
      const clickable = tag === 'button'
        || Object.keys(a).some(k => CLICK_PROPS.has(k))
        || a.role === 'button'
        || typedInput || tag === 'textarea' || tag === 'select';
      // A bar that holds controls must be marked, whether the controls are
      // inline or come from a component.
      if (!('data-toolbar' in a) && BAR_SHAPE.test(cls) && BAR_EDGE.test(cls)
          && !stack.slice(0, -1).some(p => 'data-toolbar' in p)) {
        let holds = false;
        (function scan(n) {
          if (holds || !n || typeof n !== 'object') return;
          if (n.type === 'JSXElement' && n !== node) {
            const t = tagName(n);
            const ca = attrs(n);
            if (t === 'button' || ca.role === 'button'
                || Object.keys(ca).some(k => CLICK_PROPS.has(k))
                || CONTROL_COMPONENT.test(t)) { holds = true; return; }
          }
          for (const k of Object.keys(n)) {
            if (k === 'loc' || k === 'start' || k === 'end') continue;
            const v = n[k];
            if (Array.isArray(v)) v.forEach(scan);
            else if (v && typeof v === 'object' && typeof v.type === 'string') scan(v);
          }
        })(node);
        const ln = node.loc.start.line;
        const near = (lines[ln - 2] || '') + (lines[ln - 1] || '');
        if (holds && !/tap-ok:/.test(near)) {
          violations.push({
            file: path.relative(ROOT, file), line: ln,
            tag: tagName(node) || '<component>', cls: 'toolbar',
          });
        }
      }

      if (small && clickable) {
        const inToolbar = stack.some(s => 'data-toolbar' in s);
        const marked = 'data-tap' in a;
        const line = node.loc.start.line;
        const above = (lines[line - 2] || '') + (lines[line - 1] || '');
        if (!inToolbar && !marked && !/tap-ok:/.test(above)) {
          violations.push({
            file: path.relative(ROOT, file), line,
            tag: tagName(node) || '<component>', cls: small,
          });
        }
      }
    }
    for (const k of Object.keys(node)) {
      if (k === 'loc' || k === 'start' || k === 'end') continue;
      const v = node[k];
      if (Array.isArray(v)) v.forEach(visit);
      else if (v && typeof v === 'object' && typeof v.type === 'string') visit(v);
    }
    if (isEl) stack.pop();
  })(ast.program);
}

// baseline lines are `file|tag|class  <count>`; a line without a count means 1.
const baseline = new Map();
if (fs.existsSync(BASELINE)) {
  for (const raw of fs.readFileSync(BASELINE, 'utf8').split('\n')) {
    const line = raw.split('#')[0].trim();
    if (!line) continue;
    const m = /^(.*?)\s+(\d+)$/.exec(line);
    if (m) baseline.set(m[1].trim(), Number(m[2]));
    else baseline.set(line, 1);
  }
}

// Keyed by file + tag + height class, NOT by line: a violation must not become
// invisible because somebody added an import above it. But a key alone is too
// coarse -- SignatureWidget has three h-7 buttons under ONE key, so a fourth
// would inherit the exemption and never be seen. The baseline therefore carries
// a COUNT and the gate fails when the live count EXCEEDS it: the debt is frozen
// at its size, not at its shape.
const key = v => `${v.file}|${v.tag}|${v.cls}`;
const liveCount = new Map();
for (const v of violations) liveCount.set(key(v), (liveCount.get(key(v)) || 0) + 1);

const fresh = [];
for (const [k, n] of liveCount) {
  const allowed = baseline.get(k) || 0;
  if (n > allowed) {
    const shown = violations.filter(v => key(v) === k).slice(allowed);
    for (const v of shown) fresh.push({ ...v, allowed, n });
  }
}
const stale = [...baseline.keys()].filter(k => (liveCount.get(k) || 0) < baseline.get(k));

const parityGaps = triggerParityGaps();

if (fresh.length || stale.length || parityGaps.length) {
  console.log('check_tap_targets: FAIL');
  for (const sel of parityGaps) {
    console.log(`  index.css: \`${sel}\` is under (pointer: coarse) but has no`
      + ' html[data-pointer="touch"] twin -- a touch rule must carry BOTH triggers');
  }
  for (const v of fresh) {
    const why = v.cls === 'toolbar'
      ? `<${v.tag}> is a control bar with no data-toolbar`
      : `<${v.tag}> is ${v.cls} (under 40 px) and clickable, with no data-tap`
        + ` and no data-toolbar ancestor`;
    console.log(`  ${v.file}:${v.line}  ${why}`
      + (v.allowed ? `  [${v.n} found, ${v.allowed} baselined]` : ''));
  }
  if (fresh.length) {
    console.log('  Fix: put data-toolbar on the bar that holds it, or data-tap on the control');
    console.log('       itself, or "tap-ok: <reason>" on the line above when it genuinely');
    console.log('       must stay small. See T711 for the rule and DOCS_mobile.md for why.');
  }
  for (const k of stale) {
    console.log(`  ${k}: baselined ${baseline.get(k)}, found ${liveCount.get(k) || 0}`
      + ` -- lower the count (or drop the line) in ${path.basename(BASELINE)}`);
  }
  process.exit(1);
}

let baselined = 0;
for (const n of baseline.values()) baselined += n;
// T1558: the ABSOLUTE directory, not a repo-relative one. A relative path is
// the same string in every tree, so it cannot answer the only question that
// matters after a green run -- which tree was this green about.
console.log('check_tap_targets: OK (%d file(s) under %s, %d control(s) baselined, '
  + 'both touch triggers in step)', read, SCAN_DIRS.join(' + '), baselined);
