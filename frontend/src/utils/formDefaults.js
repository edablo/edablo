// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/formDefaults.js
// Shared resolver for a record FORM's per-field default values (T51).
// Produces a draft/record map keyed by the LIVE field title, from the form's
// field widgets + the table schema. Used by BOTH the form runtime
// (RecordFormModal seed) and the form designer preview (RecordLayoutDesigner),
// so "what the builder previews" and "what the form prefills" stay identical
// (no duplicated default logic to drift apart).
//
// Resolves: static `defaultValue` (literal), dynamic today/tomorrow/now (client clock),
// and dynamic parentRecord for a link field (guarded by link_row_table_id vs the
// opening parent's table -> never cross-link a mismatched field), and dynamic
// currentUser for a collaborator field (T51 S3b -- seeds the signed-in user for
// the form PREVIEW; the real submitter is enforced server-side on create, so
// this prefill is cosmetic). Fields without a resolvable default are omitted, so
// an empty result == an empty draft.
//
// T915 adds two things: an explicit `defaultMode: 'none'` ("leave empty", which
// suppresses everything below it), and an INFERRED parent-record seed for link
// fields the designer left unconfigured -- so opening a form from a record
// fills the link back to that record without any per-field setup. Precedence,
// weakest last: explicit config > inferred parent. The filter prefill (T863)
// sits at the same inferred level and is applied by RecordFormModal.
//
// widgetsMap: { [widgetId]: { type, config } }  (flat union across sections)
// schemaMap:  { [fieldId]: fieldSchema }
// opts.parentCtx:   { tableId, rowId, linkFieldId } | null  (form runtime only)
// opts.currentUser: { id, name } | null  (form runtime only; collaborator seed)
// opts.now:         Date  (injectable for tests)

// T915: does this placement carry a default the DESIGNER chose, as opposed to
// one the app inferred from context? Explicit means: an auto source, a literal
// value, or the explicit "None" that exists precisely to say "leave this empty
// even when something could be inferred". The distinction drives precedence --
// inferred prefill (parent record here, filter prefill in RecordFormModal) is
// the weakest layer and never overwrites any of these.
export function hasExplicitDefault(cfg = {}) {
  if (cfg.defaultMode === 'dynamic' || cfg.defaultMode === 'none') return true;
  return cfg.defaultValue != null && cfg.defaultValue !== '';
}

// T915: live field titles whose placement SUPPRESSES inferred prefill outright,
// i.e. the explicit "None". T926 narrowed this from "has any explicit default"
// to just this one: a declared default that resolved to NOTHING (parentRecord
// on a form opened without a parent) must not keep the weaker layer out, or the
// field ends up empty when both layers had something to offer. Precedence is
// decided on the RESOLVED value -- whatever landed in the seed already won --
// so the only config that needs naming here is the one whose whole meaning is
// "stay empty". Everything else is inferred from the seed itself.
export function suppressedDefaultTitles(widgetsMap, schemaMap) {
  const out = new Set();
  Object.values(widgetsMap || {}).forEach(widget => {
    if (widget?.type !== 'field') return;
    const cfg = widget.config || {};
    const t = schemaMap?.[cfg.fieldId]?.title;
    if (t && cfg.defaultMode === 'none') out.add(t);
  });
  return out;
}

// The parent's row id arrives as a STRING whenever the record was opened from a
// URL -- RecordHostStack parses /r/{tableId}/{rowId} out of the path, so every
// deep link, every reload of one and every linked-record chip hands this
// resolver "3" rather than 3. The seed then rendered correctly (the chip showed
// the parent) and the SUBMIT was rejected: the link validator read the string as
// a text value and answered "The provided text value '3' doesn't match any row
// in the linked table." -- a form that looks filled in and cannot be saved.
// Numbering here rather than at the submit boundary keeps it next to the
// Number() comparison two lines above that already normalises the table id.
// NaN never becomes a link: an unparseable id yields no seed at all, which
// leaves the field empty for the user to fill instead of failing on save.
function _linkToParent(rowId) {
  const id = Number(rowId);
  return Number.isFinite(id) ? [{ id, label: '' }] : undefined;
}

export function resolveFormDefaults(widgetsMap, schemaMap, opts = {}) {
  const { parentCtx = null, currentUser = null, now = new Date() } = opts;
  const pad = n => String(n).padStart(2, '0');
  const resolveDyn = (src) => {
    if (src === 'today') return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
    if (src === 'tomorrow') { const d = new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1); return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`; }   // T2747
    if (src === 'now')   return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}T${pad(now.getHours())}:${pad(now.getMinutes())}`;
    return undefined;
  };
  const seed = {};
  Object.values(widgetsMap || {}).forEach(widget => {
    if (widget?.type !== 'field') return;
    const cfg = widget.config || {};
    const fs = schemaMap?.[cfg.fieldId];
    const t = fs?.title;
    if (!t) return;
    let v;
    if (cfg.defaultMode === 'none') {
      // T915: explicit "leave empty" -- the switch that keeps the inferred
      // parent-record seed below (and the filter prefill) off this field.
      v = undefined;
    } else if (cfg.defaultMode === 'dynamic' && cfg.dynamicSource === 'parentRecord') {
      // Seed the OBJECT shape [{id,label}] -- a bare [rowId] is dropped on
      // create_table_row normalize. Label is filled in async by the caller.
      if (parentCtx?.rowId != null && fs?.link_row_table_id != null &&
          Number(fs.link_row_table_id) === Number(parentCtx.tableId)) {
        v = _linkToParent(parentCtx.rowId);
      }
    } else if (cfg.defaultMode === 'dynamic' && cfg.dynamicSource === 'currentUser') {
      // T51 S3b: seed a collaborator field with the signed-in user so the form
      // shows "you" in the chip. Cosmetic only -- router_recordform overwrites it
      // with the real submitter's Baserow id on submit (security-bearing). The
      // [{id,name}] shape renders (FieldDisplay reads .name) and create_table_row
      // keeps only .id. Empty when no submitter is known (e.g. designer preview).
      // T1931: on a LINK to the People table the same source is shown by
      // hooks/useCurrentPerson.js (the row id has to be asked for), so here it
      // stays undefined -- and claims the field away from the inferred parent.
      if (currentUser?.id != null && fs?.uidt === 'MultipleCollaborators') {
        v = [{ id: currentUser.id, name: currentUser.name || '' }];
      }
    } else if (cfg.defaultMode === 'dynamic' && cfg.dynamicSource) {
      v = resolveDyn(cfg.dynamicSource);
    } else if (cfg.defaultValue != null && cfg.defaultValue !== '') {
      v = cfg.defaultValue;
    } else if (parentCtx?.rowId != null && fs?.link_row_table_id != null &&
               Number(fs.link_row_table_id) === Number(parentCtx.tableId)) {
      // T915: INFERRED parent-record seed. A link field pointing at the table of
      // the record this form was opened from gets that record, with no per-field
      // configuration -- same "always on, no toggle" call as the T863 filter
      // prefill. It is the last branch on purpose: any explicit default above
      // (including 'none') has already claimed the field, so this only ever
      // fills a placement the designer left unconfigured. Same
      // link_row_table_id guard as the explicit parentRecord branch, so a link
      // to some other table is never cross-wired. Empty when the form is opened
      // without a parent (plain "+", designer preview).
      v = _linkToParent(parentCtx.rowId);
    }
    if (v !== undefined) seed[t] = v;
  });
  return seed;
}
