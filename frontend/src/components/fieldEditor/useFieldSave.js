// SPDX-License-Identifier: AGPL-3.0-or-later
// components/fieldEditor/useFieldSave.js — T215 (split stage 2): the field
// editor's save pipeline, extracted verbatim from FieldEditorModal.jsx:
// buildPayload (REST payload from panel state), handleLinkDefaultSave,
// saveConditionalRollup (T9 sidecar path) and save() (validation, narrowing
// detection, undo registration, field_meta build/PUT, conversion routing).
// The orchestrator keeps every piece of state; values, setters, derived
// flags and props arrive via the shared ctx bag — bodies are byte-for-byte
// from the monolith, zero behavior change.
import { fileSizeSettingError } from '../../utils/fileSizeLimits.js';   // T2705
import { getFieldMeta, putFieldMeta, getConditionalRollups, putConditionalRollups } from '../../api/builder';
import { apiPost, apiPatch, schemaMutationHeaders } from '../../api/client';
import { beginSchemaSave, endSchemaSave, enqueueSchemaSave } from '../../state/schemaSaveStatus';
import { registerSchemaUndo } from '../../state/schemaUndo';
import { PROGRESS_DEFAULT } from '../../utils/progressColor';
import { COMPUTED_TYPES, DATE_TYPES, _filterHasConditions } from './catalog';
import { joinForEntry } from './rollupJoin';   // T709
import { checkSaveImpact } from './saveImpact';   // T68 S6, T2475
import { buildDefaultValueObj, buildAiFillObj, buildSelectStyleObj, applyFieldMetaEntry, applyProgressMeta } from './fieldMetaBuild';

export default function useFieldSave(ctx) {
  const {
    _isRelationalSelectConv, _isSelectToLinkConv, addNewFormId, addRoles, aggFormula, aiEnabled,
    aiModel, aiPrompt, aiRecompute, aiSourceFieldId, aiSourceKind, allowAddNew, allowAddOpts,
    boolDefault, cbStyle, crFilter, crRollupId, dateDefaultMode, dateForceTimezone, dateFormat,
    dateIncludeTime, dateShowTzinfo, dateTimeFormat, description, displayAsUrl, displayFieldId,
    displayLabel, durationFormat, dvDate, dvDuration, dvLink, dvLongText, dvRating, editRoles,
    field, fieldId, formula, formulaDate, formulaNumeric, isCondRollup, isEdit, linkFilter,
    linkMulti, linkTableId, linkText, linkViewId, maxFilesCfg, maxFileMbCfg, maxTotalMbCfg, maxUploadMb, msDefault, name, notifyOnAdd,
    numDecimals, numDefault, numNegative, numPrefix, numSeparator, numSuffix, onClose, onSaved,
    options, orig, progressEnd, progressMax,
    progressStart, rangeMax, rangeMin, ratStyle, ratingMax, recomputeTouched, relConv, renderMode,
    requiredCstr, richText, roleAccess, rollupFn, savedRef, selLinkPrev, setCrBroken, setDvLink,
    setError, setImpactWarn, setSaving, showNumberFormat, locFlag, checklistFlag, sortAlpha, ssDefault, tableId,
    targetFieldId, textDefault, throughFieldId, type, typeLocked, uniqueCstr, webhookSilent,
    formulaText, selOptions, selFallback, dateAllowance, impactWarn, joinCfg, transitionsRef,   // T981, T2266, T2475, T709
  } = ctx;

  const buildPayload = () => {
    const p = { name: name.trim() };
    if (isEdit || description.trim()) p.description = description.trim();
    // T7-S1: a locked recompute field (count/rollup/lookup in edit) keeps a
    // FIXED type, but its SOURCE parameters are editable -- send them, never
    // p.type (changing the type of a computed field is out of scope).
    // Number formatting for a numeric-result formula-engine field (decimals /
    // separator enum / prefix / suffix). Sent only when the SOURCE is unchanged in
    // this save -- editing the formula/source recomputes the result type, and
    // number_* keys against a flipped (non-numeric) type would be rejected; re-open
    // to format once the new type has settled.
    const _applyNumberFormat = (target) => {
      target.number_decimal_places = numDecimals;
      target.number_separator = numSeparator;
      target.number_prefix = numPrefix;
      target.number_suffix = numSuffix;
    };
    // T147: date-result mirror of _applyNumberFormat above -- same keys DATE_TYPES
    // sends, applied to a formula/lookup/rollup field whose computed result is `date`.
    const _applyDateFormat = (target) => {
      target.date_format = dateFormat;
      target.date_include_time = dateIncludeTime;
      if (dateIncludeTime) target.date_time_format = dateTimeFormat;
      target.date_force_timezone = dateForceTimezone.trim() || null;
      target.date_show_tzinfo = dateShowTzinfo;
    };
    if (typeLocked) {
      if (orig.type === 'count')  p.through_field_id = throughFieldId;
      if (orig.type === 'lookup') { p.through_field_id = throughFieldId; p.target_field_id = targetFieldId; }
      if (orig.type === 'rollup') { p.through_field_id = throughFieldId; p.target_field_id = targetFieldId; p.rollup_function = rollupFn; }
      if (formulaNumeric && !recomputeTouched) _applyNumberFormat(p);
      if (formulaDate && !recomputeTouched) _applyDateFormat(p);
      return p;
    }
    p.type = type;
    if (type === 'number')    { p.number_decimal_places = numDecimals; p.number_negative = numNegative; p.number_separator = numSeparator; p.number_prefix = numPrefix; p.number_suffix = numSuffix; }
    if (type === 'rating')    { p.max_value = ratingMax; }   // E18-S9: icon+color -> field_meta, not native style/color
    if (type === 'long_text') { p.long_text_enable_rich_text = richText; }
    if (type === 'duration')  { p.duration_format = durationFormat; }
    if (DATE_TYPES.has(type)) {
      p.date_format = dateFormat;
      p.date_include_time = dateIncludeTime;
      if (dateIncludeTime) p.date_time_format = dateTimeFormat;
      p.date_force_timezone = dateForceTimezone.trim() || null;
      p.date_show_tzinfo = dateShowTzinfo;
    }
    if (type === 'single_select' || type === 'multiple_select') {
      p.select_options = options
        .filter(o => String(o.value ?? '').trim() !== '')
        .map(o => ({ ...(o.id != null ? { id: o.id } : {}), value: String(o.value).trim(), color: o.color || 'blue' }));
    }
    if (type === 'link_row') { p.link_row_table_id = linkTableId; p.link_row_limit_selection_view_id = linkViewId || null; p.link_row_multiple_relationships = linkMulti; }
    if (type === 'formula') {
      // Omit an UNCHANGED formula on edit: the server (update_raw_field)
      // injects the current formula from its before-snapshot, because
      // Baserow's formula serializer is not partial and demands `formula`
      // on EVERY patch of a formula field (even a rename). `type` is also
      // dropped on this path (same-type edit) to keep the payload minimal.
      const trimmedFormula = formula.trim();
      const formulaUnchanged = isEdit && (field?.formula || '').trim() === trimmedFormula;
      if (!formulaUnchanged) p.formula = trimmedFormula;
      else delete p.type;
      // Persist number formatting only when the result is numeric AND the formula
      // text is unchanged (an edited formula recomputes the result type server-side).
      if (formulaNumeric && formulaUnchanged) _applyNumberFormat(p);
      // T147: same rule for a date-result formula.
      if (formulaDate && formulaUnchanged) _applyDateFormat(p);
    }
    if (type === 'count')    p.through_field_id = throughFieldId;
    if (type === 'lookup')   { p.through_field_id = throughFieldId; p.target_field_id = targetFieldId; }
    if (type === 'rollup')   { p.through_field_id = throughFieldId; p.target_field_id = targetFieldId; p.rollup_function = rollupFn; }
    if (type === 'multiple_collaborators') p.notify_user_when_added = notifyOnAdd;
    // T11/T722: native defaults — ONLY the keys Baserow lists in the field
    // type's allowed_fields. `text_default` belongs to TextFieldType alone;
    // sending it for email/url/phone_number is accepted with a 200 and then
    // dropped, so those three go panel-side (see buildDefaultValueObj).
    if (type === 'text')             p.text_default = textDefault;
    if (type === 'number')           p.number_default = numDefault !== '' ? Number(numDefault) : null;
    if (type === 'boolean')          p.boolean_default = boolDefault;
    // T52: the date default (including the dynamic "today") lives panel-side in
    // field_meta; Baserow 2.2.2 REST has no working date_default_now to set here.
    if (type === 'single_select')    p.single_select_default = ssDefault;   // null = clear
    if (type === 'multiple_select')  p.multiple_select_default = msDefault; // [] = clear
    return p;
  };

  const handleLinkDefaultSave = (act) => {
    if (!act) return;
    setDvLink(prev => {
      if (act.action === 'replace') return act.new != null ? [{ id: act.new, label: act.label || ('#' + act.new) }] : [];
      if (act.action === 'add')     return [...prev.filter(l => l.id !== act.id), { id: act.id, label: act.label || ('#' + act.id) }];
      if (act.action === 'remove')  return prev.filter(l => l.id !== act.id);
      if (act.action === 'clearAll') return [];
      return prev;
    });
  };

  // T9: conditional path — a rollup/count WITH a filter is saved as a generated
  // Baserow Formula field via the sidecar (merged so sibling rollups are kept).
  // A broken / unsupported result is surfaced inline; only a clean save closes.
  // T192: EDIT saves run DETACHED — the modal closes immediately and the
  // serialized GET+PUT reports to the bottom-right SchemaSaveIndicator, so the
  // user keeps working (incl. editing other fields). The per-table queue is
  // essential: the sidecar save is a read-modify-write of the WHOLE per-table
  // config, so two concurrent saves would race last-writer-wins and silently
  // drop the first edit. CREATE stays foreground: the caller needs the new
  // field id (D4 Insert Left/Right) and a broken/unsupported verdict is best
  // shown inline before the field exists.
  const saveConditionalRollup = async () => {
    const entry = {
      rollupId: crRollupId || undefined,
      fieldId: isEdit ? `field_${fieldId}` : null,
      name: name.trim(),
      kind: type === 'count' ? 'count' : (type === 'lookup' ? 'lookup' : 'rollup'),
      linkFieldId: `field_${throughFieldId}`,
      targetFieldId: (type === 'rollup' || type === 'lookup') && targetFieldId != null ? `field_${targetFieldId}` : null,
      agg: rollupFn, ...joinForEntry(type, rollupFn, joinCfg),
      filter: crFilter,
    };
    // T172: numeric display format for a number-result conditional rollup/count.
    // Native rollup carries these via _applyNumberFormat; the generated Formula
    // field would otherwise recreate at Baserow default full precision. Gated on
    // formulaNumeric (the saved result type) so a lookup/date result sends none.
    // A brand-new numeric conditional rollup settles its type on the first save,
    // then persists the format on the next (re)save.
    if (showNumberFormat) {
      entry.format = { decimals: numDecimals, separator: numSeparator, prefix: numPrefix, suffix: numSuffix };
    }
    // Free-form aggregation formula (rollup only) — `values` = the filtered array.
    if (type === 'rollup' && aggFormula.trim()) entry.aggFormula = aggFormula.trim();
    // Captured at click-time so the detached job never reads modal state after
    // the component unmounts.
    const _dl = displayLabel.trim(), _odl = orig.displayLabel.trim();
    const _raNow = roleAccess, _raOrig = orig.roleAccess;
    const _rid = crRollupId;
    // T2215: the Progress bar section (Max + colours) is shown for a numeric-result
    // conditional rollup, so it must persist here too -- this path used to write
    // only the label + role access and silently dropped it. Captured at click-time
    // like the rest; the colours follow the regular path's "only when custom" rule.
    const _progChanged = progressMax !== orig.progressMax
      || progressStart !== orig.progressStart || progressEnd !== orig.progressEnd;
    const _progCustom = (Number(progressMax) > 0)
      || progressStart !== PROGRESS_DEFAULT.start || progressEnd !== PROGRESS_DEFAULT.end;
    const _progNow = {
      progressStart: _progCustom ? progressStart : null,
      progressEnd:   _progCustom ? progressEnd   : null,
      progressMax:   progressMax.trim() === '' ? null : Number(progressMax),
    };

    // The shared job: merge-save the sidecar, surface the per-entry verdict,
    // then persist the panel-display props (display label + role access) to
    // field_meta exactly like the old inline flow did.
    const _job = async () => {
      const cur = await getConditionalRollups(tableId).catch(() => ({ rollups: [] }));
      const others = (cur?.rollups || []).filter(r => r.fieldId !== entry.fieldId && !(_rid && r.rollupId === _rid));
      const res = await putConditionalRollups(tableId, { rollups: [...others, entry] });
      const list = res?.status || [];
      // Entries keep input order server-side: match my verdict by rollupId (edit
      // existing), by fieldId (native field just converted), else it is the last.
      const mine = _rid ? list.find(s => s.rollupId === _rid)
                 : (entry.fieldId ? list.find(s => s.fieldId === entry.fieldId) : list[list.length - 1]);
      if (mine && (mine.broken || mine.error || (mine.unsupportedOps || []).length)) {
        return { bad: mine };
      }
      const _metaFid = isEdit ? fieldId : (mine?.fieldId ? Number(String(mine.fieldId).split('_')[1]) : null);
      if (_metaFid != null) {
        const _dlChanged = _dl !== _odl;
        const _raChanged = JSON.stringify(_raNow ?? null) !== JSON.stringify(_raOrig ?? null);
        if (_dlChanged || _raChanged || _progChanged) {
          try {
            const fmNow = await getFieldMeta(tableId).catch(() => ({}));
            const _fKey = `field_${_metaFid}`;
            const existing = { ...(fmNow?.fields?.[_fKey] ?? {}) };
            if (_dl) existing.displayLabel = _dl; else delete existing.displayLabel;
            if (_raNow && _raNow.length) existing.roleAccess = _raNow; else delete existing.roleAccess;
            applyProgressMeta(existing, _progNow);   // T2215
            const updatedFields = { ...(fmNow?.fields ?? {}), [_fKey]: existing };
            if (!Object.keys(existing).length) delete updatedFields[_fKey];
            await putFieldMeta(tableId, { fields: updatedFields });
          } catch (_fme) { /* fail-open — field_meta is non-critical */ }
        }
      }
      // T197: an EDIT refreshes in place (no remount, no blank flash); a CREATE
      // adds a column so it still needs the structural remount.
      window.dispatchEvent(new CustomEvent('edablo:schema-changed', { detail: { tableId, structural: !isEdit } }));
      return { mine, metaFid: _metaFid };
    };

    const _verdictMsg = (m) => m.error
      || ((m.unsupportedOps || []).length ? ('Unsupported filter operator(s): ' + m.unsupportedOps.join(', ') + '. Use a simpler condition.') : null)
      || ('This rollup references a deleted field: ' + (m.missingFields || []).join(', '));

    if (isEdit) {
      // Detached: close now, report to the indicator when the queue reaches us.
      // On failure the grid re-syncs to server truth (the optimistic preview the
      // modal left behind would otherwise linger) and the pill stays until
      // dismissed, pointing the user back into the field editor.
      savedRef.current = true;
      const _jobId = beginSchemaSave(entry.name || 'field');
      enqueueSchemaSave(`schema:${tableId}`, _job)
        .then(out => {
          if (out?.bad) {
            endSchemaSave(_jobId, false, _verdictMsg(out.bad));
            window.dispatchEvent(new CustomEvent('edablo:schema-changed', { detail: { tableId, structural: false } }));
          } else {
            endSchemaSave(_jobId, true);
          }
        })
        .catch(e => {
          endSchemaSave(_jobId, false, e?.message || 'Save failed');
          window.dispatchEvent(new CustomEvent('edablo:schema-changed', { detail: { tableId, structural: false } }));
        });
      if (onSaved) { try { onSaved({ id: fieldId }); } catch { /* refresh rides on edablo:schema-changed */ } }
      onClose();
      return;
    }

    // CREATE: foreground (unchanged UX) — but still through the per-table queue
    // so it cannot interleave with a detached edit of the same sidecar.
    setSaving(true);
    try {
      const out = await enqueueSchemaSave(`schema:${tableId}`, _job);
      if (out?.bad) {
        const m = out.bad;
        setCrBroken(m.broken ? { missingFields: m.missingFields || [] } : null);
        setError(_verdictMsg(m));
        setSaving(false);
        return;
      }
      setCrBroken(null);
      savedRef.current = true;
      // Pass a numeric `id` so the caller's post-save hook (TableGrid D4 Insert
      // Left/Right) can move the freshly-created formula field next to the anchor
      // — the cr status entry only carries `fieldId` ('field_123'), not `id`.
      if (onSaved) await onSaved(out?.mine ? { ...out.mine, id: out.metaFid } : (out?.metaFid != null ? { id: out.metaFid } : null));
      onClose();
    } catch (e) {
      setError(e?.message || 'Save failed');
      setSaving(false);
    }
  };

  const save = async (force) => {
    force = force === true;   // onClick={save} passes the click event -- only an explicit true forces
    setError(null); setImpactWarn(null);
    const p = buildPayload();    if (!p.name) { setError('Field name is required'); return; }
    if (!typeLocked && type === 'link_row' && !linkTableId) { setError('Pick a table to link to'); return; }
    if (!typeLocked && type === 'formula' && !formula.trim()) { setError('Enter a formula, or use AI assist'); return; }
    if (COMPUTED_TYPES.has(type) && !throughFieldId) { setError('Pick the link field to go through'); return; }
    if ((type === 'rollup' || type === 'lookup') && !targetFieldId) { setError('Pick the field to look up in the linked table'); return; }
    const _sizeErr = type === 'file' && fileSizeSettingError(maxFileMbCfg, maxTotalMbCfg, maxUploadMb); if (_sizeErr) { setError(_sizeErr); return; }   // T2705
    // E18-S4: a backwards range would 422 on the field_meta PUT (which fails open
    // and silently drops it) -- catch it here with a visible message instead.
    if (!typeLocked && type === 'number' && rangeMin.trim() !== '' && rangeMax.trim() !== ''
        && Number(rangeMin) > Number(rangeMax)) { setError('Range min cannot be greater than max'); return; }
    // T89 S3: client-side gates for the relational->select migration (the server
    // enforces all three again; these just fail fast with the same message the
    // notice shows). A still-loading/failed preview (relConv null) falls through
    // to the server, which is authoritative.
    if (_isRelationalSelectConv && relConv) {
      if (relConv.kind === null) { setError(relConv.reason || 'This field cannot be converted'); return; }
      if (relConv.truncated && (type === 'single_select' || type === 'multiple_select')) { setError(`This field has more than ${relConv.cap} distinct values — too many for a select field.`); return; }
      if (type === 'single_select' && relConv.multiCells > 0) { setError(`${relConv.multiCells} record(s) hold more than one value — convert to multiple select instead.`); return; }
      // T89 S5: cross-table dependants crash Baserow's rebuild — same gate the
      // server enforces (dependant_fields); the notice panel names the fields.
      if ((relConv.blockers || []).length > 0) { setError(`${relConv.blockers.length} field(s) in other tables read this relation — delete or repoint them first (see the warning above).`); return; }
    }
    // T89 S6: select -> link_row by-name gates (the server re-enforces both).
    if (_isSelectToLinkConv && selLinkPrev) {
      if ((selLinkPrev.blockers || []).length > 0) { setError(`${selLinkPrev.blockers.length} field(s) in other tables read this field — delete or repoint them first (see the warning above).`); return; }
      if (linkMulti === false && selLinkPrev.multiCells > 0) { setError(`${selLinkPrev.multiCells} record(s) hold more than one value — allow multiple relationships instead.`); return; }
    }
    // T9: a rollup/count/lookup WITH a filter -> generated formula field; a rollup
    // with a custom aggregation formula likewise can't be a native field.
    const _hasFilter = _filterHasConditions(crFilter);
    const _hasCustomAgg = type === 'rollup' && (aggFormula.trim() !== '' || rollupFn === 'join');
    if ((type === 'rollup' || type === 'count' || type === 'lookup') && (_hasFilter || _hasCustomAgg)) {
      await saveConditionalRollup();
      return;
    }
    // T68 S6 / T2475: warn before a save that breaks saved filters or empties
    // cells; "Change anyway" comes back as force=true (rules in saveImpact.js).
    if (isEdit) {
      setSaving(true);
      let warn;
      try { warn = await checkSaveImpact({ field, p, tableId, fieldId, confirmed: force ? impactWarn : null }); }
      catch (e) { setSaving(false); setError(e?.message || 'Save failed'); return; }
      setSaving(false);
      if (warn) { setImpactWarn(warn); return; }
    }
    // T193: EDIT of an existing field persists in the BACKGROUND — the modal
    // closes immediately and a bottom-right pill spins until the whole write
    // (Baserow field + undo registration + field_meta) completes, so clicking
    // away no longer hides the progress. CREATE and type-conversions stay
    // FOREGROUND: create needs the new field id (D4 Insert) and a conversion
    // surfaces its own 422 best inline. All schema writes for one table share
    // the `schema:<tid>` queue so concurrent saves never race field_meta.
    const _detached = isEdit && !_isRelationalSelectConv && !_isSelectToLinkConv;
    const _persist = async () => {
      // A field TYPE change on a large table (esp. link multi->single, which
      // unlinks every excess record, then re-trims links row-by-row) can keep the
      // backend busy well past the default 15s fetch timeout -- the write DID
      // complete server-side, but the client aborted and showed a false
      // "Request timed out" while Baserow finished unseen. Give schema writes a
      // long ceiling and keep the offline overlay out of it (the /health poll
      // owns real outages); the Save button holds its spinner until the real
      // response (or a real Baserow error) lands. Backend mirrors this ceiling
      // (_br_j timeout=120 on the conversion PATCH), so 150s leaves headroom for
      // a real error to surface instead of a bare client abort.
      const _schemaSaveOpts = { timeoutMs: 150_000, noOfflineReport: true,
        // T136 S5: tag the mutation with the per-tab schema-undo session; the
        // backend forwards it to Baserow (ClientSessionId + one group/request).
        headers: schemaMutationHeaders() };
      // T89 S3: a relational (link_row / lookup) -> select conversion goes to the
      // dedicated migration endpoint -- Baserow's own converter would wipe the
      // field, this one auto-snapshots, converts and repopulates the displayed
      // names server-side (one request == one native undo step). Edited preview
      // options ride along; an emptied editor falls back to the full derived set
      // (= preserve everything) rather than wiping.
      const _res = _isRelationalSelectConv
        ? (await apiPost(`/api/raw/tables/${tableId}/fields/${fieldId}/convert-relational-to-select`, {
            target_type: type,
            ...(Array.isArray(p.select_options) && p.select_options.length ? { select_options: p.select_options } : {}),
            name: p.name,
            ...(p.description != null ? { description: p.description } : {}),
          }, _schemaSaveOpts)).field
        : _isSelectToLinkConv
          // T89 S6: select -> link_row rides the by-name re-link endpoint (the
          // passthrough PATCH would let Baserow wipe every cell). The link
          // panel's table/multi/limit-view choices travel in the same request.
          ? (await apiPost(`/api/raw/tables/${tableId}/fields/${fieldId}/convert-select-to-link`, {
              link_row_table_id: p.link_row_table_id,
              ...(p.link_row_multiple_relationships !== undefined ? { link_row_multiple_relationships: p.link_row_multiple_relationships } : {}),
              ...(p.link_row_limit_selection_view_id ? { link_row_limit_selection_view_id: p.link_row_limit_selection_view_id } : {}),
              name: p.name,
              ...(p.description != null ? { description: p.description } : {}),
            }, _schemaSaveOpts)).field
          : isEdit
            ? await apiPatch(`/api/raw/tables/${tableId}/fields/${fieldId}`, p, _schemaSaveOpts)
            : await apiPost(`/api/raw/tables/${tableId}/fields`, p, _schemaSaveOpts);
      // T136 S5: the write above landed in Baserow's action log (session+group
      // scoped) -> register a native undo/redo step on the global stack. The
      // proxy undoes the latest schema action of THIS tab on THIS table; type
      // conversions come back with their pre-conversion data (S0 empirics).
      // Grid refresh rides the SSE field_* forwarding.
      {
        const _fname = p.name || field?.name || 'field';
        const _typeChanged = isEdit && field?.type && type && type !== field.type;
        const _label = !isEdit ? `Create field "${_fname}"`
          : _typeChanged ? `Convert "${_fname}" to ${type}`
          : `Edit field "${_fname}"`;
        // T136 S5 tail: registration extracted to state/schemaUndo (shared with
        // duplicate / select-option add-manage / import options); the helper owns
        // the edablo:schema-changed refresh the undone schema needs.
        registerSchemaUndo(tableId, _label);
      }
      // E18-S2/S3 + T7-S3: persist panel-side field props (display label, link text, role
      // access, constraints, glyph styles) to field_meta when the user set them -- on
      // CREATE too, keyed by the new field's id from the create response.
      const _metaFid = isEdit ? fieldId : (_res && _res.id);
      if (_metaFid != null) {
        const _dlChanged  = displayLabel.trim()  !== orig.displayLabel.trim();
        const _ltChanged  = linkText.trim()       !== orig.linkText.trim();
        const _dauChanged = displayAsUrl !== orig.displayAsUrl;   // T175
        const _curDf      = type === 'link_row' ? displayFieldId : '';   // T22
        const _dfChanged  = _curDf !== (orig.displayFieldId || '');
        const _raChanged  = JSON.stringify(roleAccess ?? null) !== JSON.stringify(orig.roleAccess ?? null);
        const _erChanged  = JSON.stringify(editRoles ?? null) !== JSON.stringify(orig.editRoles ?? null);   // T112
        // Silent formula-button: only meaningful for a button-result formula field
        const _isBtnFormula = type === 'formula'
          && (field?.formula_type === 'button' || field?.array_formula_type === 'button');
        const _wsVal      = (_isBtnFormula && webhookSilent) === true;
        const _wsChanged  = _wsVal !== (orig.webhookSilent === true);
        // E18-S4: build the numeric range object (number fields only; other
        // types never carry a range even if stale values linger in state)
        const _mn = rangeMin.trim() === '' ? null : Number(rangeMin);
        const _mx = rangeMax.trim() === '' ? null : Number(rangeMax);
        let _rangeObj = null;
        if (type === 'number') {
          const o = {};
          if (_mn != null && Number.isFinite(_mn)) o.min = _mn;
          if (_mx != null && Number.isFinite(_mx)) o.max = _mx;
          _rangeObj = Object.keys(o).length ? o : null;
        }
        const _rngChanged = JSON.stringify(_rangeObj) !== JSON.stringify(orig.range ?? null);
        const _unChanged  = uniqueCstr   !== orig.unique;
        const _reqChanged = requiredCstr !== orig.required;
        // E18-S9: glyph style change detection (objects)
        const _cbChanged  = JSON.stringify(cbStyle ?? null)  !== JSON.stringify(orig.cbStyle ?? null);
        const _ratChanged = JSON.stringify(ratStyle ?? null) !== JSON.stringify(orig.ratStyle ?? null);
        const _saChanged  = sortAlpha !== orig.sortAlpha;   // E18-S10
        const _pdChanged = (type === 'date' ? (dateAllowance || '') : '') !== (orig.dateAllowance || '') || !!orig._legacyPastDates;   // T2266 (rule in fieldMetaBuild)
        // T829: Location flag — meaningful only on text/long_text; leaving the
        // family (type change) drops the key via the ladder's else-branch.
        const _locVal = (type === 'long_text' || type === 'text') && locFlag === true;
        const _locChanged = _locVal !== (orig.locFlag === true);
        const _clVal = type === 'long_text' && checklistFlag === true && !richText;   // T701
        const _clChanged = _clVal !== (orig.checklistFlag === true);
        const _rmChanged  = (type === 'long_text') && (renderMode !== orig.renderMode);   // T159
        const _mfChanged  = maxFilesCfg !== orig.maxFiles || maxFileMbCfg !== orig.maxFileMb || maxTotalMbCfg !== orig.maxTotalMb;  // T26, T2705
        const _progressChanged = progressMax !== orig.progressMax
          || progressStart !== orig.progressStart || progressEnd !== orig.progressEnd;
        // Only persist colours when the field carries a meaningful (non-default)
        // progress appearance — a plain numeric field is not polluted with the
        // default ramp on an unrelated save.
        const _pProgCustom = (Number(progressMax) > 0) || progressStart !== '#ef4444' || progressEnd !== '#22c55e';
        // T52: panel-side default value (field_meta.defaultValue {kind,value}) for
        // types Baserow has no native field default for. Built from the active
        // type's editor state; empty/zero == no default (key dropped server-side).
        // T81-S0: builder extracted to fieldEditor/fieldMetaBuild.js (pure, tested).
        const _dvObj = buildDefaultValueObj({ type, dvRating, dvDuration, dvLongText, dvLink, dateDefaultMode, dvDate, textDefault });
        const _dvChanged = JSON.stringify(_dvObj) !== JSON.stringify(orig.defaultValue ?? null);
        // T24: build the ai_fill overlay from the AI-fill section state. Kept
        // (non-null) whenever any meaningful part survives, so toggling the
        // feature off does not discard a configured prompt/source.
        // T81-S0: builder extracted to fieldEditor/fieldMetaBuild.js (pure, tested).
        const _aiFillObj = buildAiFillObj({ type, aiEnabled, aiSourceKind, aiSourceFieldId, aiPrompt, aiRecompute, aiModel });
        const _aiChanged = JSON.stringify(_aiFillObj) !== JSON.stringify(orig.aiFill ?? null);
        // T981: formula TEXT result displayed as a select chip. Built through the
        // same normalizer rules as the server so the round-trip is a no-op; a type
        // change away from formula drops the key via the ladder's else-branch.
        const _ssObj = buildSelectStyleObj({ formulaText, selOptions, selFallback });
        const _ssChanged = JSON.stringify(_ssObj) !== JSON.stringify(orig.selectStyle ?? null);
        // T101: GLOBAL picker filter (link_row only). Persisted only when it
        // carries real conditions; empty/half-built == no filter (key dropped).
        const _plfObj  = (type === 'link_row' && _filterHasConditions(linkFilter)) ? linkFilter : null;
        const _origPlf = _filterHasConditions(orig.linkFilter) ? orig.linkFilter : null;
        const _plfChanged = JSON.stringify(_plfObj) !== JSON.stringify(_origPlf);
        // T101: GLOBAL "+New from picker" + chosen form (link_row only).
        const _aanVal = (type === 'link_row' && allowAddNew) === true;
        const _aanChanged = _aanVal !== (orig.allowAddNew === true);
        const _anfVal = (_aanVal && addNewFormId) ? addNewFormId : '';
        const _anfChanged = _anfVal !== (orig.addNewFormId || '');
        // T101-S2: GLOBAL select "+New value" (single/multiple_select only) + the
        // +New role allowlist (select OR link_row; saved only while +New is on, so
        // the allowlist never lingers without an affordance to gate).
        const _isSelectFld = (type === 'single_select' || type === 'multiple_select');
        const _aaoVal = (_isSelectFld && allowAddOpts) === true;
        const _aaoChanged = _aaoVal !== (orig.allowAddOpts === true);
        const _addActive = (_isSelectFld && _aaoVal) || (type === 'link_row' && _aanVal);
        const _addRolesVal = (_addActive && Array.isArray(addRoles))
          ? addRoles.filter(r => typeof r === 'string') : [];
        const _addRolesChanged = JSON.stringify([..._addRolesVal].sort())
          !== JSON.stringify([...(orig.addRoles || [])].filter(r => typeof r === 'string').sort());
        // T2538: the stage moves edited in this window; undefined = not touched.
        const _trVal = type === 'single_select' ? transitionsRef?.current?.value : undefined;
        if (_trVal !== undefined || _dlChanged || _ltChanged || _raChanged || _erChanged || _rngChanged || _unChanged || _reqChanged || _cbChanged || _ratChanged || _saChanged || _locChanged || _clChanged || _mfChanged || _dvChanged || _dfChanged || _aiChanged || _plfChanged || _aanChanged || _anfChanged || _aaoChanged || _addRolesChanged || _wsChanged || _progressChanged || _rmChanged || _dauChanged || _ssChanged || _pdChanged) {
          try {
            const fmNow = await getFieldMeta(tableId).catch((e) => { if (_trVal !== undefined) throw e; return {}; });
            const _fKey = `field_${_metaFid}`;
            // T81-S0: the set-or-delete ladder lives in fieldMetaBuild.applyFieldMetaEntry.
            const existing = applyFieldMetaEntry({ ...(fmNow?.fields?.[_fKey] ?? {}) }, {
              type, displayLabel, linkText, displayAsUrl, displayFieldId, roleAccess, editRoles,
              rangeObj: _rangeObj, uniqueCstr, requiredCstr, cbStyle, ratStyle, sortAlpha, renderMode, maxFilesCfg, maxFileMbCfg, maxTotalMbCfg, locationVal: _locVal, checklistVal: _clVal,
              dvObj: _dvObj, aiFillObj: _aiFillObj, plfObj: _plfObj,
              aanVal: _aanVal, anfVal: _anfVal, aaoVal: _aaoVal, addRolesVal: _addRolesVal,
              webhookSilentVal: _wsVal, selectStyleObj: _ssObj, dateAllowanceVal: dateAllowance, transitionsVal: _trVal,
              progressStart: _pProgCustom ? progressStart : null,
              progressEnd:   _pProgCustom ? progressEnd   : null,
              progressMax:   progressMax.trim() === '' ? null : Number(progressMax),
            });
            const updatedFields = { ...(fmNow?.fields ?? {}), [_fKey]: existing };
            if (!Object.keys(existing).length) delete updatedFields[_fKey];
            await putFieldMeta(tableId, { fields: updatedFields });
          } catch (_fme) {
            // fail-open: the Baserow field was saved. Not for stage moves (T2538): a
            // workflow that did not land must not look saved.
            if (_trVal !== undefined) throw new Error('The allowed stage moves were not saved: ' + (_fme?.message || 'try again'));
          }
        }
      }
      // T9: this field was a conditional rollup and the filter is now empty -> it
      // was just converted back to a native rollup/count; drop its sidecar entry.
      if (isEdit && isCondRollup) {
        try {
          // T193: already inside the `schema:<tid>` queue slot (via _persist for
          // detached edits, or the awaited enqueue for foreground conversions),
          // so call GET+PUT directly — a nested enqueue on the same key would
          // deadlock. Serialization against other saves is already guaranteed.
          const _cur = await getConditionalRollups(tableId).catch(() => null);
          if (_cur?.rollups?.some(r => r.fieldId === `field_${fieldId}`)) {
            await putConditionalRollups(tableId, { rollups: _cur.rollups.filter(r => r.fieldId !== `field_${fieldId}`) });
          }
        } catch (_e) { /* fail-open — orphan entry re-evaluates as broken, harmless */ }
      }
      savedRef.current = true;
      // T197: a plain edit (detached) refreshes in place; create + type
      // conversions (foreground) change the column set -> keep the remount.
      window.dispatchEvent(new CustomEvent('edablo:schema-changed', { detail: { tableId, structural: !_detached } }));
      return _res;
    };   // end _persist (errors propagate to the caller's queue/await)

    if (_detached) {
      // Close now; the write runs to completion in the background pill. savedRef
      // suppresses the unmount re-sync (the optimistic grid preview stays until
      // the real refresh). On failure, re-sync the grid to server truth and
      // leave a persistent error pill pointing the user back into the editor.
      savedRef.current = true;
      const _label = p.name || field?.name || 'field';
      const _jobId = beginSchemaSave(_label);
      onClose();
      enqueueSchemaSave(`schema:${tableId}`, _persist)
        .then(res => { endSchemaSave(_jobId, true); if (onSaved) { try { onSaved(res); } catch { /* refresh rides on edablo:schema-changed */ } } })
        .catch(e => {
          endSchemaSave(_jobId, false, e?.message || 'Save failed');
          window.dispatchEvent(new CustomEvent('edablo:schema-changed', { detail: { tableId, structural: false } }));
        });
      return;
    }

    // Foreground (create / type-conversion): keep the modal + button spinner
    // until the write lands, but still go through the shared queue.
    setSaving(true);
    try {
      const _res = await enqueueSchemaSave(`schema:${tableId}`, _persist);
      if (onSaved) await onSaved(_res);
      onClose();
    } catch (e) {
      setError(e?.message || 'Save failed');
      setSaving(false);
    }
  };

  // buildPayload / saveConditionalRollup are internal to save(); only the two
  // consumer-facing entry points leave the hook.
  return { handleLinkDefaultSave, save };
}
