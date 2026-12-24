// SPDX-License-Identifier: AGPL-3.0-or-later
// state/proposalPackage.js -- T2519: a proposal for a whole small app.
//
// A step of such a proposal may name what an EARLIER step makes ("$table:tools",
// "$field:tools.Serial", "$row:laser" -- backend/proposal_package.py holds the
// rules and checks them). This file only RECOGNISES those names; it never turns
// one into an id. The server does that (POST .../resolve), after verifying each
// id the executor reports -- so the stored proposal, the undo check and the
// connector all read the same real ids.
const REF = /^\$(table|tableText|field|fieldId|row):.+/s;

export function hasRefs(v) {
  if (typeof v === 'string') return REF.test(v);
  if (Array.isArray(v)) return v.some(hasRefs);
  if (v && typeof v === 'object') return Object.entries(v).some(([k, x]) => REF.test(k) || hasRefs(x));
  return false;
}

// The op's own name ("as") is not a reference; target and payload are where names stand.
// T2578: nor is anything a step carries from the data (a record's name, old values, file
// names, a comment), however it begins. The same two lists as in proposal_package.py.
const DATA_KINDS = ['row.update_many', 'row.shift', 'row.move', 'row.duplicate', 'row.trash', 'comment.create', 'comment.resolve'];
const DATA_KEYS = ['before', 'files', 'record'];
export function opHasRefs(op) {
  if (DATA_KINDS.includes(op?.kind)) return false;
  const target = op?.target && typeof op.target === 'object'
    ? Object.fromEntries(Object.entries(op.target).filter(([k]) => !DATA_KEYS.includes(k))) : op?.target;
  return hasRefs(target) || (!op?.target?.files && hasRefs(op?.payload));
}

export function isPackage(proposal) {
  const ops = Array.isArray(proposal?.ops) ? proposal.ops : [];
  return Array.isArray(proposal?.template) || ops.some(op => op?.as != null || opHasRefs(op));
}

// The id a named step produced: a table's id, a record's id.
export function producedId(op, result) {
  if (op?.kind === 'table.create') return result?.id ?? null;
  if (op?.kind === 'row.create') return result?.Id ?? result?.id ?? null;
  return null;
}

// "2 new tables, 9 fields, 1 page, 5 example records" from the server's counts.
const WORDS = [
  ['tables', 'new table', 'new tables'], ['fields', 'field', 'fields'], ['pages', 'page', 'pages'],
  ['rows', 'example record', 'example records'], ['cards', 'record card', 'record cards'],
  ['forms', 'form', 'forms'], ['settings', 'field setting', 'field settings'],
  ['menu', 'menu change', 'menu changes'],
];
export function packageLine(counts) {
  if (!counts || typeof counts !== 'object') return '';
  return WORDS.filter(([k]) => Number(counts[k]) > 0)
    .map(([k, one, many]) => `${counts[k]} ${Number(counts[k]) === 1 ? one : many}`).join(', ');
}
