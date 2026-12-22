#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_link_picker_card.cjs
 * Regression guard for the link picker's card resolution — T1259 S2.
 * Run: node frontend/scripts/test_link_picker_card.cjs   (plain node, no framework)
 *
 * Extracts the REAL functions from src/utils/linkPickerCard.js so it tracks the
 * actual resolver both the setup panel and the runtime picker call.
 * Asserts:
 *   - inherit when the picker card is absent / empty / {} and a card view exists;
 *   - an override (any of photoFieldId / slot1FieldId / slot2Fields / legacy
 *     lines) wins and is returned verbatim;
 *   - no card view anywhere -> no inheritance, the stored config passes through
 *     (null when there is none) so the picker keeps its own default;
 *   - a pin selects that view, a pin at a DELETED view falls back to the first
 *     card view (the pin recorded the intent to inherit, not the identity);
 *   - table/chart/calendar views are not card views and never become a source;
 *   - the inherited card carries photoSide only when the source view has one.
 * Exit 0 = all pass, 1 = any fail.
 */
const fs = require('fs');
const path = require('path');
const NL = String.fromCharCode(10);
const SRC = path.join(__dirname, '..', 'src');

const src = fs.readFileSync(path.join(SRC, 'utils/linkPickerCard.js'), 'utf8');
const code = src.replace(/export function/g, 'function').replace(/export const/g, 'const');
const { cardViewsOf, cardIsEmpty, pickerCardSourceView, isInheritingPickerCard, cardFromView, resolveLinkPickerCard } =
  new Function(code + NL +
    'return { cardViewsOf, cardIsEmpty, pickerCardSourceView, isInheritingPickerCard, cardFromView, resolveLinkPickerCard };')();

let pass = 0, fail = 0;
const J = (x) => JSON.stringify(x);
function eq(label, got, want) {
  if (J(got) === J(want)) { pass++; return; }
  fail++;
  console.log('FAIL ' + label + NL + '  got  ' + J(got) + NL + '  want ' + J(want));
}

const CARD = { slot1FieldId: 'field_1', slot2Fields: [{ fieldId: 'field_2', label: '' }], photoFieldId: null };
const envCards = { views: [
  { viewId: 'v_tab', name: 'Linked', type: 'table', typeConfig: { allowUserSearch: true } },
  { viewId: 'v_cards', name: 'Cards', type: 'list', typeConfig: { ...CARD, heightCap: 300 } },
  { viewId: 'v_gal', name: 'Gallery', type: 'gallery', typeConfig: { slot1FieldId: 'field_9', slot2Fields: [], photoSide: 'right' } },
] };
const envNoCards = { views: [{ viewId: 'v_tab', name: 'Linked', type: 'table', typeConfig: {} }] };

// card views: only the card-shaped ones, in envelope order
eq('cardViewsOf picks card views only', cardViewsOf(envCards).map((v) => v.viewId), ['v_cards', 'v_gal']);
eq('cardViewsOf on a table-only envelope', cardViewsOf(envNoCards), []);
eq('cardViewsOf tolerates junk', cardViewsOf(null), []);

// emptiness
eq('cardIsEmpty undefined', cardIsEmpty(undefined), true);
eq('cardIsEmpty {}', cardIsEmpty({}), true);
eq('cardIsEmpty empty slots', cardIsEmpty({ slot1FieldId: null, slot2Fields: [], photoFieldId: '' }), true);
eq('cardIsEmpty with slot1', cardIsEmpty({ slot1FieldId: 'field_1' }), false);
eq('cardIsEmpty with slot2', cardIsEmpty({ slot2Fields: [{ fieldId: 'field_2' }] }), false);
eq('cardIsEmpty with legacy lines', cardIsEmpty({ lines: [{ fields: ['field_3'] }] }), false);

// inherit / override
const base = { envelope: envCards };
eq('unconfigured picker card inherits', resolveLinkPickerCard(base),
  { photoFieldId: null, slot1FieldId: 'field_1', slot2Fields: [{ fieldId: 'field_2', label: '' }] });
eq('empty object inherits too', resolveLinkPickerCard({ ...base, linkMiniatureConfig: {} }),
  { photoFieldId: null, slot1FieldId: 'field_1', slot2Fields: [{ fieldId: 'field_2', label: '' }] });
const OWN = { slot1FieldId: 'field_77', slot2Fields: [], photoFieldId: null };
eq('an override wins verbatim', resolveLinkPickerCard({ ...base, linkMiniatureConfig: OWN }), OWN);
eq('override is not inheriting', isInheritingPickerCard({ ...base, linkMiniatureConfig: OWN }), false);

// no card view: nothing to inherit from, stored config passes through
eq('no card view -> no inheritance', isInheritingPickerCard({ envelope: envNoCards }), false);
eq('no card view, no config -> null', resolveLinkPickerCard({ envelope: envNoCards }), null);
eq('no card view, own config -> own', resolveLinkPickerCard({ envelope: envNoCards, linkMiniatureConfig: OWN }), OWN);

// pinned source
eq('pin selects that view', pickerCardSourceView({ ...base, linkPickerCardFrom: 'v_gal' }).viewId, 'v_gal');
eq('pinned gallery card carries photoSide', resolveLinkPickerCard({ ...base, linkPickerCardFrom: 'v_gal' }),
  { photoFieldId: null, slot1FieldId: 'field_9', slot2Fields: [], photoSide: 'right' });
eq('pin at a deleted view falls back to the first card view',
  pickerCardSourceView({ ...base, linkPickerCardFrom: 'v_gone' }).viewId, 'v_cards');
eq('a pin means inherit even next to a stored card',
  isInheritingPickerCard({ ...base, linkPickerCardFrom: 'v_cards', linkMiniatureConfig: OWN }), true);
eq('list card has no photoSide key', Object.prototype.hasOwnProperty.call(
  cardFromView(cardViewsOf(envCards)[0]), 'photoSide'), false);

console.log((fail ? 'FAIL' : 'PASS') + ' — ' + pass + ' passed, ' + fail + ' failed');
process.exit(fail ? 1 : 0);
