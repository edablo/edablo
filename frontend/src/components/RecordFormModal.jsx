// SPDX-License-Identifier: AGPL-3.0-or-later
// components/RecordFormModal.jsx
// Create-mode form engine (F8 Slice B). Renders a record FORM (grid+widgets,
// designed in the layouts/forms manager) bound to a NEW empty record, and
// creates the row on submit. Distinct from RecordLayoutEngine (which binds an
// existing {tableId,rowId} for reading/editing): here there is no row yet, so
// field commits accumulate into a local draft (keyed by live field title, like
// the engine's edit draft) and Create POSTs the draft to create_table_row
// (validate_write runs; 422 -> per-field errors).
//
// MAX REUSE: InterfaceCanvas + RECORD_WIDGET_RENDERERS (FieldWidget) -- the same
// render path as the read engine, minus the row-bound fetch/SSE/PATCH machinery.
// Field widgets are forced editable so every field is an input.
//
// Caveat (BACKLOG): attachments are not settable on create (create_table_row
// skips Attachment); link/collaborator fields rely on the editor emitting the
// [{id}] shape create_table_row normalizes. Required/range are enforced server
// side (validate_write); author-defined per-field constraints come later.

import {useState, useEffect, useMemo, useCallback, useRef, useContext, Suspense } from 'react';
import { useTranslation } from 'react-i18next';
import { showToast } from '../utils/toast';
import { X } from 'lucide-react';
import useEscapeKey from '../hooks/useEscapeKey';
import useKioskDirty from '../hooks/useKioskDirty';   // T1534 S3
import { missingRequired, submitErrorText } from '../utils/formRequired';   // T1534 S3: pure required-field rule
import { getBrFields } from '../api/baserow';
import { getRecordForms, putRecordForms, getFieldMeta } from '../api/builder';
import { ProposedFormsContext } from '../context/ProposedFormsContext';
import { submittableData, postRecordForm } from '../utils/recordFormSubmit';   // T2065: the submit request (T1639 target, T2064 timeout)
import { applyFieldMeta } from '../utils/fieldMeta';
import InterfaceCanvas from './InterfaceCanvas';
import SectionedCanvas from './SectionedCanvas';
import { WholeFormContext } from '../hooks/useSeesPerms';   // T697
import lazyWithReload from '../utils/lazyWithReload';   // T1138
// T1591: designer-only, reached from a READER surface -- lazy so it does not
// ride in the chunk that paints a record for someone who will never edit it.
const RecordLayoutDesigner = lazyWithReload(() => import('./RecordLayoutDesigner'), 'recordlayoutdesigner');
import { RECORD_WIDGET_RENDERERS } from '../widgets/recordWidgets/registry';
import { resolveFormDefaults, suppressedDefaultTitles } from '../utils/formDefaults';
import { withPrimarySeed } from '../utils/primarySeed';   // T2077
import useParentLinkLabels from '../hooks/useParentLinkLabels';   // T1933
import useCurrentPersonLinks, { useCollaboratorSeed, usePersonForm } from '../hooks/useCurrentPerson';
import usePrintState from '../hooks/usePrintState';   // T1400: the Wizard page widget publishes its draft for the page PDF
import { hiddenFieldIds } from '../utils/formVisibility';
import { getInterfaceMode, isReadDraft } from '../state/interfaceView';
import { useAuth } from '../context/AuthContext';
import { canEditByRoles } from '../utils/roles';
import { formFieldConfig, formFieldEditable } from '../utils/formFieldEditable';
import FormActionBar from './FormActionBar';
import StepBar from './StepBar';   // T1531: the strip is ONE component now, shared with the stage widget
import useFormDraftKeep from '../hooks/useFormDraftKeep';   // T2056: unsaved input survives leaving the form

// T286: field types omitted from the synthesized default form (computed /
// identity / not settable on create; Attachment is skipped by create anyway).
const SYNTH_SKIP_UIDT = new Set(['Rollup', 'Lookup', 'Formula', 'AutoNumber', 'CreatedTime', 'LastModifiedTime', 'Count', 'UUID', 'Attachment', 'Button']);

// T1306: `inline` renders the same form WITHOUT the overlay, filling its host
// (the Wizard page widget); `wizard` shows one section per step with a step
// bar, Back/Next, and the required check of the CURRENT step before Next.
//
// ⚠ OPEN QUESTION, NOT A RULE (T1533): a step whose fields are ALL hidden by
// conditional visibility still appears, empty, and keeps its number. sectionsView
// filters hidden FIELDS out of a section's layout but never drops the SECTION,
// and stepCount counts them all. Nobody considered that -- unlike the rule in
// requiredMissing, which cites T152 and says why a hidden field must not block.
// It surfaced when the public form copied this shape, where the audience differs:
// here an empty step is seen by the DESIGNER who configured it, there by a
// stranger for whom it is simply a broken screen. Until T1533 answers it, TWO
// places behave this way and neither is a convention to copy.
export default function RecordFormModal({ tableId, form: formProp = null, formId = null, tableName = null, parentCtx = null, viaLink = null, initialValues = null, forcedValues = null, onClose = null, onCreated = null, inline = false, wizard = false, printWidgetId = null, hideTitleBar = false,
  pageId = null, widgetId = null, recordTableId = null, primarySeed = null, button = null }) {   // T1639: the widget this create came from; T2077 picker text -> primary
  const [storedForm, setForm] = useState(formProp);   // what the designer edits
  const [schemaMap, setSchemaMap] = useState({});
  const [form, person] = usePersonForm(storedForm, schemaMap);   // T1931: what this account fills in
  const [draft, setDraft]         = useState({});
  const [errors, setErrors]       = useState({}); // live field title -> message
  const { t } = useTranslation('table');
  const [submitting, setSubmitting] = useState(false);
  const [formErr, setFormErr]     = useState(null);
  const [seeded, setSeeded]       = useState(false);
  // T900: the resolved seed (defaults + caller values, parent link label patched
  // in below) kept aside, so "Clear form" restores exactly the state the form
  // opened in instead of wiping it to empty.
  const seedRef                   = useRef({});

  // T51 S3b: the signed-in user, for seeding a currentUser collaborator field in
  // the form preview (the real submitter is enforced server-side on create).
  const { user: authUser } = useAuth();
  const currentUser = useCollaboratorSeed(authUser);

  // T44 S6e: a form may be sections-mode (form.sections) or legacy flat
  // (form.grid/widgets). `formWidgets` is the FLAT union of every section's body
  // widgets (sections mode) or the form's widgets (flat) -- used by the
  // default-value seed and the required-field check, which iterate all widgets.
  const isSections = Array.isArray(form?.sections);
  const formWidgets = useMemo(() => {
    if (isSections) {
      const w = {};
      (form.sections ?? []).forEach(sec => Object.assign(w, sec.body?.widgets ?? {}));
      return w;
    }
    return form?.widgets ?? {};
  }, [isSections, form]);

  useEffect(() => {
    let alive = true;
    // T112: enrich schema with field_meta (editRoles etc.) so a field the role
    // may not edit renders read-only in the form (FieldWidget canEditByRoles);
    // the server strips any blocked free input on submit regardless.
    Promise.all([
      getBrFields(tableId),
      getFieldMeta(tableId).catch(() => ({})),   // fail-open
    ]).then(([r, fmData]) => {
      if (!alive) return;
      const _fm = fmData?.fields ?? {};
      const sm = {}; (r?.fields ?? []).forEach(f => { sm[f.id] = applyFieldMeta(f, button ? { ..._fm[f.id], editRoles: null } : _fm[f.id] ?? {}); });   // T2700: through a button every field of the form may be filled
      setSchemaMap(sm);
    }).catch(() => {});
    return () => { alive = false; };
  }, [tableId, button]);

  // Resolve the form: explicit prop wins; else load by formId or the table's default.
  // T286: formResolved marks that the collection was actually fetched -- the
  // synthetic-form fallback below must not fire while the answer is unknown
  // (and deliberately does not fire on a fetch error, so a transient failure
  // cannot bypass a designed form's rules with a plain create).
  const [formResolved, setFormResolved] = useState(!!formProp);
  // T913 'deleted' = pinned form gone. T927 'none' = nothing was ever picked.
  // Both open nothing; the copy differs because they are different mistakes.
  const [formIssue, setFormIssue] = useState(null);
  const proposedForms = useContext(ProposedFormsContext)?.[tableId] ?? null;   // T2494: the preview of an AI proposal
  // Designer-in-form state, declared here because the single fetch below feeds it
  // too. designMode: this modal becomes the embedded form designer (see below).
  // formsRef: the whole collection, needed to PUT the envelope back without
  // clobbering sibling forms. formsErr: the read FAILED, which is not the same
  // answer as "this table has no forms" (T897).
  const designMode = getInterfaceMode() === 'design';
  // T939 (epic T940, Designer parity): in design mode the header offers an
  // Edit/Preview switch. Preview renders the SAME live branch an end user gets
  // (canvas + seed effect + FormActionBar, Create fully armed -- the maintainer's call:
  // no half-modes), fed by the CURRENT draft. Entering Preview resets the
  // draft/seed state below, so what shows is a fresh open, exactly like Live.
  // T943: the switch now STARTS on Preview. Every way this modal opens is an
  // end-user gesture on the canvas -- it mounts only from RecordFormHost, i.e.
  // the calendar day button, ListView/TableGrid add, the linked picker and
  // action buttons -- while designing a form goes through RecordLayoutsPanel ->
  // RecordLayoutDesigner and never touches this component. Starting on Edit
  // therefore answered a question nobody asked, and answered it wrong: the Edit
  // branch previews fields through resolveFormDefaults() alone, so a calendar
  // "Create a record on this day" showed the field's stored default (today)
  // instead of the day clicked. The seed was reaching the modal the whole time;
  // that branch just has nothing that reads it. Parity existed but was opt-in,
  // which is the failure mode the epic is about. Edit stays one click away.
  const [designPreview, setDesignPreview] = useState(true);
  const previewing = designMode && designPreview;
  const formsRef = useRef(null);
  const formsRevRef = useRef(null);   // T1025 S2: collection revision, see the loader
  const [formsLoaded, setFormsLoaded] = useState(false);
  const [formsErr, setFormsErr] = useState(false);
  const seededFormRef = useRef(null); // stable seed form when the table has none yet

  // T911: ONE fetch of the forms collection serves both the resolution above and
  // the designer below. They used to fetch independently, and whenever the
  // designer copy landed first, designForm seeded an EMPTY form and mounted the
  // designer on it -- the real form arriving a tick later could no longer replace
  // the designer initial state (it reads its layout prop only at mount). A table
  // WITH a designed form then opened as a bare section under the right form name,
  // and the first edit autosaved that emptiness over the real form.
  useEffect(() => {
    if (formProp) { setForm(formProp); setFormResolved(true); }
    // With an explicit form prop the collection is still needed in Designer mode
    // (saveDesign PUTs the whole envelope); in live mode nothing reads it.
    if (formProp && !designMode) return undefined;
    let alive = true;
    setFormsLoaded(false); setFormsErr(false);
    getRecordForms(tableId).then(r => {
      if (!alive) return;
      const list = proposedForms || (Array.isArray(r?.forms) ? r.forms : []);
      formsRef.current = list;
      // T1025 S2: the revision this list was read at, sent back on every write so
      // a save built on it is refused rather than applied over someone else's.
      formsRevRef.current = Number.isInteger(r?._rev) ? r._rev : null;
      if (!formProp) {
        // T913: a PINNED formId that is gone must not quietly open some other
        // form (nor the synthetic one below) -- the deletion is the answer.
        // Only an unset formId still falls through to the default, then first.
        // T927: an unset formId no longer falls through to the table default,
        // the first form, or the synthetic one below -- it opens nothing.
        const pinned = formId ? (list.find(f => f.formId === formId) ?? null) : null;
        setFormIssue(!formId ? 'none' : (pinned ? null : 'deleted'));
        setForm(pinned);
        setFormResolved(true);
      }
      setFormsLoaded(true);
    }).catch(() => { if (alive) setFormsErr(true); });
    return () => { alive = false; };
  }, [tableId, formProp, formId, designMode, proposedForms]);

  // T286: when the table has NO designed form, synthesize a default create form
  // from the table's editable fields (primary first, one full-width row each) so
  // "+" always opens a fillable form -- the record is created by Create, never
  // by a silent quick-add. formId stays null, which the submit endpoint treats
  // as a plain create. Designer mode is excluded: there the modal seeds the
  // embedded form designer instead (designForm below).
  useEffect(() => {
    if (!formResolved || form || formIssue) return;   // T913/T927: no stand-in, deleted or unpicked
    if (getInterfaceMode() === 'design') return;
    const flds = Object.values(schemaMap).filter(f => f && !SYNTH_SKIP_UIDT.has(f.uidt));
    if (!flds.length) return;
    flds.sort((a, b) => (b.primary === true) - (a.primary === true));
    const grid = [];
    const widgets = {};
    flds.forEach((f, i) => {
      const wid = 'sf_' + f.id;
      grid.push({ i: wid, x: 0, y: i * 2, w: 12, h: 2 });
      widgets[wid] = { type: 'field', config: { fieldId: f.id } };
    });
    setForm({ formId: null, name: 'New record', grid, widgets });
  }, [formResolved, form, formIssue, schemaMap]);

  useEscapeKey(onClose || (() => {}), !inline);
  useKioskDirty('recordform:' + (formId ?? tableId ?? '?'), draft, seedRef);   // T1534 S3
  const [step, setStep] = useState(0);   // T1306: wizard step
  // T1400: publish what this form is showing so a page PDF paints it as a filled
  // document (backend/pdf_form.py). Values are the user's own unsaved input -- the one
  // named exception to "query, not values": nothing here was fetched, nothing can leak;
  // the form's structure and the role strip are still resolved on the server. No form
  // (unset / deleted formId) -> null -> placeholder, never a synthetic form on paper.
  usePrintState(printWidgetId, () => (form && isSections
    ? { kind: 'wizard', tableId: Number(tableId), formId: form.formId || '', step, draft: { ...draft } }
    : null));

  // Seed the draft with per-field default values from the form config (once ready).
  // Shared resolver (utils/formDefaults) so the runtime prefill matches exactly
  // what the designer previews. today/now resolve to the client clock;
  // parentRecord (S3c) seeds the record this form was opened from (label enriched
  // by the async effect below); currentUser (S3b) seeds the signed-in user into a
  // collaborator field for preview (server enforces on submit). Static as-is.
  useEffect(() => {
    if (seeded) return;
    if (!Object.keys(formWidgets).length || !Object.keys(schemaMap).length) return;
    const seed = resolveFormDefaults(formWidgets, schemaMap, { parentCtx, currentUser });
    // T273b/T863: caller-provided seed values ({fieldTitle: value}) land on top of
    // the form's own defaults; anything the user already typed (`...d`) still wins
    // over both. A seed lands ONLY on fields that are PRESENT in the resolved form
    // and genuinely editable there -- same predicate the renderer uses (locked /
    // currentUser-forced fields are read-only, computed uidts have no input,
    // role-blocked input is stripped server-side anyway). A key the form does not
    // show must not ride the draft into the record; the calendar's date seed keeps
    // working either way (its post-create patch covers the form-without-the-date-
    // field case by design).
    //
    // T915 splits the caller's seed into TWO layers, weakest first:
    //   initialValues -- INFERRED from context (the T863 filter prefill). It
    //     fills only what the stronger layers left empty (T926 refined this from
    //     "skip any field that DECLARES a default" -- see the gate below).
    //     Consequence accepted with the ticket: a default that contradicts the
    //     active filter makes the new record drop out of the filtered view,
    //     which is now the designer's choice rather than a surprise.
    //   forcedValues -- a DIRECT gesture (the calendar "+" on a specific day).
    //     The user pointed at that value, so it outranks the stored default.
    if (initialValues || forcedValues || primarySeed) {
      const seedable = new Set();
      Object.values(formWidgets).forEach(widget => {
        if (widget?.type !== 'field') return;
        const cfg = widget.config || {};
        const fs = schemaMap[cfg.fieldId];
        if (!fs?.title) return;
        if (SYNTH_SKIP_UIDT.has(fs.uidt)) return;
        // T900: same predicate the renderer uses (locked / currentUser-forced).
        if (!formFieldEditable(cfg)) return;
        if (!canEditByRoles(fs.editRoles, authUser)) return;
        seedable.add(fs.title);
      });
      // T915/T926: an inferred value fills a field the stronger layers left
      // EMPTY. Deciding this on the resolved seed rather than on the presence of
      // a default is the whole point: "Auto -> Parent record" on a form opened
      // WITHOUT a parent declares a default that resolves to nothing, and gating
      // on the declaration alone left such a field blank while the active filter
      // was sitting right there with the answer. A default that actually
      // produced a value is already in `seed` and is not overwritten here.
      // Explicit None is the one config that suppresses inference outright.
      const suppressed = suppressedDefaultTitles(formWidgets, schemaMap);
      Object.entries(withPrimarySeed(initialValues, primarySeed, schemaMap) || {}).forEach(([t, v]) => {   // T2077
        if (seedable.has(t) && seed[t] === undefined && !suppressed.has(t)) seed[t] = v;
      });
      Object.entries(forcedValues || {}).forEach(([t, v]) => {
        if (seedable.has(t)) seed[t] = v;
      });
    }
    seedRef.current = seed;                     // T900: what "Clear form" restores
    if (Object.keys(seed).length) setDraft(d => ({ ...seed, ...d }));
    setSeeded(true);
  }, [formWidgets, schemaMap, seeded, parentCtx, currentUser, initialValues, forcedValues, authUser, primarySeed]);

  // T51 S3c / T1933: name every parent link chip the seed left id-only.
  const rearmParentLabels = useParentLinkLabels({ formWidgets, schemaMap, tableId, parentCtx, seedRef, setDraft });
  useCurrentPersonLinks({ person, formWidgets, schemaMap, tableId, seeded, seedRef, setDraft });   // T1931

  const grid    = form?.grid ?? [];
  const widgets = form?.widgets ?? {};
  // T152: field ids currently hidden by conditional visibility (visibleWhen),
  // recomputed live as the draft changes. Cascades: a field whose controller is
  // hidden goes hidden too (fixpoint inside the helper).
  const hiddenFields = useMemo(
    () => hiddenFieldIds(formWidgets, draft, schemaMap),
    [formWidgets, draft, schemaMap]
  );
  const flatLayout = useMemo(() => grid.map(g => ({
    id: g.i, type: widgets[g.i]?.type ?? '', config: widgets[g.i]?.config ?? {},
    x: g.x ?? 0, y: g.y ?? 0, w: g.w ?? 12, h: g.h ?? 2,
  })).filter(it => !(it.type === 'field' && hiddenFields.has(it.config?.fieldId))),
  [grid, widgets, hiddenFields]);
  // T44 S6e: sections-mode forms render through the shared SectionedCanvas (same
  // renderWidget machinery as the read engine S6c). Adapt each section's
  // grid+widgets into the page-section shape SectionedCanvas expects.
  const sectionsView = useMemo(() => {
    if (!isSections) return null;
    return { sections: (form.sections ?? []).map(sec => ({
      id: sec.id, header: sec.header ?? {},
      body: { kind: 'composer', layout: (sec.body?.grid ?? []).map(g => ({
        id: g.i, type: sec.body?.widgets?.[g.i]?.type ?? '', config: sec.body?.widgets?.[g.i]?.config ?? {},
        x: g.x ?? 0, y: g.y ?? 0, w: g.w ?? 12, h: g.h ?? 2,
      })).filter(it => !(it.type === 'field' && hiddenFields.has(it.config?.fieldId))) },
    })) };
  }, [isSections, form, hiddenFields]);
  const hasContent = isSections ? Object.keys(formWidgets).length > 0 : flatLayout.length > 0;
  // T1306: one section per step; a section's title names it, blank = "Step N".
  // ⚠ An ALL-HIDDEN step still shows, empty: OPEN question (T1533), not a rule.
  const stepCount = wizard && isSections ? (sectionsView?.sections?.length ?? 0) : 0;
  const stepView = useMemo(() => {
    if (!wizard || !sectionsView) return sectionsView;
    const secs = sectionsView.sections ?? [];
    const i = Math.min(step, Math.max(0, secs.length - 1));
    return { sections: secs.slice(i, i + 1) };
  }, [wizard, sectionsView, step]);
  const stepTitles = useMemo(() => (sectionsView?.sections ?? []).map((s, i) => (s.header?.title || '').trim() || t('recordForm.step', { n: i + 1 })), [sectionsView, t]);

  // ── Designer-in-form ──────────────────────────────────────────────────────
  // When the current session is in Designer mode this create-form modal becomes a
  // live FORM DESIGNER: the SAME RecordLayoutDesigner the forms manager uses
  // (isForm + autoSave), embedded in the modal body, so a form opened from a
  // button / linked +New is editable in place -- no Raw Data detour (parity with
  // editing a record-detail layout inline). Live / View-As keep the read-only
  // create runtime below. The gate is the same signal record-detail's editMode
  // reflects: interface mode === 'design' (only ever set for a user who canDesign).
  // T911: designMode / formsRef / formsLoaded / formsErr / seededFormRef live
  // next to the single forms fetch at the top of this component.

  // The form the embedded designer edits: the resolved form, or -- if the table
  // has no form yet -- a freshly seeded sections-mode form, so "open in designer"
  // always works (mirrors how record-detail GET always yields a default layout).
  const designForm = useMemo(() => {
    if (!designMode) return null;
    if (storedForm?.formId) return storedForm;
    // T927: no seeding a form called "New form" when nothing is pinned -- that is
    // the accidental creation with a junk name T925 removed from the manager,
    // and the manager is now the only place a form comes into existence.
    if (formIssue) return null;
    // T911: seed ONLY once the collection is known to be formless. formResolved
    // and formsLoaded now flip together (one fetch) and a failed read flips
    // neither, so a transient error cannot pass for "no designed form".
    if (!formResolved || !formsLoaded) return null;
    if (!seededFormRef.current) {
      const sid = () => Math.random().toString(16).slice(2, 10);
      seededFormRef.current = {
        formId: 'fm_' + sid(),
        name: 'New form',
        sections: [{ id: 'sec_' + sid(), header: { visible: false, title: '', frameStyle: 'border', bgColor: 'none', buttons: [], print: true }, body: { kind: 'composer', grid: [], widgets: {} } }],
        headerGrid: [], headerWidgets: {},
      };
    }
    return seededFormRef.current;
  }, [designMode, storedForm, formIssue, formResolved, formsLoaded]);
  // The Designer reads only `layoutId` as its id -> shim formId in (parity w/ manager).
  const designShim = useMemo(() => (designForm ? { ...designForm, layoutId: designForm.formId } : null), [designForm]);

  // Persist the designer's autosaved output. Mirrors RecordLayoutsPanel.applyDesign
  // for the forms kind: merge the design payload into the matching form (append if
  // it is the freshly seeded one) and PUT the whole collection; putRecordForms
  // lights the Publish badge (signalInterfaceDirty), the broadcast drops other
  // hosts' caches. End-users keep seeing the published form until Publish; the
  // Designer itself never writes the API (single source of persistence).
  const saveDesign = useCallback(async (layoutId, design) => {
    const base = Array.isArray(formsRef.current) ? formsRef.current : [];
    // Whether this form is one the modal just seeded decides, further down,
    // whether "missing from the server's list" means "new" or "deleted".
    const wasNew = !base.some(f => f.formId === layoutId);
    const applyTo = (list) => (list.some(f => f.formId === layoutId)
      ? list.map(f => (f.formId === layoutId ? { ...f, ...design } : f))
      : [...list, { formId: layoutId, name: seededFormRef.current?.name || 'New form', ...design }]);
    const next = applyTo(base);
    formsRef.current = next;
    // T939: keep the modal's own `form` in step with the draft, so the Preview
    // side of the switch always renders what was JUST edited. Same-formId
    // update only -- designShim keys the designer on layoutId, which does not
    // change here, so this cannot remount the editor mid-drag.
    const mine = next.find(f => f.formId === layoutId);
    if (mine) setForm(mine);
    const commit = (r) => {
      if (Array.isArray(r?.forms)) formsRef.current = r.forms;
      if (Number.isInteger(r?.rev)) formsRevRef.current = r.rev;
      window.dispatchEvent(new CustomEvent('edablo:record-forms-changed', { detail: { tableId } }));
    };
    try {
      commit(await putRecordForms(tableId, { forms: next }, { baseRev: formsRevRef.current }));
    } catch (e) {
      /* best-effort: designer retains local edits, retries on next change */
      if (!e?.isStaleCollection) return;
      // T1025 S2: this autosave's base went stale (the manager saved, or another
      // tab did). Retrying with the SAME base would fail forever and in silence
      // -- worse than the overwrite this ticket set out to stop. So rebase once:
      // re-read, re-apply only THIS form's design onto the current list, write
      // that. Nobody else's form is carried over from the stale snapshot, so the
      // refusal still does its job; what is dropped is only this client's stale
      // view of forms it was not editing.
      try {
        const fresh = await getRecordForms(tableId);
        if (!Array.isArray(fresh?.forms)) return;
        // A form that existed in the base and is gone from the current list was
        // DELETED by someone. Re-adding it here would be exactly the
        // resurrection T1025 exists to prevent, so the delete wins.
        if (!wasNew && !fresh.forms.some(f => f.formId === layoutId)) return;
        const rebased = applyTo(fresh.forms);
        formsRef.current = rebased;
        formsRevRef.current = Number.isInteger(fresh?._rev) ? fresh._rev : null;
        const remine = rebased.find(f => f.formId === layoutId);
        if (remine) setForm(remine);
        commit(await putRecordForms(tableId, { forms: rebased }, { baseRev: formsRevRef.current }));
      } catch { /* give up quietly: the next design change tries again from a fresh base */ }
    }
  }, [tableId]);

  // ── Inline rename (T926) ──────────────────────────────────────────────────
  // While designing, this header is the only place a form's name is on screen,
  // and the only control that could CHANGE it was the row input in the forms
  // manager -- so a rename meant closing the form, opening the manager, renaming
  // and coming back. Here the title itself is the control. Designer mode only:
  // an end-user filling the form has no business renaming it, and View-As has to
  // look like what the end-user gets.
  const [renaming, setRenaming] = useState(false);
  const [nameDraft, setNameDraft] = useState('');
  // Local echo of the name so the header updates on the spot. The seeded form
  // lives in a REF (designForm memoizes it), so a rename made before the first
  // autosave has persisted it would have nothing reactive to re-render from.
  const [nameOverride, setNameOverride] = useState(null);
  const boundFormId = form?.formId ?? designForm?.formId ?? null;
  useEffect(() => { setNameOverride(null); setRenaming(false); }, [boundFormId]);
  const displayName = nameOverride ?? form?.name ?? designForm?.name ?? 'New record';
  // designShim gates on the collection actually being loaded (T911) and is null
  // for both non-states (T927), so there is no renaming a form that is deleted,
  // unpicked, or still an open question.
  // T939: entering Preview shows a FRESH open, exactly what an end user gets --
  // draft, errors and the seed flag reset so the seed effect re-runs against
  // the current form/parentCtx/initialValues. Values typed while previewing are
  // deliberately not carried across an Edit round-trip: the point of Preview is
  // the first-open state, not a scratchpad.
  useEffect(() => {
    if (!previewing) return;
    setDraft({}); setErrors({}); setFormErr(null);
    setSeeded(false);
    rearmParentLabels();
  }, [previewing, rearmParentLabels]);

  const canRename = designMode && !designPreview && !formIssue && !!designShim;

  const applyRename = useCallback((raw) => {
    const name = (raw ?? '').trim();
    // Empty is REFUSED, not saved: a nameless form is unfindable in the manager
    // and in every picker that lists it (the rule T925 put on creation).
    if (!name || name === displayName) return;
    const id = boundFormId;
    setNameOverride(name);
    setForm(f => (f ? { ...f, name } : f));
    // T927 left the seeded form all but unreachable (a form is born in the
    // manager now), but saveDesign still appends by that ref, so keep the two
    // in step rather than leave a rename the append would silently discard.
    if (seededFormRef.current?.formId === id) {
      seededFormRef.current = { ...seededFormRef.current, name };
    }
    const list = Array.isArray(formsRef.current) ? formsRef.current : [];
    if (!id || !list.some(f => f.formId === id)) return;
    const next = list.map(f => (f.formId === id ? { ...f, name } : f));
    formsRef.current = next;
    // The same whole-envelope PUT + broadcast saveDesign uses: a rename is a
    // change to the collection like any other, so it lights Publish too and the
    // manager / pickers pick it up without a reload.
    putRecordForms(tableId, { forms: next }, { baseRev: formsRevRef.current }).then(r => {
      if (Array.isArray(r?.forms)) formsRef.current = r.forms;
      if (Number.isInteger(r?.rev)) formsRevRef.current = r.rev;
      window.dispatchEvent(new CustomEvent('edablo:record-forms-changed', { detail: { tableId } }));
    }).catch(() => { /* best-effort: header keeps the typed name, next autosave re-sends it */ });
  }, [displayName, boundFormId, tableId]);

  // One settle guard for all three exits (Enter, blur, Escape): confirming
  // unmounts the input, and the blur that unmount can fire must not run the save
  // a second time -- nor must Escape's cancel be undone by it.
  const renameSettledRef = useRef(false);
  const startRename = useCallback(() => {
    renameSettledRef.current = false;
    setNameDraft(displayName);
    setRenaming(true);
  }, [displayName]);
  const settleRename = useCallback((save) => {
    if (renameSettledRef.current) return;
    renameSettledRef.current = true;
    setRenaming(false);
    if (save) applyRename(nameDraft);
  }, [applyRename, nameDraft]);
  // Escape cancels the rename instead of closing the whole modal: the escape
  // stack hands the key to the topmost handler, and this one is pushed above the
  // modal's own because it registers later in hook order.
  const cancelRename = useCallback(() => settleRename(false), [settleRename]);
  useEscapeKey(cancelRename, renaming);

  const commitField = useCallback((title, v) => {
    setDraft(d => ({ ...d, [title]: v }));
    setErrors(e => { if (!(title in e)) return e; const n = { ...e }; delete n[title]; return n; });
  }, []);

  const renderWidget = useCallback((widget, ctx) => {
    // T908: a `linked` widget needs a host row (LinkedViewWidget gates its actions
    // on rowId != null) and there is none while creating a record. The designer
    // normalizes such widgets on load, but a form saved before that fix and not
    // reopened since still carries one -- render it through the field renderer,
    // whose picker folds link ops into the draft instead of PATCHing a row.
    const wType = widget.type === 'linked' ? 'field' : widget.type;
    const Renderer = RECORD_WIDGET_RENDERERS[wType];
    if (!Renderer) return <div className='h-full flex items-center justify-center bg-canvas rounded-xl text-xs text-fg-muted'>{widget.type}</div>;
    const isField = wType === 'field';
    // T51 S2: a locked form field renders read-only (no input frame) but its
    // seeded default value still goes to the draft and gets submitted. Unlocked
    // fields stay editable as before. T51 S3b: a currentUser collaborator field
    // is always read-only -- its value is server-forced to the submitter, so an
    // editable chip would only mislead (any client edit is discarded on submit).
    // T900: that bridge (form `locked` -> renderer `editable`) now lives in
    // utils/formFieldEditable, shared with the designer's form preview.
    const cfg = isField ? formFieldConfig(widget.config) : (widget.config ?? {});
    const fTitle = schemaMap?.[widget.config?.fieldId]?.title;
    return (
      <Renderer
        config={cfg}
        record={draft}
        schemaMap={schemaMap}
        tableId={tableId}
        rowId={null}
        editing={true}
        draft={draft}
        onCommitField={commitField}
        allowLinkEdit={true}
        fieldError={fTitle ? errors[fTitle] : undefined}
        onAutoHeight={ctx?.setHeightOverride}
        {...(isField ? {
          // T948: this modal is the only host that knows BOTH ids the server
          // needs to resolve a create-form's per-instance link-picker filter --
          // which form (form.formId) and which placement inside it (widget.id).
          // Computed here, at the sender, rather than rediscovered by every
          // renderer downstream (Key learning T943/T945 rule c: context handed
          // out at the receiver reaches only the receivers someone remembered).
          // nsDraft: form WRITES always land in the draft namespace and this
          // modal already reads its form with withDraft(), so the picker has to
          // read the same one -- otherwise the designer sets a filter and
          // Preview keeps showing the published one. T949: the predicate is
          // isReadDraft(), the very flag withDraft() uses, rather than a local
          // design-mode check: it also covers View-As and bakes in the
          // can-design / namespaced-tenant gates, so the picker can never ask
          // for a namespace the config read did not come from.
          formId: form?.formId ?? null,
          recordWidgetId: widget.id,
          nsDraft: isReadDraft() ? 1 : 0,
        } : {})}
      />
    );
  }, [draft, schemaMap, tableId, commitField, errors, form?.formId]);

  // T900: restore the form to the state it opened in -- resolved defaults and
  // caller-provided seed values come back, everything else goes empty, and the
  // required-field errors clear with it. T2056: back at the seed = the kept draft is dropped.
  const clearForm = useCallback(() => { setDraft({ ...(seedRef.current ?? {}) }); setErrors({}); setFormErr(null); }, []);
  const draftKeep = useFormDraftKeep({ enabled: !designMode, tableId, formId: formId ?? form?.formId, parentCtx, draft, setDraft, seedRef, seeded, formWidgets, schemaMap, forcedValues });

  // Required-field check (form-create semantics). T1306: takes the widget map
  // to check, so the wizard can run it on the current step's widgets alone.
  // The rule itself is pure and lives in utils/formRequired.js.
  const requiredMissing = (w) => missingRequired(w, hiddenFields, schemaMap, draft);

  // T1306: Next validates the step being left; the last step submits.
  const stepWidgets = (i) => (form?.sections?.[i]?.body?.widgets ?? {});
  const nextStep = () => {
    const missing = requiredMissing(stepWidgets(step));
    if (Object.keys(missing).length) { setErrors(missing); setFormErr(t('recordForm.fillRequired')); return; }
    setErrors({}); setFormErr(null); setStep(s => Math.min(s + 1, stepCount - 1));
  };
  const prevStep = () => { setErrors({}); setFormErr(null); setStep(s => Math.max(0, s - 1)); };

  const submit = async () => {
    const missing = requiredMissing(formWidgets);
    if (Object.keys(missing).length) { setErrors(missing); setFormErr(t('recordForm.fillRequired')); return; }
    setSubmitting(true); setFormErr(null);
    try {
      // T152 hidden-field strip + T51 S4 form-aware endpoint + T2064 90 s ceiling:
      // the request lives in utils/recordFormSubmit.js (T2065), the answers stay here.
      const data = submittableData(draft, hiddenFields, schemaMap);
      const res = await postRecordForm({ tableId, ctx: { pageId, widgetId, recordTableId }, formId: form?.formId, data, parentCtx, viaLink, button });
      const pf = Object.values(schemaMap).find(f => f.primary);
      const label = pf ? (res?.[pf.title] ?? '') : '';
      // T1168: say which of the two things happened. The server has answered
      // `created` since T1071 and nobody was showing it, so a form with a key
      // field could overwrite somebody's record while looking exactly like an
      // add. The message lives HERE rather than in each caller on purpose:
      // there are four of them (page, link picker, calendar, record button) and
      // the ticket's own warning is that a second copy of this sentence is how
      // they drift. `created === false` and not `!created`, so the plain-create
      // path -- a table with no form, which answers without the flag -- keeps
      // reading as a creation instead of silently claiming an update.
      // T1590: the server strips a value this role may not edit (editRoles) and
      // then saves the rest. Until now that was indistinguishable from a clean
      // save: the person typed a number, got "Record created.", and the number
      // was not there. `skippedFields` comes from the SAME pass that dropped
      // them (_enforce_form), never from a second copy of the rule here -- a
      // client-side re-check would drift the first time roles change and start
      // naming fields that actually saved. Absent key = the server did not drop
      // anything, which is why this reads presence and not an empty array.
      const skipped = Array.isArray(res?.skippedFields) ? res.skippedFields : [];
      if (res?.linkedFailed) showToast(t('actions.linkedFailed'), 'error');   // T2602
      else if (skipped.length) {
        showToast(t('toast.recordSavedFieldsSkipped', { count: skipped.length, fields: skipped.join(', ') }), 'error');
      } else {
        showToast(res?.created === false ? t('toast.recordUpdated') : t('toast.recordCreated'), 'info');
      }
      draftKeep.forget(); onCreated?.(res, label);   // T2056: created -- the kept draft must not come back
      if (inline) { clearForm(); setStep(0); } else onClose?.();
    } catch (e) {
      if (e?.fieldErrors && typeof e.fieldErrors === 'object') {
        setErrors(e.fieldErrors);
        setFormErr(submitErrorText(e.fieldErrors, formWidgets, hiddenFields, schemaMap));   // T1846
      } else if (e?.isTimeout) {
        // T2064: a timeout is NOT a failed write -- the server may still finish it.
        setFormErr(t('recordForm.serverSlow'));
      } else {
        setFormErr(e?.message || t('recordForm.createFailed'));
      }
    } finally {
      setSubmitting(false);
    }
  };

  // T101: rendered as a centered modal (capped width + height, internal scroll)
  // rather than a full-screen fill, per the maintainer -- the +New record form opened from
  // the linked-record picker should float over the page, not take the whole screen.
  // Same SectionedCanvas / InterfaceCanvas the embedded designer uses, in the panel.
  // T1306: inline = no overlay, no card chrome; the host box is the frame.
  // T1846: an ELEMENT, not a component defined in render -- that is a new type per render, so every
  // designer autosave (setForm) remounted the designer and closed its open setup panel.
  const shellProps = inline
    ? { className: 'h-full flex flex-col bg-surface overflow-hidden', 'data-form-inline': '1' }
    : { className: 'fixed inset-0 z-[75] flex items-center justify-center bg-backdrop p-0 md:p-4', onMouseDown: () => setTimeout(() => onClose?.(), 0) };   // T2056: the focused field blur-commits into the draft first
  return (
    <div {...shellProps}>
      {/* T711: below md the form IS the screen (w-full h-full, no radius) -- a centred
          88vh card re-centred under the soft keyboard and hid its own footer. */}
      <div className={inline ? 'flex flex-col h-full min-h-0' : ('flex flex-col bg-canvas md:rounded-2xl shadow-modal overflow-hidden w-full h-full md:w-[min(760px,var(--overlay-max-w))] ' + (designMode ? 'md:h-[88vh]' : 'md:h-auto md:max-h-[88dvh]'))} onMouseDown={e => e.stopPropagation()}>
      {/* T1468: the host may already be showing a title. On a page the wizard then
          stacked three of them -- the widget's title, the form's name, the step's
          section header -- and on a phone that was 40% of the screen before the
          first field. The bar goes only when it would carry NOTHING ELSE: in
          design mode it holds the rename and the Edit/Preview switch, so it stays. */}
      {!(hideTitleBar && !designMode && !canRename) && (
      <div className='flex items-center gap-2 px-3 md:px-5 py-3 border-b border-line shrink-0 bg-surface'>
        {renaming ? (
          <input autoFocus value={nameDraft} onChange={e => setNameDraft(e.target.value)}
            onKeyDown={e => { if (e.key === 'Enter') settleRename(true); }}
            onBlur={() => settleRename(true)}
            placeholder={t('recordForm.formName')} aria-label={t('recordForm.formName')}
            className='flex-1 min-w-0 text-sm font-semibold px-2 py-1 rounded-lg border border-line bg-canvas text-fg focus:outline-none focus:border-accent' />
        ) : canRename ? (
          <button type='button' onClick={startRename} title={t('recordForm.renameForm')}
            className='flex-1 min-w-0 text-left text-sm font-semibold text-fg truncate px-2 py-1 -mx-2 rounded-lg hover:bg-surface-2'>
            {displayName + (tableName ? ' - ' + tableName : '')}
          </button>
        ) : (
          <h2 className='text-sm font-semibold text-fg flex-1 truncate'>{displayName + (tableName ? ' - ' + tableName : '')}</h2>
        )}
        {/* T939: the parity switch. Preview is the SAME branch an end user
            renders -- not a lookalike -- so what it shows cannot drift. */}
        {designMode && !formIssue && !!designShim && (
          <div className='flex items-center gap-0.5 shrink-0 border border-line rounded-lg p-0.5 bg-canvas'>
            {[['edit', t('recordForm.edit')], ['preview', t('recordForm.preview')]].map(([k, label]) => (
              <button key={k} type='button' onClick={() => setDesignPreview(k === 'preview')}
                className={'text-xs px-2 py-1 rounded-lg ' + ((k === 'preview') === designPreview
                  ? 'bg-surface text-fg font-semibold shadow-sm'
                  : 'text-fg-muted hover:text-fg')}>
                {label}
              </button>
            ))}
          </div>
        )}
        {!inline && <button onClick={onClose} aria-label={t('recordForm.close')} className='p-1.5 rounded-lg hover:bg-surface-2 text-fg-muted'><X size={16} /></button>}
      </div>
      )}
      {stepCount > 1 && !designMode && (
        <div className='px-3 md:px-5 pt-3 shrink-0' data-wizard-steps='1' data-toolbar>
          {/* T711: the step bar scrolls sideways instead of clipping steps 3+ on a phone */}
          <StepBar steps={stepTitles} index={step} canPick={(i) => i < step}
                   onPick={(i) => { setErrors({}); setFormErr(null); setStep(i); }} />
        </div>
      )}
      {designMode && !designPreview ? (
        <div className='flex-1 min-h-0 relative overflow-hidden'>
          {designShim ? (
            /* T911: the bound form identity keys the designer -- it reads its
               layout prop only at mount, so a change of form must remount it
               instead of leaving the previous form state on screen. */
            <Suspense fallback={null}><RecordLayoutDesigner
              key={designShim.layoutId}
              embedded
              autoSave
              hideClose
              isForm
              tableId={tableId}
              tableName={tableName}
              layout={designShim}
              onApply={saveDesign}
              rowId={null}
            /></Suspense>
          ) : (
            <div className='absolute inset-0 flex items-center justify-center text-xs text-fg-faint italic'>
              {formsErr ? t('recordForm.loadFailed')
                : formIssue ? t('recordForm.noFormDesigner')
                : t('recordForm.loadingForm')}
            </div>
          )}
        </div>
      ) : (
      <div className='flex-1 min-h-0 overflow-y-auto p-5'>{draftKeep.banner}
        {formIssue ? (
          <p className='text-xs text-fg-faint italic px-1 py-6 text-center'>
            {formIssue === 'none'
              ? t('recordForm.noFormSelected')
              : t('recordForm.formDeleted')}
          </p>
        ) : !hasContent ? (
          <p className='text-xs text-fg-faint italic px-1 py-6 text-center'>{t(form ? 'recordForm.formEmpty' : formsErr ? 'recordForm.loadFailed' : 'recordForm.loadingForm')}</p>
        ) : isSections ? (
          <WholeFormContext.Provider value><SectionedCanvas key={wizard ? 'step' + step : 'all'} view={stepView} editMode={false} renderWidget={renderWidget} bareWidgets collapsible={!wizard} /></WholeFormContext.Provider>
        ) : (
          <WholeFormContext.Provider value><InterfaceCanvas view={{ layout: flatLayout }} editMode={false} renderWidget={renderWidget} bareWidgets /></WholeFormContext.Provider>
        )}
      </div>
      )}
      {/* T900: one shared footer (submit + Clear form). In designer EDIT mode the
          embedded designer renders its own preview bar, so this one stays out;
          in T939 Preview it is back, Create fully armed (parity with Live). */}
      {(!designMode || designPreview) && !formIssue && (stepCount > 1 && step < stepCount - 1 ? (
        <div data-toolbar className='flex items-center gap-2 px-3 md:px-5 py-3 border-t border-line shrink-0 bg-surface' data-wizard-nav='1'>
          {formErr && <span className='text-xs text-red-500 truncate'>{formErr}</span>}
          <div className='ml-auto flex items-center gap-2'>
            {step > 0 && <button type='button' onClick={prevStep} className='rounded-lg border border-line px-3 h-8 text-xs text-fg-2 hover:bg-surface-2'>Back</button>}
            <button type='button' onClick={nextStep} className='rounded-lg bg-accent px-3 h-8 text-xs font-medium text-accent-fg hover:bg-accent-strong' data-wizard-next='1'>Next</button>
          </div>
        </div>
      ) : (
        <div className={stepCount > 1 ? 'flex items-stretch' : ''}>
          {stepCount > 1 && step > 0 && <button type='button' onClick={prevStep} className='self-center ml-5 rounded-lg border border-line px-3 h-8 text-xs text-fg-2 hover:bg-surface-2'>Back</button>}
          <div className='flex-1 min-w-0'>
            <FormActionBar
              submitLabel={form?.submitLabel}
              onSubmit={submit}
              onClear={clearForm}
              busy={submitting}
              disabled={!hasContent}
              error={formErr}
            />
          </div>
        </div>
      ))}
      </div>
    </div>
  );
}
