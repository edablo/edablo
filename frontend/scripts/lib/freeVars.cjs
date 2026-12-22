// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * lib/freeVars.cjs (T1562)
 *
 * AST questions about the INTERFACE between two modules, asked of the code that
 * actually runs rather than of a list somebody maintains:
 *   freeNames()        -- what does this file read that nobody gives it?
 *   objectReturnKeys() -- what does this hook promise?
 *   destructuredKeys() -- what does its consumer take?
 *
 * The first one is the file's original subject: the names a fragment READS but
 * does not BIND -- its free variables.
 *
 * WHY THIS IS A SHARED FILE and not a helper inside one guard. It is the same
 * computation twice already, and both times for the same reason: a module cut
 * out of a component keeps compiling while quietly reading a name that used to
 * come from the surrounding closure, and a component that receives its state as
 * props keeps rendering while quietly missing one. Neither failure is loud.
 * T1482 ran this computation ONCE, by hand, at the moment of the move, to prove
 * the prop list complete; T1479 and T1562 run it on every push instead, which is
 * the difference between a fact that was true and a fact that stays true.
 *
 * It is deliberately NOT a scope analyser. It has one scope, the file, so a
 * name bound anywhere counts as bound everywhere -- which makes it BLIND to
 * shadowing and to a name used before its own declaration, and that is fine for
 * the question it answers ("does this file read something nobody gives it?").
 * It never reports a name that is bound somewhere, so a green result is weaker
 * than a scope analyser's; a RED one is exact. Do not reach for it to prove a
 * variable is unused -- eslint no-unused-vars answers that, and answers it with
 * real scopes.
 */
const espree = require('espree');

// Identifiers that are always available and never "free" in any meaningful sense.
const GLOBALS = new Set([
  'console', 'window', 'document', 'navigator', 'location', 'history',
  'setInterval', 'clearInterval', 'setTimeout', 'clearTimeout',
  'requestAnimationFrame', 'cancelAnimationFrame', 'queueMicrotask',
  'JSON', 'Object', 'Array', 'String', 'Number', 'Boolean', 'Symbol', 'BigInt',
  'Math', 'Date', 'RegExp', 'Promise', 'Error', 'TypeError', 'RangeError',
  'Map', 'Set', 'WeakMap', 'WeakSet', 'Proxy', 'Reflect', 'Intl',
  'undefined', 'NaN', 'Infinity', 'globalThis', 'fetch', 'URL', 'URLSearchParams',
  'Blob', 'File', 'FormData', 'AbortController', 'Event', 'CustomEvent',
  'localStorage', 'sessionStorage', 'crypto', 'structuredClone',
  'parseInt', 'parseFloat', 'isNaN', 'isFinite', 'encodeURIComponent',
  'decodeURIComponent', 'process', 'require', 'module', 'exports', '__dirname',
]);

function parse(src) {
  return espree.parse(src, {
    ecmaVersion: 2022,
    sourceType: 'module',
    ecmaFeatures: { jsx: true },
  });
}

/**
 * @param {string} src           JS or JSX source
 * @param {object} [opts]
 * @param {Iterable<string>} [opts.extraGlobals]  names to treat as available
 * @returns {string[]} sorted names read but not bound anywhere in the file
 */
function freeNames(src, opts = {}) {
  const ast = parse(src);
  const bound = new Set();
  const reads = new Set();
  const extra = new Set(opts.extraGlobals || []);

  const declare = (n) => {
    if (!n) return;
    if (n.type === 'Identifier') bound.add(n.name);
    else if (n.type === 'ObjectPattern') n.properties.forEach(p => declare(p.value || p.argument));
    else if (n.type === 'ArrayPattern') n.elements.forEach(declare);
    else if (n.type === 'AssignmentPattern') declare(n.left);
    else if (n.type === 'RestElement') declare(n.argument);
  };

  (function walk(n, parent) {
    if (!n || typeof n.type !== 'string') return;
    if (n.type === 'ImportDeclaration') n.specifiers.forEach(s => bound.add(s.local.name));
    if (n.type === 'VariableDeclarator') declare(n.id);
    if (n.type === 'ClassDeclaration' && n.id) bound.add(n.id.name);
    if (n.type === 'FunctionDeclaration' && n.id) bound.add(n.id.name);
    if (/Function(Declaration|Expression)$/.test(n.type) || n.type === 'ArrowFunctionExpression') {
      if (n.id) bound.add(n.id.name);
      n.params.forEach(declare);
    }
    if (n.type === 'CatchClause') declare(n.param);
    if (n.type === 'Identifier' && parent) {
      const skip =
        // obj.KEY -- the key is not a variable
        (parent.type === 'MemberExpression' && parent.property === n && !parent.computed) ||
        // { KEY: value } -- likewise
        (parent.type === 'Property' && parent.key === n && !parent.computed) ||
        // import { KEY as local } -- only `local` is a name in this file
        parent.type === 'ImportSpecifier' || parent.type === 'ImportDefaultSpecifier' ||
        parent.type === 'ImportNamespaceSpecifier' ||
        // <div className=...> -- attribute names are not variables
        parent.type === 'JSXAttribute';
      if (!skip) reads.add(n.name);
    }
    // <Foo.Bar /> -- only the head of a member-shaped element name is a variable
    if (n.type === 'JSXIdentifier' && parent &&
        (parent.type === 'JSXOpeningElement' || parent.type === 'JSXClosingElement')) {
      if (/^[A-Z]/.test(n.name)) reads.add(n.name);
    }
    if (n.type === 'JSXMemberExpression' && n.object && n.object.type === 'JSXIdentifier') {
      reads.add(n.object.name);
    }
    for (const k of Object.keys(n)) {
      const v = n[k];
      if (Array.isArray(v)) v.forEach(c => walk(c, n));
      else if (v && typeof v.type === 'string') walk(v, n);
    }
  })(ast, null);

  return [...reads]
    .filter(name => !bound.has(name) && !GLOBALS.has(name) && !extra.has(name))
    .sort();
}

/**
 * Names a file actually READS, and the destructured parameters of one function.
 *
 * Why this exists as its own question: eslint reports an unused LOCAL and says
 * nothing about an unused destructured PARAMETER. Measured by the session doing
 * the same operation on useTableColumns (T1479): after its only consumer went
 * away, `onColumnPropChange` stayed in the hook's signature and `eslint --quiet`
 * was green. So a prop that stops being used after a refactor is invisible to
 * the gate that catches the local it would have become -- the same shape as the
 * dead prop this whole family is about, one level up.
 *
 * Text matching cannot answer it either: a `\bname\b` search is satisfied by
 * the comment explaining the removal.
 *
 * @returns {{params: string[], unread: string[]}}
 */
function unreadParams(src, fnName) {
  const ast = parse(src);
  let params = [];
  let fnNode = null;
  (function find(n) {
    if (!n || typeof n.type !== 'string' || fnNode) return;
    const named = (n.type === 'FunctionDeclaration' && n.id && n.id.name === fnName);
    if (named) fnNode = n;
    if (n.type === 'VariableDeclarator' && n.id && n.id.name === fnName &&
        n.init && /Function|Arrow/.test(n.init.type)) fnNode = n.init;
    // T1479: a NAMED FUNCTION EXPRESSION, which is what a forwardRef component
    // is: `const X = forwardRef(function X({...}, ref) {...})`. Without this the
    // walker found nothing and returned `{params: [], unread: []}` -- which reads
    // like "this component takes no props" instead of "I could not find it".
    // Measured on RecordLayoutDesigner: 15 props reported as 0.
    if (n.type === 'FunctionExpression' && n.id && n.id.name === fnName) fnNode = n;
    for (const k of Object.keys(n)) {
      const v = n[k];
      if (Array.isArray(v)) v.forEach(find);
      else if (v && typeof v.type === 'string') find(v);
    }
  })(ast);
  // `found` lets a caller tell "no props" from "no such function" -- the two look
  // identical in the arrays and only one of them means the check has a subject.
  if (!fnNode) return { found: false, params: [], unread: [] };
  if (!fnNode.params[0] || fnNode.params[0].type !== 'ObjectPattern') {
    return { found: true, params: [], unread: [] };
  }
  for (const p of fnNode.params[0].properties) {
    if (p.type === 'Property') params.push((p.value && p.value.name) || p.key.name);
    else if (p.type === 'RestElement') return { found: true, params: [], unread: [] };  // ...rest hides everything
  }

  // Reads only: shorthand pattern keys are skipped, so a param appears here
  // exactly when something in the body uses it.
  const reads = new Set();
  (function walk(n, parent) {
    if (!n || typeof n.type !== 'string') return;
    if (n.type === 'Identifier' && parent) {
      const skip =
        (parent.type === 'MemberExpression' && parent.property === n && !parent.computed) ||
        (parent.type === 'Property' && parent.key === n && !parent.computed) ||
        parent.type === 'ImportSpecifier' || parent.type === 'ImportDefaultSpecifier' ||
        parent.type === 'ImportNamespaceSpecifier' || parent.type === 'JSXAttribute';
      if (!skip) reads.add(n.name);
    }
    if (n.type === 'JSXIdentifier' && parent &&
        (parent.type === 'JSXOpeningElement' || parent.type === 'JSXClosingElement') &&
        /^[A-Z]/.test(n.name)) reads.add(n.name);
    // do not walk into binding positions: a pattern is a declaration, not a read
    for (const k of Object.keys(n)) {
      if (n.type === 'VariableDeclarator' && k === 'id') continue;
      if (/Function|Arrow/.test(n.type) && k === 'params') continue;
      const v = n[k];
      if (Array.isArray(v)) v.forEach(c => walk(c, n));
      else if (v && typeof v.type === 'string') walk(v, n);
    }
  })(ast, null);

  return { found: true, params, unread: params.filter(p => !reads.has(p)).sort() };
}

/**
 * Keys of the object literal a named function returns.
 *
 * This is what a hook PROMISES. Compared against destructuredKeys() on the
 * consumer, it turns "did you spell every key right" from a reading task into a
 * set difference -- which matters because `ov.setDeposOpen` is not an error at
 * build time, at lint time, or at render time. It is `undefined`, and the modal
 * silently stops opening.
 *
 * @param {string} src   module source
 * @param {string} fnName  the exported function's name
 * @returns {string[]} sorted key names, or null when the shape is not a literal
 */
function objectReturnKeys(src, fnName) {
  const ast = parse(src);
  let fn = null;
  (function find(n) {
    if (!n || typeof n.type !== 'string' || fn) return;
    if (n.type === 'FunctionDeclaration' && n.id && n.id.name === fnName) { fn = n; return; }
    if (n.type === 'VariableDeclarator' && n.id && n.id.name === fnName &&
        n.init && /Function|Arrow/.test(n.init.type)) { fn = n.init; return; }
    for (const k of Object.keys(n)) {
      const v = n[k];
      if (Array.isArray(v)) v.forEach(find);
      else if (v && typeof v.type === 'string') find(v);
    }
  })(ast);
  if (!fn || !fn.body || fn.body.type !== 'BlockStatement') return null;
  // the LAST top-level return of the function body -- hooks return once, at the end
  const ret = [...fn.body.body].reverse().find(st => st.type === 'ReturnStatement');
  if (!ret || !ret.argument || ret.argument.type !== 'ObjectExpression') return null;
  const keys = [];
  for (const p of ret.argument.properties) {
    if (p.type === 'Property' && !p.computed) keys.push(p.key.name || p.key.value);
    else return null;   // a spread makes the promise unknowable -- say so, do not guess
  }
  return keys.sort();
}

/**
 * Keys taken by `const { a, b } = <objName>;` in a module.
 *
 * `objName` matches EITHER an identifier (`= ctx`) or the callee of a call
 * (`= useTableGridModals()`). The question this answers is "which keys does the
 * consumer take", and the syntax it takes them through is not part of it --
 * restricting to identifiers only made callers rewrite working code so the
 * measurement would fit, which is measuring the tool rather than the code.
 * [T1479, extended with the author's agreement]
 * @returns {string[]} sorted key names (renames report the SOURCE key)
 */
function destructuredKeys(src, objName) {
  const ast = parse(src);
  const keys = [];
  (function walk(n) {
    if (!n || typeof n.type !== 'string') return;
    if (n.type === 'VariableDeclarator' && n.id && n.id.type === 'ObjectPattern' &&
        n.init && ((n.init.type === 'Identifier' && n.init.name === objName) ||
                   (n.init.type === 'CallExpression' && n.init.callee &&
                    n.init.callee.type === 'Identifier' && n.init.callee.name === objName) ||
                   (n.init.type === 'AwaitExpression' && n.init.argument &&
                    n.init.argument.type === 'CallExpression' && n.init.argument.callee &&
                    n.init.argument.callee.name === objName))) {
      for (const p of n.id.properties) {
        if (p.type === 'Property' && !p.computed) keys.push(p.key.name || p.key.value);
      }
    }
    for (const k of Object.keys(n)) {
      const v = n[k];
      if (Array.isArray(v)) v.forEach(walk);
      else if (v && typeof v.type === 'string') walk(v);
    }
  })(ast);
  return [...new Set(keys)].sort();
}

/**
 * Keys of an object LITERAL assigned to a top-level-ish `const <varName> = {...}`.
 *
 * The sibling of objectReturnKeys, for the case where the object is not what a
 * function returns but what a component builds in place -- a context value made
 * of locals cannot be returned from a hook without moving the locals too.
 * Same refusal on spread, for the same reason: `{ ...rest }` makes the promise
 * unknowable, and a guard that guesses is worse than one that says it cannot
 * tell.
 *
 * @returns {string[]|null} sorted key names, or null when a spread is present
 */
function objectLiteralKeys(src, varName) {
  const ast = parse(src);
  let obj = null;
  (function find(n) {
    if (!n || typeof n.type !== 'string' || obj) return;
    if (n.type === 'VariableDeclarator' && n.id && n.id.name === varName &&
        n.init && n.init.type === 'ObjectExpression') { obj = n.init; return; }
    for (const k of Object.keys(n)) {
      const v = n[k];
      if (Array.isArray(v)) v.forEach(find);
      else if (v && typeof v.type === 'string') find(v);
    }
  })(ast);
  if (!obj) return null;
  const keys = [];
  for (const p of obj.properties) {
    if (p.type === 'Property' && !p.computed) keys.push(p.key.name || p.key.value);
    else return null;
  }
  return keys.sort();
}


/**
 * What does a call site HAND OVER? The keys of the object literal passed as the
 * first argument to `calleeName(...)`.
 *
 * The mirror of unreadParams(): that one reads what a function TAKES, this one
 * reads what its caller GIVES, so the two lists can be compared and a guard can
 * fail on either side of the difference. Added for T1479 action 3, where a
 * 104-line memo became a function of thirteen values -- thirteen positional
 * parameters would have let a transposed pair through in silence, and a
 * dependency object only helps if something checks both ends of it.
 *
 * Returns null when the shape cannot be read (a spread, a variable instead of a
 * literal, or no such call), NEVER an empty array: "I cannot tell" and "it
 * passes nothing" must not look the same to the caller.
 *
 * @param {string} src
 * @param {string} calleeName
 * @returns {string[]|null} sorted keys, or null
 */
function callArgObjectKeys(src, calleeName) {
  const ast = parse(src);
  let found = null;
  (function walk(n) {
    if (!n || typeof n.type !== 'string' || found) return;
    if (n.type === 'CallExpression' && n.callee && n.callee.name === calleeName) {
      const arg = n.arguments[0];
      if (!arg || arg.type !== 'ObjectExpression') { found = { keys: null }; return; }
      const keys = [];
      for (const p of arg.properties) {
        if (p.type !== 'Property') { found = { keys: null }; return; }   // a spread
        keys.push(p.key.name || p.key.value);
      }
      found = { keys: keys.sort() };
      return;
    }
    for (const k of Object.keys(n)) {
      if (k === 'loc' || k === 'range') continue;
      const v = n[k];
      if (Array.isArray(v)) v.forEach(walk);
      else if (v && typeof v.type === 'string') walk(v);
    }
  })(ast);
  return found ? found.keys : null;
}

/**
 * Source with its comments removed.
 *
 * WHY THIS IS SHARED: three separate guards written on 2026-09-07 reported a
 * finding that was PROSE -- `t('account.*')` in a header explaining that the real
 * keys are built at render time; `<TableGridModals>` in a paragraph about the
 * boundary; `_clipWidgets` in a note saying it deliberately stayed behind. Each
 * time the guard was right about the text and wrong about the code, and each time
 * the repair was the same three lines. A finding nobody can act on is how a guard
 * gets ignored, so this is the source fix rather than a fourth copy.
 *
 * Deliberately not a parser: a regex pass, so a `//` inside a string literal goes
 * too. For "does this file contain X" that errs toward silence rather than toward
 * a false finding. Anything needing more than that should parse.
 */
function stripComments(src) {
  return src
    .replace(/\/\*[\s\S]*?\*\//g, '')
    .replace(/(^|[^:])\/\/[^\n]*/g, '$1');
}

module.exports = { freeNames, callArgObjectKeys, objectReturnKeys, destructuredKeys, objectLiteralKeys, unreadParams, stripComments, GLOBALS };
