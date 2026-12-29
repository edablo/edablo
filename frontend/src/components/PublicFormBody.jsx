// SPDX-License-Identifier: AGPL-3.0-or-later
// components/PublicFormBody.jsx — T941 (child of epic T940, Designer parity).
// The ONE renderer of the public form surface. pages/PublicFormPage.jsx (the
// anonymous /f/<token> page) and the designer's "Preview public form" in
// StandingFormLinkModal both mount THIS component, so what the designer
// previews is exactly what an anonymous visitor gets. Field controls
// deliberately stay plain HTML inputs (no schemaMap / session machinery):
// the public channel renders with zero panel context, and the preview must
// not be more capable than the page. The submit transport belongs to the
// caller -- the page posts with its token, the preview posts to the authed
// preview endpoint -- both through the onSubmit prop.

import { splitBySize, sizeNote } from '../utils/fileSizeLimits.js';   // T2705
import { useState, useMemo, useRef } from "react";
import { useTranslation } from "react-i18next";
import { evalVisibleWhen } from "../utils/formVisibility";   // T1533 slice 2: ONE evaluator, shared with the panel
import { dateRange, canCommitDate } from "../utils/dateAllowance";   // T2266: field "Date allowance" rule
import { Send, RotateCcw, Paperclip, X } from "lucide-react";
import StepBar from './StepBar';   // T2479: the one strip, wraps on a phone

const inputCls = `w-full border border-line bg-surface text-fg rounded-xl px-3 py-2.5 text-sm
                  focus:outline-none focus:border-edablo`;

function initialValue(f) {
  const v = f.value;
  if (f.type === "boolean") return !!v;
  if (f.type === "single_select") return (v && typeof v === "object" ? v.value : v) ?? "";
  if (f.type === "file") return Array.isArray(v) ? v : [];
  if (f.type === "multiple_select")
    return Array.isArray(v) ? v.map(x => (x && typeof x === "object" ? x.value : x)).filter(Boolean) : [];
  if (f.type === "date") {
    const s = typeof v === "string" ? v : "";
    return f.includeTime ? s.slice(0, 16) : s.slice(0, 10);
  }
  if (v === null || v === undefined) return "";
  return String(v);
}

// T903: ONE reset for every path that returns the form to its starting point
// (first mount, "Clear form"; the host remounts via key for "Submit another").
// Update links start on the record's current values, create links on nothing
// -- both live in f.value, so there is no second computation of "initial".
function initialVals(form) {
  const out = {};
  for (const f of form?.fields || []) out[f.name] = initialValue(f);
  return out;
}

function outValue(f, v) {
  if (f.type === "boolean") return !!v;
  // The list of file objects the upload endpoint returned, verbatim -- Baserow's
  // file field reads `name` from each and ignores the rest. An empty list is a
  // real value here (it CLEARS the field), not a blank to be turned into null.
  if (f.type === "file") return Array.isArray(v) ? v : [];
  if (f.type === "multiple_select") return (v || []).join(", ");   // panel shape; server normalizes
  if (f.type === "number" || f.type === "rating") return v === "" ? null : v;
  if (typeof v === "string" && v.trim() === "") return null;       // empty input clears the field
  return v;
}

// T2638: a note of the form's own designer (a locked text on a create link) may name a page, for
// example the privacy text; its https address can be clicked. Never on a link to one record: there
// the text can come from anybody.
function withLinks(text) {
  return String(text).split(/(https:\/\/[^\s<>"]+[^\s<>".,;:!?)])/).map((part, i) => i % 2
    ? <a key={i} href={part} target="_blank" rel="noopener noreferrer" className="text-accent-strong underline break-all">{part}</a>
    : part);
}

// T1596: the code -> sentence map that api/client.js:58 applies on the authed
// side, applied here for the anonymous one. Without it a visitor saw the raw
// code ("not_a_number"), because this component read err.code and printed it.
function fieldErrorText(e, t) {
  if (!e) return null;
  if (typeof e === "string") return e;
  if (e.code) return t(`errors.${e.code}`, { ...(e.params || {}), defaultValue: e.code });
  return t("publicForm.invalidValue");
}

// T1533: the attachment control. It holds the Baserow file objects the upload
// endpoint handed back -- {name, visible_name, size, mime_type, is_image} -- and
// the submit sends exactly that list, which is the shape a Baserow file field
// accepts. There is deliberately no PREVIEW: the public upload response carries
// no url (it would be tenant structure), so the visitor gets the filename and
// the size, which is what they need to know their file arrived.
function FileInput({ f, value, onChange, onUpload }) {
  const { t } = useTranslation("common");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState(null);
  const files = Array.isArray(value) ? value : [];
  const maxFiles = f.maxFiles || 5;

  const pick = async (list) => {
    const chosen = Array.from(list || []);
    if (!chosen.length || !onUpload) return;
    setBusy(true); setErr(null);
    const done = [];
    const sized = splitBySize(chosen, f, files);   // T2705
    if (sized.refused.length) setErr(sizeNote(sized.refused));
    for (const file of sized.keep) {
      if (files.length + done.length >= maxFiles) break;
      try {
        done.push(await onUpload(file, f.name));
      } catch (e) {
        // The server's sentence, not ours: it knows whether this was the size
        // cap, the pace or a dead link, and it deliberately says the same thing
        // for several of those.
        setErr(e?.message || t("publicForm.uploadFailed"));
      }
    }
    if (done.length) onChange([...files, ...done]);
    setBusy(false);
  };

  return (
    <div className="space-y-1.5">
      {files.map((x, i) => (
        <div key={(x.name || '') + i} className="flex items-center gap-2 text-xs text-fg">
          <Paperclip size={14} className="text-fg-faint shrink-0" />
          <span className="truncate flex-1">{x.visible_name || x.name}</span>
          <button type="button" data-tap aria-label={t("publicForm.removeFile")}
                  onClick={() => onChange(files.filter((_, j) => j !== i))}
                  className="shrink-0 p-1 rounded-lg text-fg-faint hover:text-fg">
            <X size={14} />
          </button>
        </div>
      ))}
      {files.length < maxFiles && (
        <label className={"inline-flex items-center gap-1.5 text-xs rounded-xl border border-line px-3 py-2 " +
                          (busy || !onUpload ? "text-fg-faint" : "text-fg-2 hover:text-fg cursor-pointer")}>
          <Paperclip size={14} />
          {busy ? t("publicForm.uploading") : t("publicForm.addFile")}
          <input type="file" className="hidden" disabled={busy || !onUpload}
                 onChange={e => { pick(e.target.files); e.target.value = ''; }} />
        </label>
      )}
      {err && <div className="text-xs text-danger whitespace-pre-line">{err}</div>}
    </div>
  );
}

function FieldInput({ f, value, onChange, error, onUpload }) {
  const { t } = useTranslation("common");
  const common = { className: inputCls, value: value ?? "" };
  let control = null;
  if (f.type === "long_text") {
    control = <textarea rows={4} {...common} onChange={e => onChange(e.target.value)} />;
  } else if (f.type === "boolean") {
    control = (
      <label className="inline-flex items-center gap-2 text-sm text-fg cursor-pointer">
        <input type="checkbox" checked={!!value} onChange={e => onChange(e.target.checked)}
               className="w-4 h-4 accent-accent" />
        <span>{value ? t("publicForm.yes") : t("publicForm.no")}</span>
      </label>
    );
  } else if (f.type === "single_select") {
    control = (
      <select {...common} onChange={e => onChange(e.target.value)}>
        <option value="">—</option>
        {(f.options || []).map(o => <option key={o.id} value={o.value}>{o.value}</option>)}
      </select>
    );
  } else if (f.type === "multiple_select") {
    const set = new Set(value || []);
    control = (
      <div className="flex flex-wrap gap-x-4 gap-y-1.5 py-1">
        {(f.options || []).map(o => (
          <label key={o.id} className="inline-flex items-center gap-1.5 text-sm text-fg cursor-pointer">
            <input type="checkbox" checked={set.has(o.value)}
                   className="w-4 h-4 accent-accent"
                   onChange={e => {
                     const next = new Set(set);
                     if (e.target.checked) next.add(o.value); else next.delete(o.value);
                     onChange([...next]);
                   }} />
            <span>{o.value}</span>
          </label>
        ))}
      </div>
    );
  } else if (f.type === "file") {
    control = <FileInput f={f} value={value} onChange={onChange} onUpload={onUpload} />;
  } else if (f.type === "date") {
    // T2266: the field's "Date allowance" rule -- native min/max grey the picker, a
    // typed out-of-range day is dropped; the value the form opened with always stays.
    const _r = dateRange(f.dateAllowance, null);
    control = <input type={f.includeTime ? "datetime-local" : "date"} {...common}
                     min={_r.min ? (f.includeTime ? _r.min + "T00:00" : _r.min) : undefined}
                     max={_r.max ? (f.includeTime ? _r.max + "T23:59" : _r.max) : undefined}
                     onChange={e => { const nv = e.target.value; if (nv && !canCommitDate(nv, _r, f.value)) return; onChange(nv); }} />;
  } else if (f.type === "number") {
    control = <input type="number" step="any" {...common} onChange={e => onChange(e.target.value)} />;
  } else if (f.type === "rating") {
    control = <input type="number" min={0} max={f.maxValue || 5} step={1} {...common}
                     onChange={e => onChange(e.target.value)} />;
  } else {
    const t = f.type === "url" ? "url" : f.type === "email" ? "email"
            : f.type === "phone_number" ? "tel" : "text";
    control = <input type={t} {...common} onChange={e => onChange(e.target.value)}
                     placeholder={f.type === "duration" ? "h:mm" : undefined} />;
  }
  return (
    <div>
      <div className="text-xs font-medium text-fg-2 mb-1">{f.name}</div>
      {control}
      {error && <div className="text-xs text-red-500 mt-1">{error}</div>}
    </div>
  );
}

// T1533 slice 2: which fields a rule currently hides.
//
// The bridge matters more than the loop. A rule leaf references `field_XXXX`
// (D3 keying) while everything on this surface is keyed by field NAME, so the
// server ships `fieldIds` and `schemaMap` for the fields it offers and the
// evaluator can resolve one to the other. Measured before this was written: with
// no schemaMap every condition resolves against nothing and reads as FALSE, i.e.
// conditional fields vanish always.
//
// A controller the form does NOT offer is pruned by `leafOverride` returning
// null, which DROPS the leaf rather than falsifying it -- "I cannot tell" must
// not become "no". Without that, `equal` hid the dependent field while
// `not_equal` and `empty` showed it, so the outcome depended on which operator
// the form's author picked for what is, to them, the same question. The server
// prunes the same leaves (public_form_visibility.prune_to_offered); the two
// halves have to agree, and agreeing by the same MECHANISM is more durable than
// two that happen to give the same answer.
// Mirror of public_form_visibility.prune_to_offered: drop every leaf whose
// controller this surface does not offer, and drop a group left empty by that.
// Returns null when nothing evaluable survives, which the caller reads as "no
// opinion" -- the field stays visible. Written here rather than as a new
// parameter on the shared evaluator: formVisibility.js is the panel's too, and
// its Python twin must stay in behavioural lockstep, so the narrower change is
// the one that does not touch either.
function pruneToOffered(node, offered) {
  if (!node || !Array.isArray(node.conditions)) return null;
  const kept = [];
  for (const c of node.conditions) {
    if (!c) continue;
    if (c.type === 'group') {
      const g = pruneToOffered(c, offered);
      if (g) kept.push({ ...c, ...g });
      continue;
    }
    const fid = c.field != null ? c.field : c.fieldId;
    if (offered.has(fid)) kept.push(c);
  }
  if (!kept.length) return null;
  return { logicalOperator: node.logicalOperator || 'and', conditions: kept };
}

function hiddenNames(form, vals) {
  const rules = form?.visibleWhen || null;
  if (!rules || !Object.keys(rules).length) return new Set();
  const ids = form.fieldIds || {};
  const schema = form.schemaMap || {};
  const offered = new Set(Object.values(ids));
  const nameOf = Object.fromEntries(Object.entries(ids).map(([n, f]) => [f, n]));
  const hidden = new Set();
  for (let i = 0; i < 10; i++) {
    let changed = false;
    for (const [name, rule] of Object.entries(rules)) {
      const pruned = pruneToOffered(rule, offered);
      const vis = pruned === null ? true : evalVisibleWhen(pruned, vals, schema, (fid) => {
        const nm = nameOf[fid];
        return !!(nm && hidden.has(nm));
      });
      if (!vis && !hidden.has(name)) { hidden.add(name); changed = true; }
      else if (vis && hidden.has(name)) { hidden.delete(name); changed = true; }
    }
    if (!changed) break;
  }
  return hidden;
}

export default function PublicFormBody({ form, onSubmit, onSubmitted, onFatal = null, onUpload = null }) {
  // T1596: chrome is translated, CONTENT is not -- form.label, form.submitLabel,
  // field names and option values are what the tenant typed and stay verbatim,
  // in whatever language they typed them.
  const { t } = useTranslation("common");
  const [vals, setVals]   = useState(() => initialVals(form));
  const [errs, setErrs]   = useState({});
  const [error, setError] = useState("");
  const [busy, setBusy]   = useState(false);
  const info = useRef(null);   // T2638: the trap, see below

  // T1533 slice 2: recomputed on every keystroke, because a rule's controller is
  // usually the field the visitor is typing in.
  const hidden = useMemo(() => hiddenNames(form, vals), [form, vals]);

  // T1533 slice 3: one step per form SECTION, the shape the maintainer's decision points
  // at ("steps = form sections as in Wizard, T1306"). Fewer than two steps means
  // the form is one page and no step bar is drawn -- every field-list link, which
  // has no designed form at all, lands there.
  const steps = Array.isArray(form.steps) ? form.steps : [];
  const stepped = steps.length > 1;
  const [step, setStep] = useState(0);
  const atLast = !stepped || step >= steps.length - 1;

  // Fields of the CURRENT step, in the order the form gives them. Hidden ones are
  // dropped here exactly as they are in the one-page case.
  const shown = useMemo(() => {
    const all = form.fields.filter(f => !hidden.has(f.name));
    if (!stepped) return all;
    const names = new Set(steps[Math.min(step, steps.length - 1)]?.fields || []);
    return all.filter(f => names.has(f.name));
  }, [form, hidden, stepped, steps, step]);

  // T152, mirrored from RecordFormModal.requiredMissing: a field hidden by a
  // rule NEVER blocks progress. That precedent carries a ticket number and a
  // reason, and slice 2 already applies it on submit, so "Next" follows it too.
  const missingHere = () => shown.filter(f => f.required && (() => {
    const v = vals[f.name];
    return v == null || v === '' || (Array.isArray(v) && !v.length);
  })()).map(f => f.name);

  const clearForm = () => { setVals(initialVals(form)); setErrs({}); setError(""); setStep(0); };

  const submit = async (e) => {
    e.preventDefault();
    setError(""); setErrs({});
    const out = {};
    // A hidden field's value is not sent. The server strips it too and does not
    // trust this -- but sending it and having it stripped would mean the visitor
    // sees a value they filled in silently discarded, so the two halves agree
    // here rather than one cleaning up after the other.
    for (const f of form.fields) {
      if (hidden.has(f.name)) continue;
      out[f.name] = outValue(f, vals[f.name]);
    }
    setBusy(true);
    try {
      const res = await onSubmit(out, info.current?.value || "");
      onSubmitted?.(res);
    } catch (err) {
      const fe = err?.fieldErrors;
      if (fe && typeof fe === "object" && Object.keys(fe).length) {
        // the authed client folds single non-field 422s into _general (T941
        // preview channel); the anonymous channel never produces that key
        if (fe._general && Object.keys(fe).length === 1) setError(String(fe._general));
        else setErrs(fe);
      }
      else if (onFatal && (err?.loginRequired || err?.status === 401 || err?.status === 404)) onFatal(err);
      else setError(err?.message || t("publicForm.saveFailed"));
    } finally {
      setBusy(false);
    }
  };

  // T903: label per FORM. No form behind the link -> the panel default for
  // create, "Save" for update, because an update link patches a record that
  // already exists.
  // The EN value of publicForm.submitCreate is FormActionBar's
  // DEFAULT_SUBMIT_LABEL, and test_lang_detect.cjs fails if the two ever
  // drift -- the import is gone (a literal cannot be translated), the invariant
  // it protected is not.
  const submitText = form.submitLabel
    || t(form.mode === "update" ? "publicForm.submitUpdate" : "publicForm.submitCreate");

  return (
    <form onSubmit={submit} className="space-y-4">
      {/* T2638: a box only a script fills in. Outside the picture (not display:none, which
          scripts look for), out of the Tab order, silent for a screen reader, and closed
          to autofill and to password managers, so a person never fills it by accident. */}
      <div aria-hidden="true" className="fixed -left-[9999px] top-0 w-px h-px overflow-hidden">
        <input ref={info} type="text" name="info" tabIndex={-1} autoComplete="off"
               data-1p-ignore="" data-lpignore="true" data-bwignore="" />
      </div>
      {form.label ? <div className="text-base font-semibold text-fg text-center mb-1">{form.label}</div> : null}
      {(form.context || []).length > 0 && (
        <div className="rounded-xl bg-canvas border border-line px-4 py-3 space-y-1.5">
          {form.context.map(c => String(c.display || "").length > 60 ? (
            // T2638: a sentence (a note for the visitor in a locked text field), not a value
            <div key={c.name} className="text-sm">
              <div className="font-medium text-fg mb-0.5">{c.name}</div>
              <div className="text-fg-2 whitespace-pre-line break-words">{form.mode === "create" ? withLinks(c.display) : c.display}</div>
            </div>
          ) : (
            <div key={c.name} className="flex justify-between gap-3 text-sm">
              <span className="text-fg-faint shrink-0">{c.name}</span>
              <span className="text-fg text-right break-words">{c.display || "—"}</span>
            </div>
          ))}
        </div>
      )}
      {shown.map(f => (
        <FieldInput key={f.name} f={f} value={vals[f.name]}
                    onChange={v => setVals(s => ({ ...s, [f.name]: v }))}
                    error={fieldErrorText(errs[f.name], t)} onUpload={onUpload} />
      ))}
      {error && <div className="text-sm text-red-500">{error}</div>}
      {/* T903: the panel footer's two actions (FormActionBar), in the public
          shell's own chrome -- full-width brand submit inside a real <form>.
          The LABEL is shared, the component is not. */}
      {stepped && (
        // ⚠ A step whose fields are ALL hidden still appears here, empty, and
        // keeps its number -- because that is what Wizard does and the decision
        // says "as in Wizard". It is NOT a considered choice: RecordFormModal
        // filters hidden FIELDS out of a section but never drops the section, and
        // carries no comment about it, unlike the required rule beside it which
        // cites T152. Recorded on T1533 as an open product question, because the
        // audiences differ -- in the panel an empty step is seen by the DESIGNER
        // who configured it, here by a stranger for whom it is a broken screen.
        // Do not read this as convention; changing it later is a small change
        // only while this note exists.
        <div data-toolbar className="pb-1">
          <StepBar index={step}
                   steps={steps.map((st, i) => st.title || `${t("publicForm.step")} ${i + 1}`)} />
        </div>
      )}
      {stepped && !atLast && (
        <div className="flex items-center gap-2">
          {step > 0 && (
            <button type="button" data-tap onClick={() => { setErrs({}); setError(""); setStep(s => s - 1); }}
                    className="rounded-xl border border-line text-fg-2 hover:text-fg text-sm font-medium px-4 py-2.5">
              {t("publicForm.back")}
            </button>
          )}
          <button type="button" data-tap
                  onClick={() => {
                    const miss = missingHere();
                    if (miss.length) {
                      setErrs(Object.fromEntries(miss.map(n => [n, { code: "required", params: {} }])));
                      setError(t("publicForm.fillRequired"));
                      return;
                    }
                    setErrs({}); setError(""); setStep(s => s + 1);
                  }}
                  className="flex-1 inline-flex items-center justify-center gap-2 rounded-xl bg-accent text-accent-fg text-sm font-semibold px-4 py-3">
            {t("publicForm.next")}
          </button>
        </div>
      )}
      {stepped && atLast && step > 0 && (
        <button type="button" data-tap onClick={() => { setErrs({}); setError(""); setStep(s => s - 1); }}
                className="w-full rounded-xl border border-line text-fg-2 hover:text-fg text-sm font-medium px-4 py-2.5">
          {t("publicForm.back")}
        </button>
      )}
      {atLast && <button type="submit" disabled={busy}
              className="w-full inline-flex items-center justify-center gap-2 rounded-xl bg-accent text-accent-fg text-sm font-semibold px-4 py-3 disabled:opacity-60">
        <Send size={14} /> {busy ? t("publicForm.saving") : submitText}
      </button>}
      <button type="button" onClick={clearForm} disabled={busy}
              title={t("publicForm.clearTitle")}
              className="w-full inline-flex items-center justify-center gap-1.5 rounded-xl text-fg-2 hover:text-fg text-xs font-medium px-4 py-2 disabled:opacity-50">
        <RotateCcw size={14} /> {t("publicForm.clear")}
      </button>
      {form.singleUse && (
        <div className="text-2xs text-fg-faint text-center">{t("publicForm.singleUse")}</div>
      )}
    </form>
  );
}
