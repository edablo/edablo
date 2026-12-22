// SPDX-License-Identifier: AGPL-3.0-or-later
// components/table/useHeaderUiState.js — header/column popover + modal UI state
// for TableGrid (T81 S3 extraction — pure useState relocation, zero behavior
// change). One flat cluster: the column header menu, the column-settings
// popover, the lead-column mode picker, the schema field-editor / dependencies
// modals, the D4 insert-target relay and the inline header-label editor.
// The two useEscapeKey wirings for headerMenu / leadColPicker intentionally
// STAY in TableGrid so the global escape-stack registration order relative to
// the other layers is untouched.
import { useState } from 'react';

// T1607: `headerMenu` / `headerMenuAnchor` are GONE. efbd071b (2026-06-09)
// replaced the intermediate header menu with a right-click that opens the column
// settings directly -- "instead of showing the intermediate HeaderMenu that
// required a second click" -- and removed the only call that ever opened it. The
// two states outlived that by three months: never written, so permanently null,
// so HeaderMenu never rendered and every prop carrying them carried nothing.
export default function useHeaderUiState() {
  const [colSettings,   setColSettings]   = useState(null);
  const [leadColPicker, setLeadColPicker] = useState(null);  // {anchor} for row-number mode picker
  const [addColPicker,  setAddColPicker]  = useState(null);  // {anchor} for the designer "+" hidden-column picker
  const [fieldEditor,   setFieldEditor]   = useState(null); // numeric Baserow field id — E12 S1 schema edit via FieldEditorModal
  const [depsField,     setDepsField]     = useState(null); // numeric Baserow field id — E12-display D3 dependencies modal
  const [insertTarget,  setInsertTarget]  = useState(null); // D4: {fieldId:'field_XXX', side:'left'|'right'} — pending move after create
  const [editingHeader, setEditingHeader] = useState(null);
  const [editingLabel,  setEditingLabel]  = useState('');
  return {
    colSettings, setColSettings,
    leadColPicker, setLeadColPicker,
    addColPicker, setAddColPicker,
    fieldEditor, setFieldEditor,
    depsField, setDepsField,
    insertTarget, setInsertTarget,
    editingHeader, setEditingHeader,
    editingLabel, setEditingLabel,
  };
}
