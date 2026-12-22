// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/recordWidgets/useFieldLink.js
// T1592: everything the LINK half of a field placement needs, computed as HOOKS.
//
// FieldWidget stood at exactly 900 lines against a 900-line cap, so the i18n that
// the rest of T1447 gave every other widget could not land here: `useTranslation`
// costs two lines and the file had one. The gate was right and the answer was to
// make room, not to raise the number -- the baseline's own header says raising it
// by hand is walking around the gate.
//
// ONE SUBJECT, and it is not "the link code": it is the part of the link half
// that must be computed BEFORE the early returns. All three are hooks, and a hook
// whose call disappears on the render where a field turns out to be restricted or
// missing crashes the whole layout (React #310). That is why they sat wedged
// between the state block and the first `return null` in the first place, far from
// the rendering they feed -- an arrangement that reads like an accident and is
// not. Moving them into a hook of their own keeps the guarantee (a hook called
// unconditionally from the top of the component) and puts the reasoning in one
// place instead of three comment blocks apologising for their position.
//
// The parameter list is the block's FREE-VARIABLE set, computed with espree
// (frontend/scripts/lib/freeVars.cjs), not typed: a forgotten parameter here does
// not crash, it quietly makes a picker unfilterable or a card list empty.
//
// What did NOT travel: `applyLinkOp`, `renderLinkEntry` and `linkPickerEl` further
// down. They are render helpers over a dozen values from the component's own
// scope, and dragging them out would mean passing that scope as arguments -- the
// 49-prop shape this repo spent the day undoing. They stay where they are read.

import { useMemo } from 'react';
import { canEditByRoles } from '../../utils/roles';
import useLinkedMiniatures from '../../hooks/useLinkedMiniatures';

export default function useFieldLink({
  field, config, record, rowId, schemaMap, user, allowLinkEdit, onCommitField, tableId,
}) {

// T111-S3b: SOURCE-record context for a DYNAMIC link-picker filter (condition
// value = "field of this record" / "this record"). A SAVED record needs none:
// rowId goes to the server, which reads the row itself (authoritative). A
// record still being COMPOSED in a create form has no id, so we snapshot the
// fields filled so far -- {field_<n>: value}, in the same shape
// permissions._source_row_values would have read from the row: a link field as
// the [{id}] JSON string, a select as its option TEXT, everything else
// verbatim. The server only trusts the ids the owner's filter actually
// references and never lets this WIDEN the candidate list (the filter itself
// stays server-side). Recomputed as the user types -> the picker re-narrows live.
//
// useMemo is a HOOK, so -- like the lblTip effects above -- it MUST run on every
// render, BEFORE the restricted / `!field` early returns below (React #310: the
// hook count must match across renders; a field flipping to restricted or
// not-found without a remount would otherwise crash the whole layout). The gate
// that used to live in `canEditLink` is therefore recomputed here from the raw
// props, `field`-null-safe; `canEditLink` below just reuses the result.
const linkEditOk = !!field
  && (field.uidt === 'Links' || field.uidt === 'LinkToAnotherRecord')
  && allowLinkEdit
  && config.editable === true
  && canEditByRoles(field.editRoles, user)
  && typeof onCommitField === 'function'
  && !!tableId;
const linkCtxValues = useMemo(() => {
  if (!linkEditOk || rowId != null || !record) return null;
  const out = {};
  for (const [fid, fs] of Object.entries(schemaMap || {})) {
    if (!fs || !fs.title || fid === config.fieldId) continue;
    const v = record[fs.title];
    if (v == null || v === '') continue;
    if (Array.isArray(v)) {
      const ids = v.map(x => (x && typeof x === 'object' ? x.id : x)).filter(x => x != null);
      if (!ids.length) continue;
      out[fid] = JSON.stringify(ids.map(id => ({ id })));
    } else if (typeof v === 'object') {
      const t = v.value ?? v.label ?? v.title;   // select chip / option object
      if (t == null || t === '') continue;
      out[fid] = t;
    } else {
      out[fid] = v;
    }
  }
  return Object.keys(out).length ? out : null;
}, [linkEditOk, rowId, record, schemaMap, config.fieldId]);

// T923: cards for the ALREADY-LINKED rows, reusing the picker's whole stack --
// useLinkedMiniatures (schema + rows-by-id, cached with in-flight dedup) feeding
// MiniatureCard, off the SAME config.linkMiniatureConfig the picker cards use, so
// the card is designed once in LinkMiniatureBuilder and looks identical in both
// places. A row that has not arrived yet renders from fallbackLabel, which
// MiniatureCard already handles -- no loading state of our own.
//
// Hoisted above the early returns for the same reason as linkCtxValues: this is a
// HOOK and its call must not vanish on a render where the field turns out to be
// restricted or missing (React #310). Derived from raw props; passing a null table
// id is how the hook is switched OFF when this placement is not in card mode.
const _linkFieldRaw = schemaMap?.[config.fieldId] ?? null;
const _isLinkRaw = _linkFieldRaw?.uidt === 'Links' || _linkFieldRaw?.uidt === 'LinkToAnotherRecord';
const cardsMode = _isLinkRaw && config.linkValueDisplay === 'cards';
const _linkCardIds = useMemo(() => {
  if (!cardsMode || !record || !_linkFieldRaw?.title) return [];
  const v = record[_linkFieldRaw.title];
  return (Array.isArray(v) ? v : []).map(r => (r && typeof r === 'object' ? r.id : r)).filter(x => x != null);
}, [cardsMode, record, _linkFieldRaw]);
const linkMini = useLinkedMiniatures(
  cardsMode && _linkFieldRaw?.link_row_table_id != null ? _linkFieldRaw.link_row_table_id : null,
  config.linkMiniatureConfig,
  _linkCardIds,
);
  return { linkEditOk, linkCtxValues, cardsMode, linkFieldRaw: _linkFieldRaw, linkCardIds: _linkCardIds, linkMini };
}
