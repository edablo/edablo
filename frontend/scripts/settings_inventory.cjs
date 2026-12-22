// SPDX-License-Identifier: AGPL-3.0-or-later
'use strict';
/**
 * T2369 -- every setting a person can see in a setup panel or an administration screen,
 * READ FROM THE CODE: the words on its controls. Used by test_manual_settings.cjs, which
 * wants each of them in the manual, and by the audit table (--table).
 *
 * A control's words are: label=, title=, hint=-less text of <button>/<label>/<F label>,
 * and the label of every entry in an options list ({value,label} / {v,l}).
 * A file is a "surface"; which files are surfaces is SURFACES below, by folder, so a new
 * file in one of them is covered the day it appears.
 */
const fs = require('fs');
const path = require('path');
const { parse } = require('@babel/parser');

const SRC = path.resolve(__dirname, '../src');
// [regex on the path inside src/, area shown in the audit table]
const SURFACES = [
  [/^components\/widgetConfig\//, 'Widget setup'],
  [/^components\/(WidgetConfigPanel|WidgetPickerPanel|SetupWindow)\.jsx$/, 'Widget setup'],
  [/^widgets\/([A-Za-z]+\/)*[A-Za-z]*Config\.jsx$/, 'Widget setup'],
  [/^widgets\/StatTile\/ColorRulesEditor\.jsx$/, 'Widget setup'],
  [/^components\/(TableColorRulesEditor|SingleConditionRow|PdfSettingsBlock|PdfNameField|FontField)\.jsx$/, 'Widget setup'],
  [/^components\/FilterControl\//, 'Filters'],
  [/^components\/(recordDesigner\/|RecordLayout|AiInstructionEditor)/, 'Card designer'],
  [/^components\/(PageSettingsPanel|SectionedCanvas|SectionNav|InterfaceCanvas|Sidebar[A-Za-z]*|UnlinkedPagesPanel|InterfacePublishControls|UndoHistoryMenu|ViewAsMenu|ThemePicker|StartScreen|MultiSelectToolbar|DanglingEntriesPanel)\.jsx$/, 'Pages and menu'],
  [/^components\/templates\//, 'Templates'],
  [/^components\/(fieldEditor\/|FieldEditorModal|FormulaEditor|SelectOptionsManager|FieldDependenciesModal|RowScopePanel|DefaultValuesPanel|RoleSightPanel)/, 'Field editor'],
  [/^(components\/(rawData\/|SchemaDiffModal|TableDependenciesModal|TableDeleteModal|AddDatabaseModal|ExcelImportModal|excelImport\/|RecentOperationsModal)|pages\/(rawData\/|RawDataPage))/, 'Database editor'],
  [/^components\/automations\//, 'Automations'],
  [/^config\/systemSections\.js$/, 'Administration'],
  [/^pages\/(?!InterfacePage|PublicFormPage|rawData|RawDataPage)[A-Za-z]+\.jsx$/, 'Administration'],
  [/^components\/(UserAccountsPanel|TwoFactorPolicyPanel|ApiTokensPanel|AutomationKeysPanel|WebhookManagerModal|RecoveryTab|SnapshotsTab|AccountTab|SettingsModal|DisplaySettingsModal|NotificationsPanel)\.jsx$/, 'Administration'],
  [/^components\/(NotifRulesPanel|InstallationMode|CustomersPanel|CustomerLimitsModal|OperatorPanel)\.jsx$/, 'Administration'],
  [/^components\/(table\/|RecordFormModal|AiExtractModal|AttachmentModal|FilePreviewModal|LocationEditor|MapPicker|StandingFormLinkModal|GlobalSearch|CommentsWidget|assistant\/|UserFilterBar|ViewTabs|PrintControls|LinkedRecordPicker|RichTextEditor|ManualOrdersManager|ShortcutsModal)/, 'Daily work'],
  [/^widgets\/(?!.*Config\.jsx$)/, 'Daily work'],
];
const LABEL_ATTRS = new Set(['label', 'title', 'aria-label', 'data-tip']);
const LABEL_PROPS = new Set(['label', 'l', 'title']);
const TEXT_TAGS = new Set(['button', 'label', 'option', 'MenuItem', 'ToggleRow', 'SetupRow', 'Check', 'Radio', 'h2', 'h3', 'Btn']);

const CAPTION = /lbl|label|uppercase|font-semibold/i;   // a caption drawn by hand
function classOf(n) {
  const a = n.openingElement.attributes.find((x) => x.type === 'JSXAttribute' && x.name.name === 'className');
  const v = a && a.value;
  if (!v) return '';
  if (v.type === 'StringLiteral') return v.value;
  return v.expression.type === 'Identifier' ? v.expression.name : v.expression.type === 'StringLiteral' ? v.expression.value : '';
}

/** A phrase a reader would look up: has a letter, is not a css class, a key or a glyph. */
function phrase(s) {
  const t = String(s).replace(/\s+/g, ' ').trim().replace(/[:…]+$/, '').trim();
  if (t.length < 2 || t.length > 90 || !/[A-Za-z]{2}/.test(t)) return null;
  if (/^[a-z0-9_]+[-_:./][a-z0-9_\-:./]+$/.test(t)) return null;
  return t;
}

const EN = {};   // namespace -> flat key -> English text
{
  const dir = path.join(SRC, 'i18n/locales/en');
  const flat = (o, pre, into) => Object.entries(o).forEach(([k, v]) => (typeof v === 'string' ? (into[pre + k] = v) : flat(v, pre + k + '.', into)));
  for (const f of fs.readdirSync(dir)) flat(JSON.parse(fs.readFileSync(path.join(dir, f), 'utf8')), '', EN[f.replace('.json', '')] = {});
}
let NS = ['common'];   // the namespaces of the file being read
function translated(key) {
  const [ns, k] = key.includes(':') ? key.split(':') : [null, key];
  for (const n of ns ? [ns] : [...NS, ...Object.keys(EN)]) {
    const v = EN[n] && (EN[n][k] || EN[n][k + '_other']);
    if (v) return v.split('{{')[0];
  }
  return null;
}

function strings(node, out) {   // the literals an expression can show
  if (!node) return;
  switch (node.type) {
    case 'StringLiteral': out.push(node.value); break;
    case 'JSXText': out.push(node.value); break;
    case 'TemplateLiteral': if (!node.expressions.length) out.push(node.quasis[0].value.cooked); break;
    case 'JSXExpressionContainer': strings(node.expression, out); break;
    case 'ConditionalExpression': strings(node.consequent, out); strings(node.alternate, out); break;
    case 'LogicalExpression': strings(node.right, out); if (node.operator !== '&&') strings(node.left, out); break;
    case 'CallExpression':   // t('key')
      if (/^t[A-Z]?\w?$|^tr$/.test(node.callee.name || '') && node.arguments[0]?.type === 'StringLiteral') {
        const v = translated(node.arguments[0].value);
        if (v) out.push(v);
      }
      break;
    default:
  }
}

function labelsOf(code) {
  const ns = code.match(/useTranslation\(\s*(\[[^\]]*\]|['"][a-z]+['"])/);
  NS = ns ? [...ns[1].matchAll(/['"]([a-z]+)['"]/g)].map((m) => m[1]) : ['common'];
  const ast = parse(code, { sourceType: 'module', plugins: ['jsx'] });
  const found = new Map();
  const add = (list, node, kind) => list.forEach((s) => {
    const p = phrase(s);
    if (p && !found.has(p)) found.set(p, { line: node.loc.start.line, kind });
  });
  const walk = (n) => {
    if (!n || typeof n !== 'object') return;
    if (Array.isArray(n)) { n.forEach(walk); return; }
    if (!n.type) return;
    if (n.type === 'JSXAttribute' && LABEL_ATTRS.has(typeof n.name.name === 'string' ? n.name.name : '')) {
      const out = []; strings(n.value, out); add(out, n, 'control');
    }
    if (n.type === 'ObjectProperty' && !n.computed && LABEL_PROPS.has(n.key.name || n.key.value)) {
      const out = []; strings(n.value, out); add(out, n, 'option');
    }
    // NAV_LABELS = { views: 'Views' }
    if (n.type === 'VariableDeclarator' && /LABELS?$/.test(n.id.name || '') && n.init?.type === 'ObjectExpression') {
      const out = []; n.init.properties.forEach((p) => strings(p.value, out)); add(out, n, 'option');
    }
    // [value, label] pairs: the third way an options list is written here
    if (n.type === 'ArrayExpression' && n.elements.length >= 2 && n.elements.length <= 3 && n.elements.slice(0, 2).every((e) => e && e.type === 'StringLiteral')
      && /^([A-Z]|[a-z]+ )/.test(n.elements[1].value) && n.elements[0].value !== n.elements[1].value) add([n.elements[1].value], n, 'option');
    if (n.type === 'JSXElement' && (TEXT_TAGS.has(n.openingElement.name.name) || CAPTION.test(classOf(n)))) {
      const out = [];
      const deep = (c) => { strings(c, out); if (c.type === 'JSXElement') c.children.forEach(deep); };
      n.children.forEach(deep);
      add(out, n, 'control');
    }
    for (const k of Object.keys(n)) if (k !== 'loc' && k !== 'leadingComments' && k !== 'trailingComments' && k !== 'innerComments') walk(n[k]);
  };
  walk(ast.program);
  return found;
}

function files(dir = SRC) {
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap((e) => {
    const p = path.join(dir, e.name);
    return e.isDirectory() ? files(p) : /\.jsx?$/.test(e.name) ? [path.relative(SRC, p)] : [];
  }).sort();
}

function inventory() {
  const out = [];
  for (const rel of files()) {
    const s = SURFACES.find(([re]) => re.test(rel));
    if (!s) continue;
    for (const [label, at] of labelsOf(fs.readFileSync(path.join(SRC, rel), 'utf8'))) out.push({ area: s[1], file: rel, label, ...at });
  }
  return out;
}
/** Words that are not a setting: a busy state, an internal type name, a fragment. Each
 *  group says why; a real control never belongs here -- describe it in the manual. */
const NOT_A_SETTING = new Map([
  ['state shown while something runs or after it', ['Saving', 'Saving...', 'Creating', 'Connecting', 'Copied', 'Copied!', 'Copying', 'Deleting', 'Restoring',
    'Removing', 'Applying', 'Undoing', 'Releasing', 'Testing', 'Generating', 'Explaining', 'Loading', 'loading', 'Working', 'Measuring', 'Sending', 'Verifying',
    'Signing in', 'Activating', 'Cleaning', 'Opening', 'Rewinding', 'Replacing', 'Importing', 'Preparing', 'Duplicating', 'Switching...', 'Still copying', 'browsing',
    'creating', 'failed', 'Loading presets', 'Loading remaining rows', 'Removing imported rows', 'Reading', 'Saved', 'ERROR', 'could not count', 'field', 'Config']],
  ['a value in code that reads like a label', ['var(--fg)', 'count']],
  ['only on a public demo server, which no installation of a reader is', ['Public demo - data resets every night', 'Fill in the demo sign-in']],
  ['internal type name, never on screen', ['SingleLineText', 'LinkToAnotherRecord', 'LongText', 'DateTime', 'multiple_select']],
  ['fragment of a longer sentence', ['(rows', 'of the', 'to confirm', 'used in', '(optional)', '(everywhere)', '(always)', '(inactive)', 'row', 'rows', 'lost', 'changed',
    'option', 'lines', 'fields', 'auto', 'Auto (', 'Edit cells (', 'Expand "', 'Linked (', 'Not on the map (', 'No address (', 'AI assistant (', '+ Add source (',
    'Address stays "', 'Start from "', 'widgets?', 'DB', 'id', 'Aa', 'value', 'base', 'Open in the', 'can\u2019t be import targets', 'Add \u201c', '— soon', 'soon']],
  ['entry in the Undo history, not a control', ['Added a time entry', 'Corrected a time entry', 'Switched task', 'Started timer', 'Changed the running entry',
    'Stopped timer', 'Discarded timer entry', 'Deleted time entry', 'Added row for code', 'Delete event', 'Reorder row', 'Located']],
  ['Polish default text, replaced in the setup of the widget', ['Uwaga - aktualizacja', 'Opcje bazy']],
].flatMap(([why, list]) => list.map((w) => [w, why])));
const HINT = 48;   // longer than this is an explanation shown on hover, not a name

module.exports = { NOT_A_SETTING, HINT, inventory, labelsOf, phrase, SURFACES, SRC };
