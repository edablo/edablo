#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * lib/functionSpans.cjs (T1574)
 *
 * Where does each function in a JS/JSX file start and end? Answered by AST, so
 * that `check_function_size.py` can ask the same question of both languages
 * instead of guarding Python and quietly leaving the frontend alone.
 *
 * Prints one JSON object per argument: {file, error?, functions:[{name, start,
 * end, lines}]}. A file that does not parse yields `error` and NO functions --
 * the caller must treat that as a refusal, not as "this file is clean". A
 * parser that cannot read a file has not found zero long functions in it.
 *
 * `lines` counts SOURCE LINES from the `function`/arrow/method line through the
 * closing brace, comments and JSX included. That is what a reader scrolls, and
 * it is deliberately the same definition the Python side uses.
 *
 * Nested functions are reported SEPARATELY and each one's span still contains
 * its children -- a 400-line component holding a 350-line callback appears as
 * both. That is not double counting to be corrected: shrinking the inner one
 * shrinks the outer, and naming only the outer would hide where the mass is.
 */
const fs = require('fs');
const espree = require('espree');

// Same options as lib/freeVars.cjs -- one dialect for the whole toolchain.
function parse(src) {
  return espree.parse(src, { ecmaVersion: 2022, sourceType: 'module', ecmaFeatures: { jsx: true }, loc: true });
}

const FN = new Set(['FunctionDeclaration', 'FunctionExpression', 'ArrowFunctionExpression']);

// The name a reader would use, not the one the AST happens to carry. An arrow
// assigned to a const IS `computeColumnModel` to everyone who reads the file,
// and a guard that called it <anonymous> would name nothing a person could find.
function nameFor(node, parent, key) {
  if (node.id && node.id.name) return node.id.name;
  if (parent) {
    if (parent.type === 'VariableDeclarator' && parent.id && parent.id.name) return parent.id.name;
    if ((parent.type === 'Property' || parent.type === 'MethodDefinition' || parent.type === 'PropertyDefinition')
        && parent.key) return parent.key.name || parent.key.value || '<computed>';
    if (parent.type === 'AssignmentExpression' && parent.left && parent.left.property
        && parent.left.property.name) return parent.left.property.name;
    if (parent.type === 'CallExpression') return '<arg of ' + (parent.callee.name || parent.callee.type) + '>';
  }
  return '<anonymous@' + (key || '?') + '>';
}

function spans(src) {
  const ast = parse(src);
  const out = [];
  const walk = (node, parent, trail) => {
    if (!node || typeof node.type !== 'string') return;
    let here = trail;
    // A method's own name is not enough -- two classes in one file can both
    // have a `render`. The class name joins the trail so the baseline can tell
    // them apart, which is the whole reason entries are keyed by qualified name.
    if ((node.type === 'ClassDeclaration' || node.type === 'ClassExpression') && node.id && node.id.name) {
      here = trail ? trail + '.' + node.id.name : node.id.name;
    }
    if (FN.has(node.type)) {
      const own = nameFor(node, parent, node.loc.start.line);
      here = trail ? trail + '.' + own : own;
      out.push({ name: here, start: node.loc.start.line, end: node.loc.end.line,
                 lines: node.loc.end.line - node.loc.start.line + 1 });
    }
    for (const k of Object.keys(node)) {
      if (k === 'loc' || k === 'range' || k === 'parent') continue;
      const v = node[k];
      if (Array.isArray(v)) v.forEach(c => c && typeof c.type === 'string' && walk(c, node, here));
      else if (v && typeof v.type === 'string') walk(v, node, here);
    }
  };
  walk(ast, null, '');
  return out;
}

function main(files) {
  if (!files.length) {
    // An empty argument list is a caller bug, and answering it with an empty
    // success would report "no long functions" about nothing at all.
    process.stderr.write('functionSpans: no files given\n');
    return 2;
  }
  for (const f of files) {
    let rec;
    try {
      rec = { file: f, functions: spans(fs.readFileSync(f, 'utf8')) };
    } catch (e) {
      rec = { file: f, error: e.message, functions: [] };
    }
    process.stdout.write(JSON.stringify(rec) + '\n');
  }
  return 0;
}

if (require.main === module) process.exit(main(process.argv.slice(2)));
module.exports = { spans };
