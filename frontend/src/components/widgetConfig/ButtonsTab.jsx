// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/ButtonsTab.jsx
// E2 action buttons (slice 5+): admin editor for a table widget's action buttons.
// Two independent sets, switched at the top:
//   - buttons        -> table header (top of the table widget)
//   - recordButtons  -> record-detail drawer (when a record from this widget opens)
// Each set is a collapsible, drag-and-drop list (same UX as User Filters): every
// button shows as one line (grip + chevron + icon + label + visibility picker +
// delete); clicking the row expands its full definition. Reordering is dnd-kit.
// Both lists are stored on the view's typeConfig, so writing through `ch`
// (applyChange) routes them into view.typeConfig via the envelope normalizer.
// The backend (router_actions) re-reads these defs server-side, enforces roles,
// and skips buttons with hidden:true.
//
// Data model (new):
//   visibility: 'visible' | 'dropdown' | 'hidden'   (replaces hidden:bool)
//   color: string key from BTN_COLORS                (replaces style:string)
// Backward compat: getVis(btn) + getColor(btn) handle old fields transparently.

import { useState, useEffect, useRef, useMemo } from 'react';
import { HelpNote, HelpTip } from '../../help/HelpText';   // T1112: shared help registry
import FilterControl from '../FilterControl';   // T2001: the record condition builder
import { upgradeVisibleWhen } from '../../utils/formVisibility';   // T2001: reads both rule dialects
import { EMPTY_OBJECT } from '../../utils/stableEmpty';   // KL-698
import { ACCENT } from '../../constants';
import { DndContext, closestCenter } from '@dnd-kit/core';
import useDndSensors from '../../hooks/useDndSensors';
import { SortableContext, useSortable, verticalListSortingStrategy } from '@dnd-kit/sortable';
import { Plus, Trash2, ChevronRight, GripVertical, MousePointerClick, Eye, EyeOff, ChevronDown, Play, Settings2, Filter, FolderOpen } from 'lucide-react';
import ButtonBarEditor from './ButtonBarEditor';   // T2057 S3: the record bar editor
import IconPickerButton from '../IconPicker';
import IconDisplay from '../IconDisplay';
import { F, FI, FTA, FS, Toggle, NEW_PICK, PLACEHOLDER, RolePicker, SetupTile, Seg } from './PanelPrimitives';
import { getBrTables, runTestWebhook } from '../../api/baserow';
import { getRecordForms } from '../../api/builder';
import { showToast } from '../../utils/toast';
import { ACTION_KINDS } from '../../utils/actionKinds';
import { getButtonVis } from '../../utils/buttonVisibility';
import RowPickerPopover from '../RowPickerPopover';
import UrlActionFields from './UrlActionFields';   // T1956
import SetValuesFields from './SetValuesFields';   // T1528: the 'set field values' screen
import AlsoSetFields from './AlsoSetFields';   // T2602
import ButtonRightNote from './ButtonRightNote';   // T2700
import { baseGroupLabels } from '../../utils/tableGroups';  // T38-S4: tag table options by base
import { BUTTON_FILLS } from '../../utils/buttonColors';   // T1935: the same fills ActionButton draws

// ── Color palette (replaces style: primary/secondary/danger) ──────────────────
export const BTN_COLORS = [
  { id: 'gray',   label: 'Default', bg: 'var(--surface-2)', text: 'var(--fg-2)', border: 'var(--line-2)' },
  { id: 'orange', label: 'Orange',  bg: ACCENT, text: '#ffffff', border: 'transparent' }, // edablo-lint-allow-literal (preset data: white/dark by choice, not chrome)
  // T1935: swatch == rendered button. These used to be re-toned (categorical tone)
  // while ActionButton drew the raw hex, so the two could disagree.
  { id: 'blue',   label: 'Blue',    bg: BUTTON_FILLS.blue.bg,   text: '#ffffff', border: 'transparent' }, // edablo-lint-allow-literal (preset data: white/dark by choice, not chrome)
  { id: 'green',  label: 'Green',   bg: BUTTON_FILLS.green.bg,  text: '#ffffff', border: 'transparent' }, // edablo-lint-allow-literal (preset data: white/dark by choice, not chrome)
  { id: 'red',    label: 'Red',     bg: BUTTON_FILLS.red.bg,    text: '#ffffff', border: 'transparent' }, // edablo-lint-allow-literal (preset data: white/dark by choice, not chrome)
  { id: 'purple', label: 'Purple',  bg: BUTTON_FILLS.purple.bg, text: '#ffffff', border: 'transparent' }, // edablo-lint-allow-literal (preset data: white/dark by choice, not chrome)
  { id: 'dark',   label: 'Dark',    bg: '#1e293b', text: '#ffffff', border: 'transparent' }, // edablo-lint-allow-literal (preset data: white/dark by choice, not chrome)
];
export const BTN_COLOR_MAP = Object.fromEntries(BTN_COLORS.map(c => [c.id, c]));

// Compat helpers
const STYLE_TO_COLOR = { primary: 'orange', secondary: 'gray', danger: 'red' };
export function getColor(btn) {
  if (btn.color && BTN_COLOR_MAP[btn.color]) return BTN_COLOR_MAP[btn.color];
  if (btn.style && STYLE_TO_COLOR[btn.style]) return BTN_COLOR_MAP[STYLE_TO_COLOR[btn.style]];
  return BTN_COLOR_MAP.gray;
}
// T916: the config UI and the renderers must agree on this by construction, so
// getVis is a re-export of the shared rule rather than a second statement of it.
// Call sites here (and any importer) keep working unchanged.
export const getVis = getButtonVis;

// Visibility options shown as a small row of buttons.
const VIS_OPTS = [
  { value: 'visible',  label: 'Visible',     icon: Eye,          tip: 'Show directly in header' },
  { value: 'dropdown', label: 'In dropdown',  icon: ChevronDown,  tip: 'Group in overflow dropdown' },
  { value: 'hidden',   label: 'Hidden',       icon: EyeOff,       tip: 'Not shown to users' },
];
// T2057 S2/S3: a button inside a dropdown has two states; WHICH dropdown (or the
// bar) is the "Place" field, so on the bar the dropdown option is not offered.
const VIS_OPTS_IN_GROUP = [
  { value: 'dropdown', label: 'In dropdown', icon: FolderOpen, tip: 'Shown in its dropdown' },
  { value: 'hidden',   label: 'Hidden',      icon: EyeOff,     tip: 'Not shown to users' },
];
const VIS_OPTS_BAR = [VIS_OPTS[0], VIS_OPTS[2]];

function newButton() {
  return {
    buttonId: 'btn_' + Math.random().toString(36).slice(2, 9),
    label: 'New button',
    icon: '',
    color: 'gray',
    visibility: 'visible',
    roles: [],           // [] = everyone; ownerOnly is the "owner alone" end of the same tri-state
    ownerOnly: false,
    confirm: { required: false, message: '' },
    action: { kind: 'url', url: '' },
  };
}

// Config fields for the 'form' action kind: pick a table + (optional) form.
export function FormActionFields({ a, setAction }) {
  const [tables, setTables] = useState(null);
  const [forms, setForms] = useState(null);
  useEffect(() => { let alive=true; getBrTables().then(r=>{ if(alive) setTables(r?.tables||[]); }).catch(()=>{ if(alive) setTables([]); }); return ()=>{alive=false;}; }, []);
  useEffect(() => {
    let alive=true;
    const load = () => {
      if (!a.tableId) { setForms(null); return; }
      getRecordForms(a.tableId).then(r=>{ if(alive) setForms(Array.isArray(r?.forms)?r.forms:[]); }).catch(()=>{ if(alive) setForms([]); });
    };
    load();
    // T902: a form designed via the gear below lands here without reopening the
    // button editor (same listener as the row-operation pickers, T846/T901).
    window.addEventListener('edablo:record-forms-changed', load);
    return ()=>{ alive=false; window.removeEventListener('edablo:record-forms-changed', load); };
  }, [a.tableId]);
  // T902: opens the forms manager for the action's OWN table -- which may be a
  // different table than the widget's; the host keys purely off this tableId.
  const openFormsMgr = () => window.dispatchEvent(
    new CustomEvent('edablo:open-record-layouts', { detail: { tableId: a.tableId, initialKind: 'forms' } }));
  // T38-S4: tag the table options by base ({} unless the tenant spans >1 base)
  const tableGrp = baseGroupLabels(tables || []);
  return (
    <>
      <F label="Table (where the record is created)">
        <FS value={a.tableId ? String(a.tableId) : ''} onChange={(v) => setAction({ tableId: v || undefined, formId: undefined })}
          options={[{ value: '', label: 'Select table...' }, ...((tables||[]).map(t => ({ value: String(t.id), label: t.title, group: tableGrp[t.id] })))]} />
      </F>
      {a.tableId && (
        <F label="Form"
          aux={<button type="button" onClick={openFormsMgr} title="Manage forms" className="text-fg-faint hover:text-fg-2"><Settings2 size={14}/></button>}>
          <FS value={a.formId || ''}
            onChange={(v) => { if (v === NEW_PICK) { openFormsMgr(); return; } setAction({ formId: v || undefined }); }}
            options={[
              ...(a.formId ? [] : [{ value: '', label: PLACEHOLDER }]),
              // T930: the stored 'default' flag is a normalizer artifact, not a
              // designer choice -- never dress a real form name with it.
              ...((forms||[]).map(f => ({ value: f.formId, label: (f.name||'Form') }))),
              { value: NEW_PICK, label: '+ New form' },
            ]} />
        </F>
      )}
    </>
  );
}

// n8n convention: /webhook/<id> (production, live once the workflow is
// activated) <-> /webhook-test/<id> (test, live only while "Listen for test
// event" is armed). Mirror of backend _derive_test_url. '' = not derivable.
function deriveTestUrl(url) {
  if (!url || typeof url !== 'string') return '';
  const u = url.trim();
  if (u.includes('/webhook-test/')) return u;
  if (u.includes('/webhook/')) return u.replace('/webhook/', '/webhook-test/');
  return '';
}

// Sample-record picker for a test fire: extracted to components/RowPickerPopover.jsx
// (T81b) so FormulaEditor's formula-preview and WebhookManagerModal's webhook
// test-call reuse the SAME index-fetch + search pattern instead of duplicating it.

// Test-vs-production block for an n8n webhook button. The button's URL is the
// PRODUCTION url (fired on every real press, any mode). "Play test" fires the
// TEST url (derived, or the optional override) from setup ONLY -- never rendered
// on the live button -- through the can_design-gated /api/actions/test-webhook.
function TestWebhookRow({ a, btn, meta, setAction }) {
  const playBtnRef = useRef(null);
  const [picking, setPicking] = useState(false);
  const [testing, setTesting] = useState(false);
  // T1193: the outcome stays ON SCREEN, not only in a toast. n8n answers a
  // refused call with the diagnosis AND the fix ("...not registered for POST
  // requests. Did you mean to make a GET request?"); that sentence is several
  // lines long, is the whole reason the designer opened this box, and a toast
  // both truncates it and takes it away before it can be acted on.
  const [result, setResult] = useState(null);   // { ok, text } | null
  const derived   = deriveTestUrl(a.url || '');
  const effective = (a.testUrl || '').trim() || derived;
  const tableId   = meta?.tableId ?? null;

  const fire = async (row) => {
    setPicking(false);
    if (testing) return;
    setTesting(true);
    setResult(null);
    try {
      let context = tableId != null ? { tableId } : {};
      if (row) context = { tableId, rowId: row.id, recordUuid: row.uuid ?? row.Uuid ?? null, fields: row };
      const res = await runTestWebhook({
        url: a.url, testUrl: a.testUrl || undefined,
        method: a.method || 'POST', awaitResult: a.awaitResult !== false,
        label: btn.label, buttonId: btn.buttonId, widgetId: meta?.widgetId,
        payload: a.payload, context,
      });
      showToast(res?.queued ? 'Test sent to n8n' : 'Test webhook fired', 'success');
      setResult({ ok: true, text: res?.queued ? 'Sent to n8n (not waiting for a result).' : 'Fired' });
    } catch (err) {
      showToast(err?.message || 'Test failed');
      setResult({ ok: false, text: err?.message || 'Test failed' });
    } finally {
      setTesting(false);
    }
  };

  const onPlay = () => {
    if (!effective) { showToast('No test URL — set the webhook URL or a Test URL override'); return; }
    if (tableId != null) setPicking(p => !p);   // let the designer attach a sample record
    else fire(null);
  };

  return (
    <div className="space-y-1.5 rounded-lg border border-dashed border-line px-2 py-2 bg-canvas">
      <div className="flex items-center justify-between gap-2">
        <span className="text-2xs font-medium text-fg-muted">Test webhook (setup only)</span>
        <button ref={playBtnRef} onClick={onPlay} disabled={testing}
          title="Fire the n8n TEST webhook (/webhook-test/…). Arm 'Listen for test event' in n8n first."
          className="inline-flex items-center gap-1 px-2 py-1 text-2xs rounded-lg border border-line text-fg-2 hover:border-accent hover:text-accent transition-colors disabled:opacity-50">
          <Play size={12} /> {testing ? 'Testing…' : 'Play test'}
        </button>
        {picking && tableId != null && (
          <RowPickerPopover anchorRef={playBtnRef} tableId={tableId} onClose={() => setPicking(false)} onPick={fire} />
        )}
      </div>
      <div className="text-2xs text-fg-faint break-all" title={effective || 'Not an n8n /webhook/ URL — set an override below'}>
        {effective
          ? <>Test URL: <span className="font-mono text-fg-muted">{effective}</span></>
          : <span className="italic">No test URL — not an n8n /webhook/ URL, set an override below</span>}
      </div>
      <FI value={a.testUrl || ''} onChange={(v) => setAction({ testUrl: v })}
        placeholder="Test URL override (optional — auto-derived from the URL above)" />
      {result && (
        <div className={'rounded-lg p-2 text-2xs whitespace-pre-wrap break-words max-h-40 overflow-y-auto '
          + (result.ok ? 'bg-success-bg text-fg-2' : 'bg-danger-bg text-fg')}>
          {result.text}
        </div>
      )}
    </div>
  );
}

// T2001: "Show when" -- the record condition of ONE button. The same builder,
// vocabulary and storage convention as a record widget's rule
// (WidgetVisibleWhenCfg): a tree on `btn.visibleWhen`, `visibilitySafe="section"`
// (the button, like a section, submits nothing, so the date family is safe),
// AI assist off, and an empty tree stores NOTHING (absent key == always shown).
// Offered only where a record is mounted at press time -- the caller says so
// through meta.canCondition -- because on a page or in a form there is no row
// to ask about and the control would write into the void (DoD point 14).
function ButtonShowWhen({ btn, onChange, tableId }) {
  const tree = useMemo(() => upgradeVisibleWhen(btn.visibleWhen, EMPTY_OBJECT), [btn.visibleWhen]);
  // "Conditional" with nothing built yet is a UI state, never a saved one; reset
  // per button, because this editor does not remount between buttons.
  const [armed, setArmed] = useState(false);
  useEffect(() => { setArmed(false); }, [btn.buttonId]);
  const conditional = !!tree || armed;
  const put = (next) => {
    const nb = { ...btn };
    if (next && Array.isArray(next.conditions) && next.conditions.length) nb.visibleWhen = next;
    else delete nb.visibleWhen;
    onChange(nb);
  };
  return (
    <div className="space-y-1.5">
      <div className="flex items-center justify-between">
        <span className="text-xs font-medium text-fg-muted">Show when<HelpTip id="buttons.visibleWhen" /></span>
        <Seg value={conditional ? 'cond' : 'always'}
          onChange={v => {
            if (v === 'cond') setArmed(true);
            else { setArmed(false); put(undefined); }
          }}
          options={[{ value: 'always', label: 'Always' }, { value: 'cond', label: 'Conditional' }]} />
      </div>
      {conditional && (
        <FilterControl
          tableId={tableId}
          value={tree || undefined}
          onChange={put}
          visibilitySafe="section"
          aiAssist={false}
          toolbarLabel="Conditions" />
      )}
    </div>
  );
}

// The expanded definition editor for one button.
function ButtonEditor({ btn, onChange, meta }) {
  const a = btn.action || {};
  const setAction = (patch) => onChange({ ...btn, action: { ...a, ...patch } });
  // T775: record-only kinds ('delete') act on THE record the button sits in, so
  // they are offered only where a row exists at press time. meta.isRecord is
  // already stamped by the record designer's inspectors (WidgetInspector /
  // SectionInspector); page-config callers leave it undefined.
  const tableSel = meta?.isRecord !== true && meta?.tableId != null && !meta?.isSection;   // T2035: table widget -> selected rows
  const kinds = ACTION_KINDS.filter(k => !k.recordOnly || meta?.isRecord === true || (k.selectedOk && tableSel));
  // Switching TO a destructive kind arms the confirmation dialog ActionButton
  // already renders. It stays a normal toggle below -- the designer can turn it
  // off deliberately, it just is not the default for a one-click delete.
  const setKind = (v) => {
    const next = { ...btn, action: { ...a, kind: v, scope: (v === 'setValues' && tableSel) ? 'selected' : undefined } };
    if (v === 'delete' && !btn.confirm?.required) next.confirm = { ...(btn.confirm || {}), required: true };
    onChange(next);
  };
  // T917: a button's role gate is not its own thing any more -- it speaks the
  // canonical {visibleTo, ownerOnly} perms shape and is authored by the SAME
  // RolePicker (RolePermsChips until T1099) as widget/section visibility and the
  // per-op gates in InteractionsTab. Owner is locked in the picker (owner always
  // sees, mirroring canSeeByPerms / can_access_widget), `roles: []` still means
  // everyone, and unchecking the last role writes ownerOnly instead of the
  // unexpressable "nobody". T912's hand-rolled strip lived here before.
  const setPerms = (p) => onChange({ ...btn, roles: p.visibleTo, ownerOnly: !!p.ownerOnly });
  const confirm = btn.confirm || { required: false, message: '' };
  const currentColor = getColor(btn);
  const currentVis   = getVis(btn);

  return (
    // T1051 S2: the frame, border and surface come from SetupTile now -- this is
    // just the content, so it keeps only its internal spacing.
    <div className="space-y-2.5">

      {/* Visibility — 3 options */}
      <F label="Visibility">
        <div className="flex gap-1">
          {/* T2057 S2: inside a group the button IS a dropdown entry -- the only
              other state it may take is hidden. Leaving the group (drag out)
              is how it returns to the bar. */}
          {(btn.group || btn.dropdown ? VIS_OPTS_IN_GROUP : meta?.placements ? VIS_OPTS_BAR : VIS_OPTS).map(opt => {
            const Ic = opt.icon;
            const active = currentVis === opt.value;
            return (
              <button key={opt.value} title={opt.tip}
                onClick={() => onChange({ ...btn, visibility: opt.value, hidden: opt.value === 'hidden' })}
                className={'flex items-center gap-1 px-2 py-1 text-xs rounded-lg border transition-colors ' +
                  (active ? 'border-accent bg-accent-bg text-accent-strong' : 'border-line text-fg-muted hover:border-line-2')}>
                <Ic size={12} />{opt.label}
              </button>
            );
          })}
        </div>
      </F>

      {/* T2057 S3: where the button lives -- on the bar or in one of the bar's
          dropdowns. Dragging works inside one level; this moves between them. */}
      {Array.isArray(meta?.placements) && (
        <F label="Place">
          <FS value={btn.dropdown || ''} onChange={(v) => onChange({ ...btn, dropdown: v || undefined })}
            options={meta.placements} />
        </F>
      )}

      {/* Color swatches */}
      <F label="Colour">
        <div className="flex flex-wrap gap-1.5">
          {BTN_COLORS.map(c => (
            <button key={c.id} title={c.label}
              onClick={() => onChange({ ...btn, color: c.id })}
              style={{ background: c.bg, border: '2px solid ' + (currentColor.id === c.id ? ACCENT : c.border === 'transparent' ? 'var(--line)' : c.border), width: 22, height: 22, borderRadius: 'calc(8px * var(--radius-factor, 1))', cursor: 'pointer', flexShrink: 0 }}
            />
          ))}
        </div>
      </F>

      {/* Roles — the canonical RolePicker (T1099) on the label line, the T902 aux
          slot; the badge carries the count, the tooltip and the tri-state, so the
          block needs no strip under it and no caption restating the model. */}
      <F label="Roles" aux={<RolePicker title="Roles that see this button" value={{ visibleTo: btn.roles, ownerOnly: btn.ownerOnly }} onChange={setPerms} />} />
      <ButtonRightNote btn={btn} tableId={meta?.tableId ?? null} />

      {/* T2001: the record condition sits next to the role gate -- the two are
          perpendicular (WHO may see it vs WHETHER this record calls for it) and
          multiply, exactly as visibleTo and visibleWhen do on a section. */}
      {meta?.canCondition === true && meta?.tableId != null && (
        <ButtonShowWhen btn={btn} onChange={onChange} tableId={meta.tableId} />
      )}

      {/* Action */}
      <F label="Action">
        {/* T755 S0: the list IS utils/actionKinds -- 'pdf' is gone from the code
            entirely, not filtered out of a list that still carried it. */}
        <FS value={a.kind || 'url'} onChange={setKind}
          options={kinds.map(k => ({ value: k.value, label: k.label }))} />
      </F>

      {a.kind === 'url' && (
        <UrlActionFields a={a} setAction={setAction} tableId={meta?.tableId ?? null} />   /* T1956: fixed / from field / template */
      )}

      {a.kind === 'n8n' && (
        <>
          <F label="Production webhook URL (fired on every real press)">
            <FI value={a.url || ''} onChange={(v) => setAction({ url: v })}
              placeholder="https://n8n.example.com/webhook/..." />
          </F>
          <div className="flex items-center gap-4">
            <F label="Method">
              <FS value={a.method || 'POST'} onChange={(v) => setAction({ method: v })}
                options={[{ value: 'POST', label: 'POST' }, { value: 'GET', label: 'GET' }]} />
            </F>
            <label className="flex items-center gap-2 text-xs text-fg-2 pt-4">
              <Toggle checked={a.awaitResult !== false} onChange={(v) => setAction({ awaitResult: v })} />
              Wait for result
            </label>
          </div>
          <TestWebhookRow a={a} btn={btn} meta={meta} setAction={setAction} />
        </>
      )}

      {a.kind === 'form' && (
        <FormActionFields a={a} setAction={setAction} />
      )}

      {/* T1528: the fields this button writes on the record it sits in. The table
          comes from meta (the record surface), never from the button -- same trust
          model as 'delete': the action names WHAT to write, not WHERE. */}
      {a.kind === 'setValues' && tableSel && (
        <p className="text-2xs text-fg-faint px-0.5">Shown in the table's selection bar; acts on every selected row (each row gets its own value; at most 200; one undo).</p>
      )}
      {a.kind === 'setValues' && (
        <SetValuesFields a={a} setAction={setAction} tableId={meta?.tableId ?? null} />
      )}
      {a.kind === 'setValues' && !tableSel && meta?.tableId && (
        <AlsoSetFields value={a.alsoSet} onChange={(alsoSet) => setAction({ alsoSet })} tableId={meta.tableId} />
      )}

      {/* T775: nothing to configure -- the target IS the record this button
          renders in. The row goes to the Baserow trash, so the session undo can
          bring it back like any other delete. */}
      {a.kind === 'delete' && (
        <HelpNote id="buttons.deleteRecord" className="px-0.5" />
      )}

      {/* Confirm */}
      <label className="flex items-center gap-2 text-xs text-fg-2">
        <Toggle checked={!!confirm.required} onChange={(v) => onChange({ ...btn, confirm: { ...confirm, required: v } })} />
        Ask for confirmation
      </label>
      {confirm.required && (
        <F label="Confirmation message" hint="New line = new paragraph · **text** = bold · a first line in ** ** is the headline">
          <FTA value={confirm.message || ''} onChange={(v) => onChange({ ...btn, confirm: { ...confirm, message: v } })}
            placeholder="Are you sure?" rows={4} />
        </F>
      )}
    </div>
  );
}

// One sortable, collapsible button row.
function SortableButton({ id, btn, expanded, setExpanded, onChange, onRemove, meta }) {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({ id });
  const style = { transform: transform ? `translate3d(${transform.x}px,${transform.y}px,0)` : undefined, transition, opacity: isDragging ? 0.5 : 1 };
  const isExp = expanded === id;
  const vis = getVis(btn);
  const col = getColor(btn);
  const dim = vis === 'hidden' ? 'opacity-50' : '';
  // Small colored dot showing the button color
  const dot = <span style={{ width: 8, height: 8, borderRadius: '50%', background: col.bg, border: '1px solid ' + (col.border === 'transparent' ? 'var(--line)' : col.border), flexShrink: 0, display: 'inline-block' }} />;
  // Visibility badge
  const visBadge = vis === 'dropdown' ? <span className="text-xs text-fg-faint shrink-0" title="In dropdown"><ChevronDown size={12} /></span> : vis === 'hidden' ? <span className="text-xs text-fg-faint shrink-0" title="Hidden"><EyeOff size={12} /></span> : null;
  // T2001: a conditional button says so on its collapsed row, so two buttons
  // with the same label do not read as an accidental duplicate.
  const condBadge = btn.visibleWhen ? <span className="text-xs text-fg-faint shrink-0" title="Shown only for records that match a condition"><Filter size={12} /></span> : null;

  return (
    <SetupTile innerRef={setNodeRef} style={style} expanded={isExp} dim={dim}
      header={<>
        <span {...attributes} {...listeners} className="text-fg-faint hover:text-fg-muted cursor-grab active:cursor-grabbing shrink-0" style={{ lineHeight: 0 }}><GripVertical size={14} /></span>
        <button onClick={() => setExpanded(isExp ? null : id)} className="text-fg-faint hover:text-fg-muted" style={{ lineHeight: 0 }}>
          <ChevronRight size={14} style={{ transform: isExp ? 'rotate(90deg)' : 'none', transition: 'transform 0.15s' }} />
        </button>
        {/* Icon picker button + icon preview (neutral gray, not orange) */}
        <IconPickerButton currentIcon={btn.icon} onSelect={(icon) => onChange({ ...btn, icon })} />
        {btn.icon && <IconDisplay iconName={btn.icon} size={14} className="text-fg-muted shrink-0" />}
        {/* T1051 (the maintainer 2026-08-17): the label is a real field, so it looks like
            one. It was chrome-less -- bg-transparent, border-none -- which relied
            on the reader guessing that this particular text can be clicked into. */}
        <input value={btn.label || ''} onChange={(e) => onChange({ ...btn, label: e.target.value })}
          className="flex-1 min-w-0 text-xs px-1.5 py-1 rounded-lg border border-line bg-surface text-fg-2 focus:outline-none focus:border-accent" placeholder="Button label" />
        {dot}
        {condBadge}
        {visBadge}
        <button onClick={() => onRemove(id)} className="shrink-0 text-fg-faint hover:text-red-400" style={{ lineHeight: 0 }}><Trash2 size={14} /></button>
      </>}
    >
      {isExp && <ButtonEditor btn={btn} onChange={onChange} meta={meta} />}
    </SetupTile>
  );
}

// One list (buttons OR recordButtons).
// T2057 S3: with `onOwnerPatch` (the owner of the list -- section header or
// block config -- patched in one call) it is the BAR editor instead: buttons
// and several dropdowns in render order, each dropdown with its label, icon
// and groups (ButtonBarEditor). Without it, the plain list as before.
export function ButtonList({ list, onListChange, meta, owner = null, onOwnerPatch = null }) {
  const arr = Array.isArray(list) ? list : [];
  const [expanded, setExpanded] = useState(null);
  const sensors = useDndSensors();

  if (typeof onOwnerPatch === 'function') {
    return <ButtonBarEditor list={arr} owner={owner} onOwnerPatch={onOwnerPatch} meta={meta}
      ButtonRow={SortableButton} newButton={newButton} />;
  }

  const update = (id, b) => onListChange(arr.map(x => (x.buttonId === id ? b : x)));
  const remove = (id) => { onListChange(arr.filter(x => x.buttonId !== id)); if (expanded === id) setExpanded(null); };
  const add = () => { const b = newButton(); onListChange([...arr, b]); setExpanded(b.buttonId); };
  const reorder = ({ active, over }) => {
    if (!over || active.id === over.id) return;
    const from = arr.findIndex(x => x.buttonId === active.id);
    const to   = arr.findIndex(x => x.buttonId === over.id);
    if (from === -1 || to === -1) return;
    const copy = arr.slice();
    const [moved] = copy.splice(from, 1);
    copy.splice(to, 0, moved);
    onListChange(copy);
  };

  return (
    <div className="space-y-2">
      {arr.length === 0 && <p className="text-xs text-fg-faint italic px-1 py-2">No buttons yet.</p>}
      {arr.length > 0 && (
        <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={reorder}>
          <SortableContext items={arr.map(b => b.buttonId)} strategy={verticalListSortingStrategy}>
            <div className="space-y-1.5">
              {arr.map(b => (
                <SortableButton key={b.buttonId} id={b.buttonId} btn={b}
                  expanded={expanded} setExpanded={setExpanded} meta={meta}
                  onChange={(nb) => update(b.buttonId, nb)} onRemove={remove} />
              ))}
            </div>
          </SortableContext>
        </DndContext>
      )}
      <button onClick={add}
        className="flex items-center gap-1.5 px-2.5 py-1.5 text-xs rounded-lg border border-dashed border-line-2 text-fg-muted hover:border-accent hover:text-accent transition-colors">
        <Plus size={14} /> Add button
      </button>
    </div>
  );
}

export default function ButtonsTab({ c = {}, ch, tableId = null, widgetId = null, widgetType = null }) {
  const headerList = c.buttons || [];
  // A section header's buttons ARE the section's buttons (in v3 the SectionHeader is
  // rendered with widgetId = section id), so a PDF button placed here can scope the
  // printout to that section -- T45 S4. Elsewhere the scope picker is hidden and the
  // action prints the whole page.
  const isSection = widgetType === 'section_header';
  // T2057: the dropdown label and the group icons are read by the RECORD strips
  // only (RecordButtonStrip: section header, Text block, Buttons block); page
  // widget headers keep the bare chevron. Group headings render everywhere.
  const recordStrip = isSection || widgetType === 'text' || widgetType === 'buttons';
  return (
    <div className="space-y-3">
      {/* T1051: surface-2, not canvas -- a hint block is not editable, so it must
          not take the white surface, but on a canvas panel `bg-canvas` made it
          vanish entirely (it carries no border). surface-2 is the third layer:
          non-editable emphasis. */}
      <div className="flex items-start gap-2 px-2.5 py-2 rounded-lg bg-surface-2 text-xs text-fg-muted">
        <MousePointerClick size={14} className="shrink-0 mt-0.5 text-fg-faint" />
        <span>{isSection
          ? 'Shown in this section’s header. Context sent: tableId, tableName.'
          : 'Shown in this table’s header. Context sent: tableId, tableName.'}</span>
      </div>
      <ButtonList list={headerList} onListChange={(v) => ch({ buttons: v })} meta={{ tableId: tableId ?? c.tableId ?? null, widgetId, isSection }}
        owner={c} onOwnerPatch={recordStrip ? ch : null} />
    </div>
  );
}
