// SPDX-License-Identifier: AGPL-3.0-or-later
import { useState, useEffect } from 'react';
import { useTranslation } from 'react-i18next';
import { parseDuration } from '../components/table/tableHelpers';
import { showToast } from '../utils/toast';
import { isDefiniteWriteFailure } from '../utils/optimisticSave';
import { OVERLAY_TYPES } from '../components/CellEditor';
import { undoStore } from '../state/undoStore';
import { rowTitle } from '../utils/undoLabels';
import useEscapeKey from './useEscapeKey';
import { useKioskDirtyEditor } from './useKioskDirty';   // T1695
import { holdWhile, recordWriteFailure } from '../state/kioskMode';   // T1698

export function useTableEditing({
  fieldTypes, fieldType,
  brRows, setBrRows, brSourceId, dataKeyRef, patchCell, editingCellRef,
  fieldTitlesRef, computeRowStatus, displayItems,
  setFreshDups, setErrorCell, onPatch,
  activeSortRef,
  // T1578: the ORIGIN of the edit. The ticket left this site out because the
  // context was "out of scope" -- true of the hook, not of its only caller:
  // TableGrid holds both and simply was not passing them.
  pageId = null, widgetId = null,
}) {
  const [editingCell, setEditingCell] = useState(null); // { rowId, colId, value, seed }
  // T1695 (the maintainer's decision 2026-09-13, variant (c)): a kiosk page auto-reloads on a
  // timer, and typing into a cell is the ONE moment somebody is actually standing at
  // a hall screen. Until now the reload could land mid-keystroke and take the text
  // with it, with no banner -- the registry saw nothing dirty, because T1534/T1693
  // covered FORM fields and a table cell is a different surface.
  //
  // ⚠ REGISTERED HERE, NOT IN EditableCell, and the reason is the state itself: there
  // is exactly ONE `editingCell` per grid, so there is exactly one thing to register.
  // Doing it per cell would put the call in a component that sits AT its function-size
  // cap and would add a registration to every cell in a virtualised table to describe
  // a single fact. Per-INSTANCE isolation (the T1534 constraint) still holds and is
  // still structural: useKioskDirtyEditor keys on useId, so two grids on one page get
  // two slots and neither ends the other's hold.
  //
  // ⚠ WHAT "UNSAVED" MEANS HERE, chosen rather than inherited (raised by `open tickets
  // 4`). ⚠ TEN AKAPIT MOWIL WCZESNIEJ, ze zamkniecie tej luki „oznacza przeprowadzenie
  // stanu lotu przez CALA sciezke zatwierdzania obu powierzchni". To bylo wywnioskowane
  // z ksztaltu, nie odczytane: obie sciezki maja swoje wywolanie API w JEDNYM miejscu,
  // wiec wystarczylo owinac dwa promisy (`holdWhile`, T1698). Autor akapitu wycofal to
  // zdanie po przeczytaniu `RecordLayoutEngine:220`. Zostaje tu jako ostrzezenie, bo
  // komentarz ZAWYZAJACY koszt naprawy jest sposobem, w jaki naprawa zostaje odlozona.
  useKioskDirtyEditor('cell:' + (brSourceId ?? '?'), !!editingCell, editingCell?.value, editingCell?.seed);
  const { t } = useTranslation('table');

  const commitCell = (rowId, colId, value) => {
    setEditingCell(null);
    let saveValue = value;
    if (fieldTypes[colId] === 'duration') {
      const parsed = parseDuration(String(saveValue ?? ''));
      if (parsed != null) saveValue = parsed;
    }
    if (brRows != null && brSourceId) {
      const dk = dataKeyRef.current[colId] ?? colId;
      const ft = fieldTitlesRef.current[colId] ?? dk;
      const rowSnap4 = brRows?.find(r => (r.Id ?? r.id) === rowId);
      // Duplicate placeholder (optimistic, not yet in DB): a PATCH on its tmp id
      // would 404. Buffer the edit ON the row instead (_pendingEdits: {dk} for the
      // cell display, {ft} for the eventual PATCH); useRowOps flushes it once the
      // real row lands. The value still shows immediately, so the row is editable
      // while the duplicate is being created in the background.
      if (rowSnap4?._optimistic) {
        setBrRows(prev => prev?.map(r => {
          if ((r.Id ?? r.id) !== rowId) return r;
          const others = (r._pendingEdits ?? []).filter(e => e.dk !== dk);
          return { ...r, [dk]: saveValue, _pendingEdits: [...others, { dk, ft, value: saveValue }] };
        }) ?? null);
        return;
      }
      const _oldVal = rowSnap4 ? rowSnap4[dk] : undefined;
      const _valueChanged = JSON.stringify(rowSnap4?.[dk]) !== JSON.stringify(saveValue);
      // Detect if the edited field is a sort key whose value actually changes (row would move on re-sort)
      const _sortCols = activeSortRef?.current ?? [];
      const _isSortFieldChanged = _sortCols.some(({id}) => (dataKeyRef.current[id] ?? id) === dk)
        && _valueChanged;
      // Optimistic update so the new value shows immediately
      setBrRows(prev => prev?.map(r => (r.Id ?? r.id) === rowId ? { ...r, [dk]: saveValue } : r) ?? null);
      // Sort key changed: pin row at current position (orange New position border) until click-outside re-sorts it
      if (_isSortFieldChanged) {
        const _posIdx = displayItems.findIndex(it => it.type === 'row' && (it.row.original.Id ?? it.row.original.id) === rowId);
        setFreshDups(prev => ({...prev, [rowId]: { srcId: rowId, pos: 'stay', posIdx: _posIdx, status: 'sorted', msg: 'Will be sorted' }}));
      }
      // T1214: nothing actually changed (opened a cell, closed it without typing —
      // the outside-click path commits regardless). Skip the write: a PATCH with an
      // identical value still stamps last-modified and flashes the row for everyone
      // else on the page. Exact-equality only, so a re-typed value in a different
      // shape still goes through.
      if (!_valueChanged) return;
      // T1698: hold trwa do ODPOWIEDZI serwera. Owijany jest SAM `patchCell`, a nie
      // lancuch `.then` -- ten zapisuje krok undo, wiec trzymanie kiosku przez niego
      // przedluzyloby hold poza rzecz, ktorej strzeze, a rzut wewnatrz `.then`
      // czytalby sie jako nieudany zapis. (Korekta `edablo-dev-8b`: tu NIE MA
      // `await` do owiniecia -- to goly lancuch promise, wiec trzyma sie promise.)
      // Wczesny `return` wyzej zostaje nad tym celowo: komorka otwarta i zamknieta
      // bez pisania nie wysyla PATCH-a, wiec nie ma czego trzymac.
      const _p = patchCell(brSourceId, rowId, { [ft]: saveValue });
      // T2202: holdWhile returns a DERIVED promise (`.finally`) that rejects with
      // the write. The failure is handled on `_p` below (inline cell error), so the
      // derived one is handled here too -- otherwise every validation rejection the
      // user already sees in the cell ("Must be at least 100.") reaches GlitchTip as
      // an unhandled rejection (EDABLO-FRONTEND-3C/3D/3F/3G, 12.11).
      holdWhile(_p, 'cell').catch(() => { /* owned by the _p.catch below */ });
      _p
        .then(() => {
          // F10: record committed edit on the session-global undo stack (Topbar Undo/Redo).
          // T1279: which FIELD is not enough to recognise the step -- the same
          // column is edited in twenty rows in a row. Name the record too, by the
          // value of the grid's first column (rowSnap4 is the pre-edit row).
          if (_valueChanged) {
            const _rt = rowTitle(rowSnap4, Object.values(dataKeyRef.current ?? {}));
            undoStore.record([{ tableId: brSourceId, rowId, ft, oldVal: _oldVal, newVal: saveValue }],
              _rt ? `${ft} — ${_rt}` : `Edit "${ft}"`,
              { op: 'cell', ctx: { pageId, widgetId } });   // T1578: ctx joins the meta that was already here
          }
        })
        .catch((err) => {
          // Uncertain failure (navigation abort, timeout, network, 5xx): the write usually
          // committed — do NOT revert or toast; the offline overlay owns the "your work is
          // safe" UX. Only a definite 4xx rejection means the value did not land.
          if (!isDefiniteWriteFailure(err)) return;
          rowSnap4 && setBrRows(prev => prev?.map(r => (r.Id ?? r.id) === rowId ? rowSnap4 : r) ?? null);
          // T1698 (c): komorka znika ze zwirtualizowanej listy, a oba ponizsze
          // oznaczenia gasna same (4 s / 1,5 s). Na kiosku nikt ich nie zobaczy, a
          // odswiezenie skasuje ostatni slad -- wiec porazka rejestruje sie takze
          // trwale, z ponowieniem. Poza kioskiem zwraca null: bez zmiany zachowania.
          const _retry = async () => {
            await patchCell(brSourceId, rowId, { [ft]: saveValue });
            setBrRows(prev => prev?.map(r => (r.Id ?? r.id) === rowId ? { ...r, [dk]: saveValue } : r) ?? null);
          };
          if (err?.status === 422 && err?.fieldErrors) {
            const vmsg = err.fieldErrors[ft] ?? err.fieldErrors._general ?? Object.values(err.fieldErrors)[0] ?? t('cellError.invalid');
            setErrorCell({ rowId, colId, msg: String(vmsg) });
            setTimeout(() => setErrorCell(null), 4000);
            recordWriteFailure({ label: ft, message: String(vmsg), retry: _retry });
            return;
          }
          showToast(t('toast.saveFailed'));
          setErrorCell({ rowId, colId });
          setTimeout(() => setErrorCell(null), 1500);
          recordWriteFailure({ label: ft, message: t('toast.saveFailed'), retry: _retry });
        });
    } else if (onPatch) {
      onPatch(rowId, colId, saveValue);
    }
  };

  // Close editing cell on outside click
  useEffect(() => {
    if (!editingCell) return;
    const close = e => {
      if (e.target.closest('[data-cell-editor]')) return;
      if (e.target.closest('[data-portal]')) return; // calendar/dropdown portals - don't commit on click inside them
      // Inline blur-commit editors (text/number/date/dateTime/duration) fire onBlur AFTER this
      // mousedown, so closing here would unmount the input before it commits and drop the edit.
      // Commit the current value instead. Overlay editors (select/multiSelect/longText/collaborators)
      // already save on interaction, so just close.
      const et = fieldType(editingCell.colId);
      if (OVERLAY_TYPES.has(et)) setEditingCell(null);
      else commitCell(editingCell.rowId, editingCell.colId, editingCell.value);
    };
    document.addEventListener('mousedown', close);
    return () => document.removeEventListener('mousedown', close);
  }, [editingCell]);

  // Close editing cell on Escape — always cancel (no commit). T1345: on the shared
  // stack, so a picker opened FROM the editor takes the first Escape and the editor
  // the second, instead of both closing at once.
  useEscapeKey(() => setEditingCell(null), !!editingCell);

  // Sync editingCellRef only — no re-fetch here to avoid overwriting optimistic update.
  // SSE delivers the real value after PATCH lands; rollback handles errors.
  useEffect(() => {
    editingCellRef.current = editingCell;
  }, [editingCell]);

  return { editingCell, setEditingCell, commitCell };
}
