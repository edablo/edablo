// SPDX-License-Identifier: AGPL-3.0-or-later
// theme/fonts.js -- T967: the UI font list, derived from one registry.
//
// fonts.json is the source of truth. Four places used to hold a hand-kept copy
// of the same font, and each drifted differently: a missing FONTS row hid a
// working font, a missing @font-face rendered Inter under someone else's name,
// and a missing boot-map entry flashed the previous face on every reload. Only
// the first of those is visible in review, which is why they kept slipping.
//
// Now: this module feeds the React side (FONT_STACKS + the picker list), and
// frontend/scripts/gen_fonts.cjs writes the two places that cannot import a
// module -- the @font-face block in index.css and the pre-paint boot map in
// index.html. edablo-lint runs that generator in --check mode, so a stale block
// fails the gate instead of shipping.
//
// Registry entry:
//   id      key stored in the tenant config (font, T1923) -- never rename, it is data
//   label   what the picker shows
//   family  CSS font-family name; absent for system stacks
//   slug    file base in /panel/fonts (<slug>-latin.woff2, <slug>-latin-ext.woff2)
//   group   sans | serif | mono | hand -- sections in the picker
//   weight  [min, max] for a variable face; weights [400, 700] for a static one
//   stack   the full CSS stack, stored rather than derived so this module and
//           the generator read one identical string instead of each rebuilding
//           it from parts
//   default true on exactly one entry -- the face a user sees before ever
//           touching the picker. Feeds both DEFAULT_FONT below and the
//           --font-ui declaration in index.css (T969)
//   system  true = ships no files, renders whatever the OS has
//
// To add a face: edablo-font add "Family Name" (fetches, registers,
// regenerates). Hand-editing fonts.json works too -- just run
// `cd frontend && node scripts/gen_fonts.cjs` afterwards.
import registry from './fonts.json';
import { collatorCompare } from '../utils/sortingFns';   // T1090 S4: one collation for every label the user reads

export const FONT_GROUPS = [
  { id: 'sans', label: 'Sans' },
  { id: 'serif', label: 'Serif' },
  { id: 'mono', label: 'Mono' },
  { id: 'hand', label: 'Handwriting' },
];

// T969: named once, in the registry. gen_fonts.cjs refuses a registry without
// exactly one default, so this cannot silently fall back to the first entry.
export const DEFAULT_FONT = (registry.find(f => f.default) || registry[0]).id;

// T966: alphabetical by label. A new face lands on its letter because it is
// sorted here, not because whoever added it picked the right line.
export const FONTS = [...registry].sort((a, b) => collatorCompare(a.label, b.label));

export const FONT_STACKS = Object.fromEntries(registry.map(f => [f.id, f.stack]));
