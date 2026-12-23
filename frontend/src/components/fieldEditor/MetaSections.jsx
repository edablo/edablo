// SPDX-License-Identifier: AGPL-3.0-or-later
// components/fieldEditor/MetaSections.jsx — T81-S0: cross-cutting field_meta
// sections extracted verbatim from FieldEditorModal.jsx. Constraints, the two
// "+New from picker" sections (link_row / select), the GLOBAL picker filter and
// the Panel-display block. All state lives in the orchestrator; every section
// self-gates on `type` and returns null when it does not apply, so the parent
// mounts them unconditionally (stable hook order).
import Spinner from '../Spinner';
import FilterControl from '../FilterControl';
import { permsFromRoleList, roleListFromPerms } from '../../utils/roles';   // T920 adapters
import { RolePicker } from '../widgetConfig/PanelPrimitives';   // T920/T1099: the ONE role picker
import FieldTransitionsPanel from './FieldTransitionsPanel';   // T1756: one editor, two homes (see its header)
import { Check } from './bits';
import { lblCls, lblHeadCls, inputCls, REQUIRED_UI_TYPES, UNIQUE_UI_TYPES } from './catalog';
import { Select } from '../FieldPrimitives';   // T1170: searchable past SEARCH_MIN
import { progressFillColor, PROGRESS_PALETTE } from '../../utils/progressColor';
import { categoricalTone } from '../../utils/categoricalColors';
import { HelpTip, HelpNote } from '../../help/HelpText';   // T1112: shared help registry

// Predefined-colour swatch row for the progress start/end pick. A current-colour
// chip precedes the palette so an off-palette (custom) stored hex stays visible.
function PaletteRow({ value: stored, onPick }) {
  const value = categoricalTone(stored);   // T954: shown as the bar draws it
  const cur = (value || '').toLowerCase();
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
      <span style={{ width: 18, height: 18, borderRadius: 'calc(8px * var(--radius-factor, 1))', background: value, border: '1px solid var(--surface-2)', flexShrink: 0 }} />
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4 }}>
        {PROGRESS_PALETTE.map(hex => {
          const on = cur === hex.toLowerCase();
          return (
            <button key={hex} type="button" title={hex} onClick={() => onPick(hex)}
              style={{ width: 18, height: 18, borderRadius: 'calc(8px * var(--radius-factor, 1))', background: hex, cursor: 'pointer', padding: 0,
                border: on ? '2px solid var(--fg)' : '1px solid var(--surface-2)' }} />
          );
        })}
      </div>
    </div>
  );
}

// T101-S2: role allowlist for the "+New" affordance (select option OR linked
// record). Owner-only to set (security gate, like Visible to roles); empty ==
// everyone may add. Rendered inside both the link and select +New sections.
// T1916 (tester #11): label ABOVE a full-width role field, help under it -- the
// same block the two global gates below use. The badge beside the label was
// easy to miss and showed only "x/y".
export function AddRolePicker({ canRoleAccess, addRoles, onToggle }) {
  if (!canRoleAccess) return null;
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 5, paddingLeft: 24 }}>
      <span className={lblCls}>Roles allowed to add</span>
      <RolePicker variant="field" title="Roles allowed to add" value={permsFromRoleList(addRoles)}
        onChange={(p) => onToggle(roleListFromPerms(p))} />
      <HelpNote id="field.newOptionRoles" />
    </div>
  );
}

// Constraints — E18-S4 + T7-S3: panel-side required / unique / numeric range (create + edit)
export function ConstraintsSection({ type, fieldPrimary,
  requiredCstr, setRequiredCstr, uniqueCstr, setUniqueCstr,
  rangeMin, setRangeMin, rangeMax, setRangeMax }) {
  if (!((REQUIRED_UI_TYPES.has(type) && !fieldPrimary) || UNIQUE_UI_TYPES.has(type) || type === 'number')) return null;
  return (
    <div style={{ borderTop: '1px solid var(--surface-2)', paddingTop: 12, display: 'flex', flexDirection: 'column', gap: 10 }}>
      <span className={lblHeadCls}>Constraints</span>
      {REQUIRED_UI_TYPES.has(type) && !fieldPrimary && (
        <div style={{ display: 'flex', alignItems: 'center', gap: 3 }}>
          <Check checked={requiredCstr} onChange={setRequiredCstr} label="Required (everywhere)" />
          <HelpTip id="field.required" />
        </div>
      )}
      {UNIQUE_UI_TYPES.has(type) && (
        <div style={{ display: 'flex', alignItems: 'center', gap: 3 }}>
          <Check checked={uniqueCstr} onChange={setUniqueCstr} label="Unique (everywhere)" />
          <HelpTip id="field.unique" />
        </div>
      )}
      {type === 'number' && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
          <span className={lblCls}>Allowed range <span style={{ fontWeight: 400, textTransform: 'none' }}>(everywhere)</span></span>
          <div style={{ display: 'flex', gap: 10 }}>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 4, flex: 1 }}>
              <span className="text-2xs text-fg-faint">Min</span>
              <input type="number" value={rangeMin} onChange={e => setRangeMin(e.target.value)} placeholder="—" className={inputCls} />
            </div>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 4, flex: 1 }}>
              <span className="text-2xs text-fg-faint">Max</span>
              <input type="number" value={rangeMax} onChange={e => setRangeMax(e.target.value)} placeholder="—" className={inputCls} />
            </div>
          </div>
          <span className="text-2xs" style={{ color: 'var(--fg-faint)' }}>
            Numbers outside this range are rejected. Leave a box empty for no bound on that end.
          </span>
        </div>
      )}
    </div>
  );
}

// Progress bar — GLOBAL per-field appearance (colours + max reference). The bar
// fill is interpolated HSL start->end by value/max; empty boxes == default
// red->green / 100. Whether a placement shows a bar is a per-widget choice
// (bar / value / bar+value) — this only defines how the bar looks.
export function ProgressBarSection({ type, formulaNumeric = false, progressMax, setProgressMax,
  progressStart, setProgressStart, progressEnd, setProgressEnd }) {
  // Show only for a real number field, or a formula/rollup/count/lookup whose
  // RESULT is numeric (same gate as the number-format panel). A text formula
  // (e.g. an ID concat) shows no progress options.
  if (type !== 'number' && !formulaNumeric) return null;
  return (
    <div style={{ borderTop: '1px solid var(--surface-2)', paddingTop: 12, display: 'flex', flexDirection: 'column', gap: 8 }}>
      <span className={lblHeadCls}>Progress bar</span>
      <span className="text-2xs text-fg-faint">
        How this field looks when a widget shows it as a bar. Each widget picks bar / value / bar + value.
      </span>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 3, maxWidth: 220 }}>
        <span className="text-2xs text-fg-faint">Max (= 100%)</span>
        <input type="number" value={progressMax} onChange={e => setProgressMax(e.target.value)} placeholder="100" className={inputCls} />
      </div>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
        <span className="text-2xs" style={{ color: 'var(--fg-faint)' }}>Start colour</span>
        <PaletteRow value={progressStart} onPick={setProgressStart} />
      </div>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
        <span className="text-2xs" style={{ color: 'var(--fg-faint)' }}>End colour</span>
        <PaletteRow value={progressEnd} onPick={setProgressEnd} />
      </div>
      <div style={{ display: 'flex', height: 10, borderRadius: 9999, overflow: 'hidden' }}>
        {Array.from({ length: 24 }, (_, i) => (
          <span key={i} style={{ flex: 1, background: progressFillColor(i / 23, progressStart, progressEnd) }} />
        ))}
      </div>
    </div>
  );
}

// T101 (consolidation): Linked records — link_row only. GLOBAL
// "+New record from picker" + which form to open. Moved off the
// per-widget column settings; this is now the single source.
export function LinkedAddSection({ type, allowAddNew, setAllowAddNew, linkTableId,
  addNewForms, addNewFormId, setAddNewFormId, canRoleAccess, addRoles, onToggleAddRole }) {
  if (type !== 'link_row') return null;
  return (
    <div style={{ borderTop: '1px solid var(--surface-2)', paddingTop: 12, display: 'flex', flexDirection: 'column', gap: 8 }}>
      <span className={lblHeadCls}>Linked records <span style={{ fontWeight: 400, textTransform: 'none' }}>(everywhere)</span></span>
      <Check checked={allowAddNew} onChange={setAllowAddNew} label="Allow +New record from picker" />
      {allowAddNew && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 5, paddingLeft: 24 }}>
          <span className={lblCls}>Form for new records</span>
          {!linkTableId ? (
            <span className="text-2xs text-fg-faint">Pick a linked table first.</span>
          ) : addNewForms === null ? (
            <div className="flex justify-center py-1"><Spinner /></div>
          ) : (
            <Select density="form" className="w-full text-fg disabled:opacity-60"
              value={addNewFormId}
              onChange={v => {
                // T910: no "Default form" phantom -- '+ New form' opens the manager
                // for the LINKED table (the one the new record lands in).
                if (v === '__new__') {
                  window.dispatchEvent(new CustomEvent('edablo:open-record-layouts',
                    { detail: { tableId: linkTableId, initialKind: 'forms' } }));
                  return;
                }
                setAddNewFormId(v);
              }}
              options={[
                ...(addNewFormId ? [] : [{ value: '', label: '\u2014 select \u2014' }]),
                // T930: real name only -- no '(default)' suffix promising a mechanism the designer cannot set.
                ...addNewForms.map(f => ({ value: f.formId, label: f.name || 'Form' })),
                { value: '__new__', label: '+ New form' },
              ]} />
          )}
          <span className="text-2xs" style={{ color: 'var(--fg-faint)' }}>
            Which form opens when a user creates a new linked record from the picker.
          </span>
        </div>
      )}
      {allowAddNew && <AddRolePicker canRoleAccess={canRoleAccess} addRoles={addRoles} onToggle={onToggleAddRole} />}
    </div>
  );
}

// T101-S2: Select options — single/multiple_select only. GLOBAL
// "+New value from picker" + the role allowlist for who may add.
// Mirrors the link "+New record" section; option-add is also
// enforced server-side (router_baserow.add_select_option).
export function SelectAddSection({ type, allowAddOpts, setAllowAddOpts, canRoleAccess, addRoles, onToggleAddRole }) {
  if (!(type === 'single_select' || type === 'multiple_select')) return null;
  return (
    <div style={{ borderTop: '1px solid var(--surface-2)', paddingTop: 12, display: 'flex', flexDirection: 'column', gap: 8 }}>
      <span className={lblHeadCls}>Select options <span style={{ fontWeight: 400, textTransform: 'none' }}>(everywhere)</span></span>
      <Check checked={allowAddOpts} onChange={setAllowAddOpts} label="Allow +New value from picker" />
      {allowAddOpts && (
        <span className="text-2xs" style={{ color: 'var(--fg-faint)', paddingLeft: 24 }}>
          Users can create a new option inline while picking. New options are added to the field for everyone.
        </span>
      )}
      {allowAddOpts && <AddRolePicker canRoleAccess={canRoleAccess} addRoles={addRoles} onToggle={onToggleAddRole} />}
    </div>
  );
}

// Silent webhook — formula-button fields only. GLOBAL toggle: fire the button's
// URL in the background (no new tab) instead of navigating. The URL host must be
// on the server-side n8n allowlist (POST /api/actions/fire-url enforces it).
export function WebhookButtonSection({ type, field, webhookSilent, setWebhookSilent }) {
  const _isBtn = type === 'formula'
    && (field?.formula_type === 'button' || field?.array_formula_type === 'button');
  if (!_isBtn) return null;
  return (
    <div style={{ borderTop: '1px solid var(--surface-2)', paddingTop: 12, display: 'flex', flexDirection: 'column', gap: 8 }}>
      <span className={lblHeadCls}>Button behaviour <span style={{ fontWeight: 400, textTransform: 'none' }}>(everywhere)</span></span>
      <Check checked={webhookSilent} onChange={setWebhookSilent} label="Run in background (no new tab)" />
      <span className="text-2xs text-fg-faint" style={{ paddingLeft: 24 }}>
        Clicking fires the button's URL silently in the background instead of opening it in a new tab. The URL host must be on the allowlist. Off = open the link in a new tab.
      </span>
    </div>
  );
}

// T101: Picker filter — link_row only. GLOBAL, superordinate layer (set here,
// applied wherever the field's picker appears) narrowing which target records
// can be linked. T101-S6: widgets may add a LOCAL filter on top (column
// settings) — the server AND-combines the two, so a widget can only narrow
// this default, never widen it. Reuses the shared FilterControl over the
// TARGET table's fields.
export function PickerFilterSection({ type, linkTableId, linkFilter, setLinkFilter, sourceTableId = null }) {
  if (type !== 'link_row') return null;
  return (
    <div style={{ borderTop: '1px solid var(--surface-2)', paddingTop: 12, display: 'flex', flexDirection: 'column', gap: 8 }}>
      <span className={lblHeadCls}>Picker filter <span style={{ fontWeight: 400, textTransform: 'none' }}>(everywhere)</span><HelpTip id="field.linkPickerFilter" /></span>
      {!linkTableId ? (
        <span className="text-2xs" style={{ color: 'var(--fg-faint)' }}>Pick a linked table first.</span>
      ) : (
        <FilterControl tableId={linkTableId} sourceTableId={sourceTableId} value={linkFilter} onChange={setLinkFilter} aiAssist={false} />
      )}
    </div>
  );
}

// Panel display — E18-S2 + T7-S3: global display label + link text + role access (create + edit)
export function PanelDisplaySection({ type, name, displayLabel, setDisplayLabel,
  linkTableId, linkDisplayFields, displayFieldId, setDisplayFieldId,
  linkText, setLinkText, displayAsUrl, setDisplayAsUrl, canRoleAccess, roleAccess, onToggleRole,
  editRoles, onToggleEditRole, transitionsTableId = null, transitionsFieldId = null, transitionsRef = null, stageSteps = [] }) {
  return (
    <div style={{ borderTop: '1px solid var(--surface-2)', paddingTop: 12, display: 'flex', flexDirection: 'column', gap: 10 }}>
      <span className={lblHeadCls}>Panel display</span>
      {/* Display label — all field types */}
      <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
        <span className={lblCls}>Display label <span style={{ fontWeight: 400, textTransform: 'none' }}>(everywhere)</span><HelpTip id="field.displayLabel" /></span>
        <input value={displayLabel} onChange={e => setDisplayLabel(e.target.value)}
          placeholder={name || 'Same as field name'}
          className={inputCls} />
      </div>
      {/* T22: Display field — link_row only. Which TARGET-table field
          labels each chip and the picker options, instead of the
          related table's primary. */}
      {type === 'link_row' && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
          <span className={lblCls}>Display field <span style={{ fontWeight: 400, textTransform: 'none' }}>(everywhere)</span></span>
          {!linkTableId ? (
            <span className="text-2xs text-fg-faint">Pick a linked table first.</span>
          ) : linkDisplayFields === null ? (
            <div className="flex justify-center py-1"><Spinner /></div>
          ) : (
            <Select density="form" className="w-full text-fg disabled:opacity-60"
              value={displayFieldId}
              onChange={setDisplayFieldId}
              options={[{ value: '', label: '— Primary field (default) —' },
                ...linkDisplayFields.map(f => ({ value: f.id, label: f.title }))]} />
          )}
          <span className="text-2xs" style={{ color: 'var(--fg-faint)' }}>
            Which field of the linked table labels each chip and the picker options. Falls back to the primary field when unset. Only text-like fields are offered.
          </span>
        </div>
      )}
      {/* T175: Display as URL. Formula fields auto-linkify http(s) values (no toggle);
          text fields opt in via the checkbox. */}
      {type === 'formula' && (
        <span className="text-2xs" style={{ color: 'var(--fg-faint)' }}>
          Formula results that are http(s) links render as clickable links automatically (widgets + Raw Data). Set a label below to show text instead of the URL.
        </span>
      )}
      {type === 'text' && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
          <label style={{ display: 'flex', alignItems: 'center', gap: 8, cursor: 'pointer' }}>
            <input type="checkbox" checked={!!displayAsUrl} onChange={e => setDisplayAsUrl(e.target.checked)} />
            <span className={lblCls}>Display as URL</span>
          </label>
          <span className="text-2xs text-fg-faint">
            When the value is an http(s) link, render it clickable — in widgets and Raw Data. Non-URL values stay plain text.
          </span>
        </div>
      )}
      {/* Link replacement text — URL fields, formula fields, or text with Display as URL (T175) */}
      {(type === 'url' || type === 'formula' || (type === 'text' && displayAsUrl)) && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
          <span className={lblCls}>Link text <span style={{ fontWeight: 400, textTransform: 'none' }}>(everywhere)</span></span>
          <input value={linkText} onChange={e => setLinkText(e.target.value)}
            placeholder="e.g. Open link"
            className={inputCls} />
          <span className="text-2xs text-fg-faint">
            Shown instead of the URL in widget cells. Leave empty to show the URL.
          </span>
        </div>
      )}
      {/* Role access — E18-S3: global security gate (owner only). T1099: label
          above the full-width RolePicker field (T1916); the flat ['owner', ...] list the
          field_meta stores goes through the T920 adapters both ways. */}
      {canRoleAccess && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
          <span className={lblCls}>Visible to roles <span style={{ fontWeight: 400, textTransform: 'none' }}>(everywhere)</span></span>
          <RolePicker variant="field" title="Visible to roles (everywhere)" value={permsFromRoleList(roleAccess)}
            onChange={(p) => onToggleRole(roleListFromPerms(p))} />
          <HelpNote id="field.visibleToRoles" />
        </div>
      )}
      {/* T112: editable-by-roles — global WRITE allowlist (owner only) */}
      {canRoleAccess && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
          <span className={lblCls}>Editable by roles <span style={{ fontWeight: 400, textTransform: 'none' }}>(everywhere)</span></span>
          <RolePicker variant="field" title="Editable by roles (everywhere)" value={permsFromRoleList(editRoles)}
            onChange={(p) => onToggleEditRole(roleListFromPerms(p))} />
          <HelpNote id="field.editableByRoles" />
        </div>
      )}
      {/* T1756: the stage WORKFLOW -- which moves each role may make on this
          single-select. It sits under the two role allowlists on purpose: those
          answer "may this role write the field at all", this answers "may it make
          THIS move", and the three are read in that order by the server. Only a
          single-select has a path, so the section is absent for other types --
          unlike a section the host merely cannot USE (T1123), this one has no
          subject at all. */}
      {canRoleAccess && type === 'single_select' && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
          <span className={lblCls}>Allowed stage moves <span style={{ fontWeight: 400, textTransform: 'none' }}>(everywhere)</span></span>
          <FieldTransitionsPanel tableId={transitionsTableId} fieldId={transitionsFieldId} steps={stageSteps} pendingRef={transitionsRef} />
          <HelpNote id="field.transitions" />
        </div>
      )}
    </div>
  );
}
