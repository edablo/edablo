// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/FieldWidgetDisplayCfg.jsx
// T81 S7 (AUD-13 finish): the record-layout `field` widget display settings
// (form defaults T51, number/progress format, per-uidt height controls, the
// Editable toggle) + its private helpers, relocated 1:1 from DisplayTabs.jsx.
// DisplayTabs re-exports these, so importers keep working.
//
// T1220 (the maintainer, 2026-08-28): ONE component became THREE, one per tab, because
// this file was the whole setup of the `field` widget and held five unrelated
// concerns at once -- source, chrome, value metrics, write policy and link
// behaviour. FieldDataCfg -> Data Source, FieldTitleFrameCfg -> Title & frame,
// FieldWidgetDisplayCfg -> Display. They share useFieldFacts so the three
// cannot answer the same question about the same field in three ways.
import ParentFieldPick from './ParentFieldPick';   // T2742
import { takesParentValue } from '../../utils/parentLinks';
import { Filter, AlertTriangle } from 'lucide-react';
import { hasNoInlineEditor } from '../../utils/readOnlyFields';   // T1364
import { fieldLabel } from '../../utils/fieldMeta';   // T1347
import { F, FI, Seg, Toggle, IcoBtn, Ico, SetupGroup, LockedSourceRow, LockedTableRow } from './PanelPrimitives';
import { OpRoles } from './InteractionsTab';   // T1366: the shared per-operation role picker
import NumberProgressCfg from './NumberProgressCfg';
import { FRow, CommonFields } from './CommonFields';
import LinkedRecordPicker from '../FilterControl/LinkedRecordPicker';
import LinkMiniatureBuilder from './LinkMiniatureBuilder';
import LinkFilterModal from './LinkFilterModal';   // T948: same editor the table column uses
import AddLinkedOverrideCfg from './AddLinkedOverrideCfg';   // T2332
import { SingleSelectControl, FieldEditor } from '../FieldDisplay';
import { resolveFieldHeightMode, fieldHeightModePatch } from '../../utils/textSizes';
import { useAuth } from '../../context/AuthContext';   // T253 follow-up: owner-only AI suggest toggle
import { useMemo, useState, useEffect } from 'react';
import { useTranslation } from 'react-i18next';
import { publicSwitch } from '../../utils/publicFormField';   // T2744
import FilterControl from '../FilterControl';
import SearchableSelect from '../SearchableSelect';   // T1220 S1: the field picker moved in with Data Source
import { upgradeVisibleWhen } from '../../utils/formVisibility';
import { isAttachmentField } from '../../utils/fieldMeta';
import { HelpTip } from '../../help/HelpText';               // T1112: shared help registry
import { canBuild } from '../../utils/roles';   // T2416
import { useCurrentPerson } from '../../hooks/useCurrentPerson';   // T1931

// FieldWidgetDisplayCfg — single source of truth for the record-layout `field`
// widget display settings (reused by RecordLayoutDesigner, ensuring WCP parity).
// Props: c (widget config), ch (patch callback), schemaMap ({[fieldId]: field}).
// Mirror of backend router_baserow_write.READONLY_UIDT (server = source of truth) so the
// "Editable" toggle never shows for computed/read-only field types (UUID, Count,
// Password, CreatedBy/By, formulas, etc.). LinkToAnotherRecord/Links stay in this
// list for default-value gating, but the record-detail "Editable" toggle IS allowed
// for them (inline link/unlink via the cell picker -- see FieldWidget canEditLink).
// T1364: was a fourth hand-maintained copy of this list; now one shared reading.

// T51 S1b: soft, non-blocking format hint for free-text typed fields shown under
// the default-value editor (server validate.py still enforces on write).
const _RE_EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const _RE_URL = /^https?:\/\/.+/i;
const _RE_PHONE = /^[+]?[\d\s().-]{6,}$/;
const _validDefault = (uidt, v) => {
  const s = String(v).trim();
  if (uidt === 'Email') return _RE_EMAIL.test(s);
  if (uidt === 'URL') return _RE_URL.test(s);
  if (uidt === 'PhoneNumber') return _RE_PHONE.test(s);
  return true;
};

// T51 S3: dynamic ("Auto") form-field defaults resolved at open time. Mapped per
// field type; sources with runtime support: today/now (S3a), parentRecord for
// link fields (S3c -- seeds the record this form was opened from), and currentUser
// for collaborator fields (S3b -- the submitting user; server-authoritative).
const DYNAMIC_BY_UIDT = { Date: 'today', DateTime: 'now', LinkToAnotherRecord: 'parentRecord', Links: 'parentRecord', MultipleCollaborators: 'currentUser' };
const DYN_LABEL = { today: "Today's date", tomorrow: "Tomorrow's date", now: 'Current date & time', currentUser: 'Current user', parentRecord: 'Parent record', parentField: 'Field of the parent record' };

// T152: conditional field visibility -- the "Visible when" builder. A small
// FLAT AND/OR condition list, deliberately NOT FilterControl (that shape
// compiles to SQL; these rules are evaluated client-side against the live
// draft by utils/formVisibility.js and re-checked on submit by the server).
// Controllers are limited to OTHER fields present on this form; the backend
// normalize drops malformed rows and validate 422s a self-reference.
//
// T947: the rule is the SAME condition tree a view filter builds, so the builder
// is the same control (groups, AND/OR, drag, copy/paste) instead of the private
// pair of <select>s this file used to draw. What differs is the target, and that
// is expressed as props: `visibilitySafe` bounds the operators to what the two
// evaluators implement, `allowedFieldIds` / `excludeFieldIds` bound the pickable
// fields to the ones actually on this form (never the field itself).
// AI assist stays OFF here: /api/ai/nl-filter answers in the full view-filter
// vocabulary, so its date and count operators would land as conditions this
// target cannot execute.
export function VisibleWhenCfg({ c, ch, schemaMap, formFieldIds, tableId }) {
  // Read both dialects, hand the builder a tree. Memoised because a fresh object
  // on every render would restart the integrity check inside FilterControl.
  const tree = useMemo(() => upgradeVisibleWhen(c.visibleWhen, schemaMap),
    [c.visibleWhen, schemaMap]);
  // "Conditional" with nothing built yet is a UI state, not a saved one. It is
  // reset when the inspector switches field, because this component does NOT
  // remount between fields and a leftover `true` would read as "this field has a
  // rule" on a field that has none.
  const [armed, setArmed] = useState(false);
  useEffect(() => { setArmed(false); }, [c.fieldId]);
  const conditional = !!tree || armed;
  const controllers = (formFieldIds || []).filter(fid => fid !== c.fieldId && schemaMap[fid]);
  const put = next => ch({ visibleWhen: (next && next.conditions && next.conditions.length) ? next : undefined });
  return (
    <div className="pt-2 border-t border-line space-y-2">
      <div className="flex items-center justify-between">
        <span className="text-xs font-medium text-fg-muted">Visible</span>
        <Seg value={conditional ? 'cond' : 'always'}
          onChange={v => {
            if (v === 'cond') setArmed(true);
            else { setArmed(false); put(undefined); }
          }}
          options={[{ value: 'always', label: 'Always' }, { value: 'cond', label: 'Conditional' }]} />
      </div>
      {conditional && !controllers.length && (
        <p className="text-xs text-fg-faint">Conditions reference other fields of this form. Add another field first.</p>
      )}
      {conditional && controllers.length > 0 && (
        <FilterControl
          tableId={tableId}
          value={tree || undefined}
          onChange={put}
          allowedFieldIds={controllers}
          excludeFieldIds={[c.fieldId]}
          visibilitySafe
          aiAssist={false}
          toolbarLabel="Conditions" />
      )}
    </div>
  );
}

// T1220 S2: was a closure inside the one big component. The Editable toggle
// (record detail) and the form-field Editable/Locked toggle now live in two
// different tabs, and both own these two sub-toggles -- so the rows become a
// module-level helper rather than a second copy on either side.
// T1366: each row is toggle + ROLE list, the pair the `linked` widget's panel
// has had since T1241 -- until now this one offered only the toggle, so the same
// operation on the same link could be narrowed by role in one panel and not in
// the other. The role badge is the shared `OpRoles` (canonical RolePicker,
// writes `<key>Perms` = {visibleTo, ownerOnly}), NOT the whole shared `OpRow`:
// these two toggles carry the `collapse` rule below, which OpRow's plain
// on/off cannot express. Shown only while the operation is ON, exactly as OpRow
// does it -- a role list under a disabled operation would restrict nothing.
function linkOpsRows(c, ch, offPatch) {
  const collapse = { allowLink: undefined, allowUnlink: undefined, ...offPatch };
  const linkOn = c.allowLink !== false;
  const unlinkOn = c.allowUnlink !== false;
  return (
    <>
      <div className="flex items-center justify-between pl-3">
        <span className="text-xs font-medium text-fg-muted">Link</span>
        <div className="flex items-center gap-2">
          {linkOn && <OpRoles c={c} ch={ch} row={{ permKey: 'allowLinkPerms' }} />}
          <Toggle checked={linkOn}
            onChange={v => ch(v ? { allowLink: undefined }
              : (c.allowUnlink === false ? collapse : { allowLink: false }))} />
        </div>
      </div>
      <div className="flex items-center justify-between pl-3">
        <span className="text-xs font-medium text-fg-muted">Unlink</span>
        <div className="flex items-center gap-2">
          {unlinkOn && <OpRoles c={c} ch={ch} row={{ permKey: 'allowUnlinkPerms' }} />}
          <Toggle checked={unlinkOn}
            onChange={v => ch(v ? { allowUnlink: undefined }
              : (c.allowLink === false ? collapse : { allowUnlink: false }))} />
        </div>
      </div>
      <p className="text-2xs text-fg-faint leading-snug px-0.5 pl-3 -mt-1">Whether this placement may attach records, detach them, or only one of the two, and which roles may do it. Turning both off makes the field read-only.</p>
    </>
  );
}

// T1220: the derived facts every half of this panel needs. The one big
// component became three (Data Source / Title & frame / Display) and each
// asks the same questions of the same field, so the answers stay in ONE
// place rather than being recomputed three ways.
function useFieldFacts(c, schemaMap) {
  const uidt = schemaMap[c.fieldId]?.uidt ?? '';
  const isReadOnly = hasNoInlineEditor(uidt);
  const isLink = uidt === 'Links' || uidt === 'LinkToAnotherRecord';
  // T747: an image field in a record layout is not always a native Attachment --
  // a Lookup/Formula whose element type is a file carries the backend flag
  // `attachment_lookup` (router_baserow_schema.py) and FieldWidget.jsx renders it
  // through the SAME attachment branch (isAttachment there is the identical
  // predicate), header action icons included. Gating this panel on uidt alone
  // left those icons without any switch: attachDisplayMode / attachUserSwitch /
  // attachShowFileName / attachAllowExpand were dead keys for lookups.
  const isAttachmentLike = isAttachmentField(schemaMap[c.fieldId]);
  const linkTableId = schemaMap[c.fieldId]?.link_row_table_id ?? null;   // T253: target table for the picker-card builder
  // T948: LOCAL picker filter for THIS placement (form field / record-detail
  // field), stored as config.linkFilter and AND-combined server-side with the
  // field's GLOBAL field_meta.linkFilter -- global superordinate, local can only
  // narrow. Same editor and same stored shape as the table column's "Set filter"
  // (ColumnSettingsPopover), deliberately: three surfaces, one filter UI.
  const [linkFilterOpen, setLinkFilterOpen] = useState(false);
  const _lf = c.linkFilter;
  const hasLinkFilter = !!(_lf && Array.isArray(_lf.conditions) && _lf.conditions.length);
  const linkFilterCount = hasLinkFilter ? _lf.conditions.length : 0;
  const { user } = useAuth();
  const mayBuild = canBuild(user);   // T2416: owner or designer (AI suggest is a builder setting)   // T253 follow-up: same gate LinkedWidgetConfig puts on AI suggest
  const dynSource = DYNAMIC_BY_UIDT[uidt] || null;
  const fromParent = takesParentValue(uidt);   // T2742
  const hasDynamic = !!dynSource || fromParent;
  const isDynamic = hasDynamic && c.defaultMode === 'dynamic';
  const aligns = [{v:'left',ico:Ico.alignL,t:'Left'},{v:'center',ico:Ico.alignC,t:'Centre'},{v:'right',ico:Ico.alignR,t:'Right'}];
  // T267: ONE height mode for every field type (was three per-type rows gated to
  // text/attachment/chips; the rest had no control at all and clamp-scrolled).
  const hMode = resolveFieldHeightMode(c);
  // T909: link and unlink as separate permissions under whichever Editable toggle
  // applies (form: !locked, record detail: config.editable). Absent key = allowed,
  // so nothing already designed changes; turning one off writes an explicit false.
  //
  // T921: turning off the LAST one standing collapses the whole thing instead of
  // leaving Editable on over a field that can do nothing (FieldWidget falls through
  // to its read-only branch once neither op is permitted -- the panel used to claim
  // otherwise). `offPatch` is how the caller says "not editable" in its own dialect:
  // locked on a form, editable:false in a record layout. Both sub-flags reset to
  // absent at the same time, so switching Editable back on returns a clean
  // both-allowed field rather than one that is instantly contradictory again.
  return { uidt, isReadOnly, isLink, isAttachmentLike, linkTableId, linkFilterOpen, setLinkFilterOpen,
    hasLinkFilter, linkFilterCount, mayBuild, dynSource, fromParent, hasDynamic, isDynamic, aligns, hMode };
}

// T1220 (the maintainer, 2026-08-28): "Title & frame" holds the title, the description
// and the frame -- for EVERY widget type, which is what navConfig already calls
// it ("the RARE shared tab"). Until this ticket the `field` widget kept its
// whole setup here, because it was the one type that never got the tab split
// T1048 / T1053 / T1078 gave the others: `data` and `view_display` rendered
// greyed, so the source picker, the value metrics and the link controls had
// nowhere else to go.
export function FieldTitleFrameCfg({ c = {}, ch, schemaMap = {} }) {
  return (
    <div className="space-y-3">
      {/* Mirrors FieldWidget's label chain (config.title > config.label >
          field_meta displayLabel > field.title): the placeholder shows what an
          empty title will actually render as, so grey text in the box is a true
          preview and not a guess. */}
      <CommonFields c={c} ch={ch} showLabelLayout
        titlePlaceholder={fieldLabel(schemaMap[c.fieldId]) || undefined} />   {/* T1347 */}
    </div>
  );
}

// T2479: a locked field with a value is left off the public page unless asked for.
// T2744: so is, on a link that updates one record, a field the public page cannot edit.
function PublicSwitchRow({ pub, ch, t }) {
  return (
    <>
      <div className="flex items-center justify-between">
        <span className="text-xs font-medium text-fg-muted">Show on public form</span>
        <Toggle checked={pub.on} onChange={v => ch({ showLocked: v })} />
      </div>
      {pub.readOnlyThere && (
        <p className="text-2xs text-fg-faint leading-snug px-0.5 -mt-1">{t('publicSwitch.readOnlyThere')}</p>
      )}
    </>
  );
}

// T1220 S1: the field widget's Data Source. T1078 settled the concept for the
// record rail -- "the link picker IS this widget's data source" -- and `field`
// is simply the type that never followed. The two rows the host FIXES are shown
// GREYED rather than omitted (LockedSourceRow): a tab that renders only the one
// picker you may touch never says what the value is bound to, and until now
// nothing explained where the Views/Columns tabs suddenly get another table's
// columns from. The form-field group (Required / Default) comes here too: it
// answers what VALUE the field carries, not how it is drawn.
export function FieldDataCfg({ c = {}, ch, schemaMap = {}, isForm = false, publicOptIn = true, tableId = null, formFieldIds = [], fieldOpts = [], hostTableLabel = null }) {
  const { uidt, isReadOnly, isLink, dynSource, fromParent, hasDynamic, isDynamic } = useFieldFacts(c, schemaMap);
  const f = schemaMap[c.fieldId];
  const { t } = useTranslation('wcp');
  const pub = publicSwitch(c, f, publicOptIn);   // T2744
  const targetTableId = f?.link_row_table_id ?? f?.lookup_link_target_table_id ?? null;
  // T1931: a link can also be filled with the signed-in person, but only when it
  // points at the People table. Otherwise the option stays visible, greyed.
  const person = useCurrentPerson(isForm && isLink);
  const linksToPeople = person?.tableId != null && Number(person.tableId) === Number(targetTableId);
  return (
    <div className="space-y-3">
      {hostTableLabel
        ? <LockedSourceRow label="Table" value={hostTableLabel}
            reason="Fixed: this widget always reads the record it is mounted on." />
        : <LockedTableRow tableId={tableId}
            reason="Fixed: this widget always reads the record it is mounted on." />}
      {/* T68 S5: tombstone for a field widget whose field was deleted. The live
          schemaMap is authoritative (same source as the resolver's C1); a missing
          entry means the field no longer exists. Re-point = pick a live field in
          the picker below; Remove = the header trash. Moved here from
          WidgetInspector with the picker it belongs to. */}
      {c.fieldId && !schemaMap?.[c.fieldId] && (
        <div className="rounded-lg border border-amber-300 bg-amber-50 p-2.5 flex items-start gap-2">
          <AlertTriangle size={14} className="text-amber-600 shrink-0 mt-0.5" />
          <div className="text-2xs leading-relaxed text-amber-800">
            <span className="font-semibold">This field no longer exists.</span>{' '}
            {(c.title || c.label || c.lastKnownTitle)
              ? <>Last known as &ldquo;{c.title || c.label || c.lastKnownTitle}&rdquo;. </>
              : null}
            Pick a live field below to re-point it, or delete this widget.
          </div>
        </div>
      )}
      <F label="Field">
        <SearchableSelect value={String(c.fieldId ?? '')} onChange={v => ch({ fieldId: v, ...(isForm && c.showLocked === undefined ? { showLocked: false } : {}) })}
          options={(fieldOpts ?? []).map(o => (o.value === '' ? o : { ...o, value: String(o.value) }))}
          placeholder="Search field" />
      </F>
      {targetTableId != null && (
        <LockedTableRow tableId={targetTableId} label="Target table"
          reason="Derived from the field above — the rows this link points at." />
      )}
      {isForm && isReadOnly && !isLink && pub.has && (
        <div className="pt-2 border-t border-line space-y-2">
          <div className="text-xs font-medium text-fg-muted uppercase tracking-wide">Form field</div>
          <PublicSwitchRow pub={pub} ch={ch} t={t} />
        </div>
      )}
      {isForm && (!isReadOnly || isLink) && (
        <div className="pt-2 border-t border-line space-y-2">
          <div className="text-xs font-medium text-fg-muted uppercase tracking-wide">Form field</div>
          <div className="flex items-center justify-between">
            <span className="text-xs font-medium text-fg-muted">Required</span>
            <Toggle checked={!!c.required} onChange={v => ch({ required: v || undefined })} />
          </div>
          {/* T51 S1 + T896: ONE Editable toggle, on by default, sitting in the same
              row shape as Required above it (was a two-chip Editable/Locked Seg).
              Toggle on is the absence of the flag -- config.locked stays undefined --
              so the stored shape is unchanged and old forms need no migration.
              Off (locked) renders the field read-only in the form (no input frame,
              S2) but still submits its default value; the default-value editor
              below stays usable so the owner can set what a locked field sends. */}
          <div className="flex items-center justify-between">
            <span className="text-xs font-medium text-fg-muted">Editable</span>
            <Toggle checked={!c.locked} onChange={v => ch(pub.lock(!v))} />
          </div>
          {pub.has && <PublicSwitchRow pub={pub} ch={ch} t={t} />}
          {isLink && !c.locked && linkOpsRows(c, ch, pub.lock(true))}
          {/* T915: THREE default modes, not two. "None" exists because an unset
              default and a deliberately-empty field used to be the same stored
              state, which left no way to opt a field out of the inferred prefill
              (parent record / active filter). Static with no value still means
              "unconfigured" and stays open to inference; None closes it. */}
          <div className="flex items-center justify-between">
            <span className="text-xs font-medium text-fg-muted">Default</span>
            <Seg value={c.defaultMode === 'none' ? 'none' : isDynamic ? 'dynamic' : 'static'}
              onChange={v => v === 'dynamic'
                ? ch({ defaultMode: 'dynamic', dynamicSource: dynSource || 'parentField', defaultValue: undefined })
                : v === 'none'
                ? ch({ defaultMode: 'none', dynamicSource: undefined, parentFieldId: undefined, defaultValue: undefined })
                : ch({ defaultMode: undefined, dynamicSource: undefined, parentFieldId: undefined })}
              options={[
                { value: 'static', label: 'Static' },
                ...(hasDynamic ? [{ value: 'dynamic', label: 'Auto' }] : []),
                { value: 'none', label: 'None' },
              ]} />
          </div>
          {c.defaultMode === 'none' && (
            <p className="text-2xs text-fg-faint leading-snug px-0.5 -mt-1">Always opens empty. Keeps the field out of prefill from the record the form was opened from, or from the view's active filters.</p>
          )}
          {isDynamic && (
            <F label="Auto value">
              {isLink ? (
                <Seg value={c.dynamicSource} onChange={v => ch({ dynamicSource: v })}
                  options={[
                    { value: 'parentRecord', label: DYN_LABEL.parentRecord },
                    { value: 'currentUser', label: 'Signed-in person', disabled: !linksToPeople && c.dynamicSource !== 'currentUser' },
                  ]} />
              ) : fromParent && dynSource ? (
                <Seg value={c.dynamicSource} onChange={v => ch({ dynamicSource: v, parentFieldId: undefined })}
                  options={[dynSource, ...(uidt === 'Date' ? ['tomorrow'] : []), 'parentField'].map(v => ({ value: v, label: DYN_LABEL[v] }))} />
              ) : (
                <div className="text-xs text-fg-muted px-2 py-1.5 border border-line rounded-lg bg-canvas">{DYN_LABEL[c.dynamicSource] || c.dynamicSource}</div>
              )}
              {c.dynamicSource === 'parentField' && (
                <ParentFieldPick schemaMap={schemaMap} uidt={uidt} value={c.parentFieldId} onChange={v => ch({ parentFieldId: v || undefined })} />
              )}
              {isLink && person && !linksToPeople && (
                <p className="text-xs text-fg-faint">{person.tableId == null
                  ? 'Signed-in person needs a People table. The owner sets it in Workspace, Roles, Row visibility.'
                  : 'Signed-in person works only for a link to the People table.'}</p>
              )}
              {c.dynamicSource === 'parentRecord' && (
                <p className="text-xs text-fg-faint">Links the record this form was opened from, such as the parent behind a linked "+ New record" button.
                  A link to another table takes the record that the parent links to there, if the parent has exactly one such link.
                  Empty when the form is opened on its own.</p>
              )}
              {c.dynamicSource === 'currentUser' && (
                <p className="text-xs text-fg-faint">Sets this field to the person creating the record. Filled by the server on submit, so it cannot be faked.{f?.link_row_table_id != null && ' An account that is not in the People table picks a person by hand.'}</p>
              )}
            </F>
          )}
          {!isDynamic && c.defaultMode !== 'none' && <F label="Default value">
            {/* T51 S1b: the default-value editor IS the field's real editor, bound
                to config.defaultValue. Selects read their options from the table
                (chips); duration/date/number/etc. reuse the same control as filling
                the field, so seed -> render -> submit stay consistent. */}
            {isLink
              ? <LinkedRecordPicker tableId={tableId} fieldId={c.fieldId}
                  value={JSON.stringify(c.defaultValue ?? [])}
                  onChange={s => { let a = []; try { a = JSON.parse(s || '[]'); } catch {} ch({ defaultValue: a.length ? a : undefined }); }} />
              : uidt === 'SingleSelect'
              ? <SingleSelectControl field={schemaMap[c.fieldId]} value={c.defaultValue ?? null} editable
                  onChange={v => ch({ defaultValue: (v == null || v === '') ? undefined : v })} />
              : (uidt === 'Boolean' || uidt === 'Checkbox')
              ? <label className="flex items-center gap-2 text-xs text-fg-muted"><Toggle checked={c.defaultValue === true} onChange={v => ch({ defaultValue: v ? true : undefined })} />{c.defaultValue === true ? 'Checked' : 'Unchecked'}</label>
              : <FieldEditor field={schemaMap[c.fieldId]} value={c.defaultValue ?? null}
                  onChange={v => ch({ defaultValue: (v == null || v === '' || (Array.isArray(v) && v.length === 0)) ? undefined : v })}
                  onCommit={v => ch({ defaultValue: (v == null || v === '' || (Array.isArray(v) && v.length === 0)) ? undefined : v })} />
            }
          </F>}
          {['Email','URL','PhoneNumber'].includes(uidt) && c.defaultValue && !_validDefault(uidt, c.defaultValue) && (
            <p className="text-xs text-amber-600">That doesn't look like a valid {uidt === 'URL' ? 'URL' : uidt === 'Email' ? 'email address' : 'phone number'}.</p>
          )}
          {/* T51 S1: client mirror of the S0 backend invariant -- a locked field
              with nothing to submit is rejected on save (422). Warn early. */}
          {c.locked && !isDynamic && (c.defaultValue == null || c.defaultValue === ''
            || (Array.isArray(c.defaultValue) && c.defaultValue.length === 0)) && (
            <p className="text-xs text-red-500">A locked field needs a default value — it has nothing to submit otherwise.</p>
          )}
            </div>
      )}
    </div>
  );
}

// T1220 S2/S3: everything about HOW the value is drawn, which is what the tab
// labelled "Display" (nav id `view_display`) means for every other widget type.
// The groups are named and always in this order (S4) so the tab reads the same
// whichever field opened it; a group whose controls do not exist for the chosen
// FIELD TYPE is absent rather than greyed -- that is the boundary of the T1123
// rule, which covers sections disabled by the HOST, not properties the type
// simply does not have (greying those would promise something with nothing
// behind it).
export function FieldWidgetDisplayCfg({ c = {}, ch, schemaMap = {}, isForm = false, tableId = null }) {
  const { uidt, isReadOnly, isLink, isAttachmentLike, linkTableId, linkFilterOpen, setLinkFilterOpen,
    hasLinkFilter, linkFilterCount, mayBuild, aligns, hMode } = useFieldFacts(c, schemaMap);
  return (
    <div className="space-y-3">
      <SetupGroup label="Value">
        <FRow label="Value size">
          <Seg value={c.size ?? 'default'} onChange={v => ch({ size: v })} options={[
            {value:'xsmall',label:'XS'},{value:'default',label:'S'},{value:'large',label:'M'},{value:'xlarge',label:'L'},{value:'xxlarge',label:'XL'},
          ]} />
        </FRow>
        {uidt !== 'SingleSelect' && (
        <FRow label="Value align">
          <div className="flex items-center justify-end gap-0.5">
            {aligns.map(a => (<IcoBtn key={a.v} ico={a.ico} active={(c.valueAlign ?? 'left') === a.v} onClick={() => ch({ valueAlign: a.v })} title={a.t} sq />))}
          </div>
        </FRow>
        )}
        {/* T267: ONE Height control for EVERY field type (writes the unified
            heightMode + clears the legacy per-type keys via fieldHeightModePatch;
            resolveFieldHeightMode reads legacy 'fixed' back, so old layouts show
            their real state). Auto (default) = the cell hugs label+content and the
            page scrolls; Fixed = designer-set grid h, content scrolls inside.
            A height drag on an Auto field in the canvas flips it to Fixed too
            (InterfaceCanvas onResizeStop) -- this row is the way back to Auto. */}
        <FRow label="Height">
          <Seg value={hMode}
            onChange={v => ch(fieldHeightModePatch(v))}
            options={[{ value: 'auto', label: 'Auto' }, { value: 'fixed', label: 'Fixed' }]} />
        </FRow>
        {(uidt === 'LongText' || (isAttachmentLike && hMode === 'fixed')) && (
          <F label="Bottom gap (px)">
            <FI value={c.bottomGap ?? ''} onChange={v => ch({ bottomGap: v === '' ? undefined : Math.max(0, parseInt(v, 10) || 0) })} placeholder="0" type="number" />
            <p className="text-xs text-fg-faint mt-1">Lifts the box bottom so it can line up with the fields beside it.</p>
          </F>
        )}
        {['Number','Decimal','Currency','Percent','FormulaNumber'].includes(uidt) && (
          <div className="pt-2 border-t border-line space-y-2">
            <div className="text-xs font-medium text-fg-muted uppercase tracking-wide">Number format</div>
            {/* Number FORMAT (prefix/suffix/decimals/separator) is global on the
                field -- edit it in "Edit field...". Only the progress-bar display
                stays per-placement (E18-S1 parity). */}
            <NumberProgressCfg c={c} ch={ch} />
          </div>
        )}
        {uidt === 'SingleSelect' && (<>
          <F label="Chip style">
            <Seg value={c.selectStyle ?? 'chip'} onChange={v => ch({ selectStyle: v })} options={[
              {value:'chip',label:'Chip'},{value:'filled',label:'Filled'},
            ]} />
          </F>
          <F label="Display">
            <Seg value={c.selectMode ?? 'dropdown'} onChange={v => ch({ selectMode: v })} options={[
              {value:'dropdown',label:'Dropdown'},{value:'list',label:'List'},
            ]} />
          </F>
        </>)}
        {/* T2031: same `selectMode` key for MultiSelect, plus 'chips' (toggle chips
            in one wrap row) -- multi-only, a single select has no use for it. */}
        {uidt === 'MultiSelect' && (
          <F label="Display">
            <Seg value={c.selectMode ?? 'dropdown'} onChange={v => ch({ selectMode: v })} options={[
              {value:'dropdown',label:'Dropdown'},{value:'list',label:'List'},{value:'chips',label:'Chips'},
            ]} />
          </F>
        )}
        {/* T2031: layout of the SELECTED chips -- dropdown only; list/chips show
            every option anyway. */}
        {uidt === 'MultiSelect' && (c.selectMode ?? 'dropdown') === 'dropdown' && (
          <F label="Values">
            <Seg value={c.valueLayout ?? 'inline'} onChange={v => ch({ valueLayout: v })} options={[
              {value:'inline',label:'Side by side'},{value:'stacked',label:'Stacked'},
            ]} />
          </F>
        )}
      </SetupGroup>
      {(!isReadOnly || isLink) && !isForm && (
        <SetupGroup label="Editing">
          {/* T51 S1: in forms, field editability is driven by the Editable/Locked
              control in the "Form field" block above (config.locked). This
              record-detail toggle is hidden there to avoid two competing controls. */}
            {/* T1367: the toggle answered "is this placement editable at all",
                never "by WHICH role" -- the only role axis for writes was the
                global field_meta.editRoles ("Editable by roles"). The badge is
                the same shared OpRoles the Link / Unlink rows use, writing
                `editablePerms` next to `editable`.
                READ THE CONTRACT BEFORE TRUSTING IT (the maintainer's decision, 2026-09-04):
                this layer is PRESENTATIONAL, exactly like the toggle it sits on.
                The server applies it only when the write names its widget, so a
                PATCH sent without page/widget context is NOT refused by it --
                the boundary for writes stays the GLOBAL editRoles, which every
                row write runs through (_reject_hidden_write). Narrowing here
                shapes the UI; it does not seal the field. Making it a real
                boundary would mean refusing context-less writes, which today
                would break global Ctrl+Z among others -- see the ticket. */}
            <div className="flex items-center justify-between pt-1">
              <span className="text-xs font-medium text-fg-muted">Editable</span>
              <div className="flex items-center gap-2">
                {c.editable === true && <OpRoles c={c} ch={ch} row={{ permKey: 'editablePerms' }} />}
                <Toggle checked={c.editable === true} onChange={v => ch({ editable: v })} />
              </div>
            </div>
            {isLink && c.editable === true && linkOpsRows(c, ch, { editable: false })}
        </SetupGroup>
      )}
      {isLink && (
        <SetupGroup label="Linked records">
          {/* T253: link-picker style for THIS placement, mirroring the control the
              table column (ColumnSettingsPopover) and the Linked-view widget
              (LinkedWidgetConfig) already have. 'list' is the default, so existing
              layouts keep their current picker untouched; 'miniatures' swaps the
              rows for MiniatureCards and reveals the SAME card arranger
              (LinkMiniatureBuilder -> CardContentCfg) used everywhere else.

              T923: forms used to be excluded here, on the grounds that "the link
              control is the default-value editor, not a runtime picker". T906 made
              that false -- a form now places a real link field with a real picker,
              and LinkedRecordPicker was written for exactly that host (its own
              comment: the record "is still being COMPOSED (create form -- no row id
              yet)"). Same stale-guard shape as T906 itself. */}
            {/* T750: named "Link picker", not "Picker" -- it is the LINKING dialog's
                look, a different axis from the Views bar above (which chooses how the
                already-linked rows render). Both offer List/Cards, so the bare word
                read as one setting duplicated in two places. */}
            <F label="Link picker">
              <Seg value={c.linkDisplay || 'list'}
                onChange={v => ch({ linkDisplay: (v && v !== 'list') ? v : undefined })}
                options={[{ value: 'list', label: 'List' }, { value: 'miniatures', label: 'Cards' }]} />
            </F>
            <p className="text-2xs text-fg-faint leading-snug px-0.5 -mt-1">How rows look in the dialog you pick them from.</p>
            {/* T923: the OTHER axis -- how the rows already linked look in the FIELD.
                Deliberately its own key rather than a second meaning for linkDisplay
                above: widening that one would have silently turned every placement
                that picked Cards for the DIALOG into cards in the field as well. The
                card DESIGN is shared (linkMiniatureConfig, built once below), only
                the two on/off switches are separate. */}
            <F label="Linked records">
              <Seg value={c.linkValueDisplay === 'cards' ? 'cards' : 'chips'}
                onChange={v => ch({ linkValueDisplay: v === 'cards' ? 'cards' : undefined })}
                options={[{ value: 'chips', label: 'Chips' }, { value: 'cards', label: 'Cards' }]} />
            </F>
            <p className="text-2xs text-fg-faint leading-snug px-0.5 -mt-1">How the linked rows look in the field itself.</p>
            {/* T253 follow-up: owner-only, mirroring LinkedWidgetConfig verbatim
                (same copy, same undefined-when-off write). FieldWidget already read
                config.aiSuggest; this is the control that can finally set it. The
                server re-checks the toggle on /api/ai/article-suggest, so the gate
                here is about who gets to spend, not about security. */}
            {mayBuild && (
              <F label="AI suggest">
                <div className="flex items-center gap-2">
                  <Toggle checked={c.aiSuggest === true} onChange={v => ch({ aiSuggest: v ? true : undefined })} />
                  <span className="text-2xs text-fg-faint leading-snug">Search fallback<HelpTip id="link.pickerSearchAi" /></span>
                </div>
              </F>
            )}
            {/* T948: which target rows this placement may OFFER -- a different axis
                again from the two display switches above. Reuses LinkFilterModal
                (FilterControl against the target table), the same editor the table
                column has had since T101-S6; on a form or a record layout the
                filter was previously settable NOWHERE, even though the server has
                been reading config.linkFilter all along. Already-linked rows stay
                visible even when they stop matching (the picker sends `keep`). */}
            {linkTableId && (<>
              <F label="Picker filter">
                <button type="button" onClick={() => setLinkFilterOpen(true)}
                  title="Narrow which records can be picked HERE (ANDed with the field's global picker filter)"
                  className={'flex items-center gap-1.5 px-2 py-1 text-xs rounded-lg border transition-colors hover:border-accent/60 '
                    + (hasLinkFilter ? 'text-accent border-accent' : 'border-line text-fg-muted')}>
                  <Filter size={12} />{hasLinkFilter ? `Filtered \u00b7 ${linkFilterCount}` : 'Set filter'}
                </button>
              </F>
              <p className="text-2xs text-fg-faint leading-snug px-0.5 -mt-1">Only matching records can be picked here. The field&apos;s global filter (Edit field…) still applies on top.</p>
              {linkFilterOpen && (
                <LinkFilterModal tableId={linkTableId} sourceTableId={tableId}
                  value={c.linkFilter}
                  fieldTitle={schemaMap[c.fieldId]?.title || 'Linked records'}
                  onChange={v => ch({ linkFilter: (v && Array.isArray(v.conditions) && v.conditions.length) ? v : undefined })}
                  onClose={() => setLinkFilterOpen(false)} />
              )}
            </>)}
            {/* T2332: who may create a NEW record from this picker HERE. The field
                holds the default; this placement can only narrow it. */}
            <F label="+ New record">
              <AddLinkedOverrideCfg field={schemaMap[c.fieldId]} value={c.addLinked}
                onChange={v => ch({ addLinked: v })} />
            </F>
            {/* T923: one arranger for both axes -- shown as soon as either wants cards. */}
            {(c.linkDisplay === 'miniatures' || c.linkValueDisplay === 'cards') && linkTableId && (
              <LinkMiniatureBuilder tableId={linkTableId} value={c.linkMiniatureConfig}
                onChange={mc => ch({ linkMiniatureConfig: mc })} />
            )}
        </SetupGroup>
      )}
      {isAttachmentLike && (
        <SetupGroup label="Attachments">
            <F label="Display">
              <Seg value={c.attachDisplayMode ?? 'thumbnails'} onChange={v => ch({ attachDisplayMode: v })} options={[
                {value:'thumbnails',label:'Thumbnails'},{value:'list',label:'List'},
              ]} />
            </F>
            <div className="flex items-center justify-between pt-1">
              <span className="text-xs font-medium text-fg-muted">User can switch view</span>
              <Toggle checked={!!c.attachUserSwitch} onChange={v => ch({ attachUserSwitch: v })} />
            </div>
            <div className="flex items-center justify-between pt-1">
              <span className="text-xs font-medium text-fg-muted">Show file name</span>
              <Toggle checked={!!c.attachShowFileName} onChange={v => ch({ attachShowFileName: v })} />
            </div>
            {/* Default ON (undefined -> true) so existing widgets keep the expand
                button visible without needing a migration; only an explicit
                attachAllowExpand:false hides it. Mirror in FieldWidget.jsx. */}
            <div className="flex items-center justify-between pt-1">
              <span className="text-xs font-medium text-fg-muted">Allow expand</span>
              <Toggle checked={c.attachAllowExpand !== false} onChange={v => ch({ attachAllowExpand: v ? undefined : false })} />
            </div>
        </SetupGroup>
      )}
    </div>
  );
}
