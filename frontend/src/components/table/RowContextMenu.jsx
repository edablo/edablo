// SPDX-License-Identifier: AGPL-3.0-or-later
import { Fragment } from 'react';
import SmartPortal from '../SmartPortal';
import useEscapeKey from '../../hooks/useEscapeKey';
import { ArrowUp, ArrowDown, Copy, Clipboard, Maximize2, Trash2, Link2Off, Link2, Wand2, Sparkles, SquarePen } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { MenuSurface, MenuItem, MenuSeparator } from '../MenuPrimitives';

// T963/T971: the row context menu was the audit's blind spot -- a hand-rolled
// action list (12 inline-styled buttons at 13px, its own separators, its own
// surface recipe) hiding under table/. It rides MenuPrimitives now: canonical
// 28px rows, the T956 in-row icon size, MenuSeparator hairlines, and the new
// MenuItem `danger` tone for the delete row. The inline fontSize tokens died
// as a side effect of fixing the composition, not the other way round.
export default function RowContextMenu({
  rowMenuOpenId, rowMenuAnchor, setRowMenuOpenId,
  selectedRows,
  allowAdd, allowCopy, allowDelete, allowBulkEdit, allowPublicLink, allowEnlarge, onUnlink,
  onAiExtract, onAiFill, onBulkEdit, onPublicLink,
  handleInsertAbove, handleInsertBelow, handleBulkDuplicate,
  handleDuplicateRow, handleCopyCells, handleEnlargeRow,
  setConfirmDeleteState,
}) {
  useEscapeKey(() => setRowMenuOpenId(null), !!rowMenuOpenId);
  const { t } = useTranslation('table');
  if (!rowMenuOpenId) return null;
  const single = !(selectedRows.size > 1 && selectedRows.has(rowMenuOpenId));
  // T2385: a separator goes BETWEEN the groups that are shown. It used to sit in front of each
  // group, so the menu opened with a line above its first item.
  const groups = [
    [allowAdd && single, (<>
        {allowAdd && single && <MenuItem icon={ArrowUp}
          onClick={() => { const id = rowMenuOpenId; setRowMenuOpenId(null); handleInsertAbove(id); }}>
          {t('rowMenu.insertAbove')}</MenuItem>}
        {allowAdd && single && <MenuItem icon={ArrowDown}
          onClick={() => { const id = rowMenuOpenId; setRowMenuOpenId(null); handleInsertBelow(id); }}>
          {t('rowMenu.insertBelow')}</MenuItem>}
    </>)],
    [allowCopy, (<>
        {allowCopy && <MenuItem icon={Copy}
          onClick={() => { const id = rowMenuOpenId; const m = selectedRows.size > 1 && selectedRows.has(id); setRowMenuOpenId(null); m ? handleBulkDuplicate() : handleDuplicateRow(id); }}>
          {selectedRows.size > 1 && selectedRows.has(rowMenuOpenId) ? t('rowMenu.duplicateRows', { count: selectedRows.size }) : t('rowMenu.duplicate')}</MenuItem>}
        {allowCopy && <MenuItem icon={Clipboard}
          onClick={() => { const id = rowMenuOpenId; setRowMenuOpenId(null); handleCopyCells(id, false); }}>
          {t('rowMenu.copyToClipboard')}</MenuItem>}
        {allowCopy && <MenuItem icon={Clipboard}
          onClick={() => { const id = rowMenuOpenId; setRowMenuOpenId(null); handleCopyCells(id, true); }}>
          {t('rowMenu.copyToClipboardHeader')}</MenuItem>}
    </>)],
    [allowBulkEdit, (<>
        {allowBulkEdit && <MenuItem icon={SquarePen}
          onClick={() => { const id = rowMenuOpenId; setRowMenuOpenId(null); onBulkEdit?.(id); }}>
          {selectedRows.size > 1 && selectedRows.has(rowMenuOpenId) ? t('rowMenu.editCellsN', { count: selectedRows.size }) : t('rowMenu.editCells')}</MenuItem>}
    </>)],
    [allowPublicLink && single, (<>
        {allowPublicLink && single && <MenuItem icon={Link2}
          onClick={() => { const id = rowMenuOpenId; setRowMenuOpenId(null); onPublicLink?.(id); }}>
          {t('rowMenu.publicLink')}</MenuItem>}
    </>)],
    [(onAiExtract || onAiFill) && single, (<>
        {onAiExtract && single && <MenuItem
          iconNode={<Wand2 size={14} className="flex-shrink-0 text-accent" />}
          onClick={() => { const id = rowMenuOpenId; setRowMenuOpenId(null); onAiExtract(id); }}>
          {t('rowMenu.aiExtract')}</MenuItem>}
        {onAiFill && single && <MenuItem
          iconNode={<Sparkles size={14} className="flex-shrink-0 text-accent" />}
          onClick={() => { const id = rowMenuOpenId; setRowMenuOpenId(null); onAiFill(id); }}>
          {t('rowMenu.aiFill')}</MenuItem>}
    </>)],
    [allowEnlarge, (<>
        {allowEnlarge && <MenuItem icon={Maximize2}
          onClick={() => { const id = rowMenuOpenId; setRowMenuOpenId(null); handleEnlargeRow(id); }}>
          {t('rowMenu.enlargeRow')}</MenuItem>}
    </>)],
    [onUnlink, (<>
        {onUnlink && <MenuItem icon={Link2Off}
          onClick={() => { const id = rowMenuOpenId; setRowMenuOpenId(null); onUnlink(id); }}>
          {t('rowMenu.unlink')}</MenuItem>}
    </>)],
    [allowDelete, (<>
        {allowDelete && <MenuItem danger icon={Trash2}
          onClick={() => { const id = rowMenuOpenId; const m = selectedRows.size > 1 && selectedRows.has(id); setRowMenuOpenId(null); setConfirmDeleteState({ ids: m ? [...selectedRows] : [id], type: m ? 'bulk' : 'single' }); }}>
          {selectedRows.size > 1 && selectedRows.has(rowMenuOpenId) ? t('rowMenu.deleteRows', { count: selectedRows.size }) : t('rowMenu.deleteRow')}</MenuItem>}
    </>)],
  ].filter(([on]) => on).map(([, node], i) => <Fragment key={i}>{i > 0 && <MenuSeparator />}{node}</Fragment>);
  return (
    <SmartPortal anchor={rowMenuAnchor} placement="bottom-start" onClose={() => setRowMenuOpenId(null)} zIndex={9999}>
      <MenuSurface style={{ minWidth: 172 }}>
        {groups}
      </MenuSurface>
    </SmartPortal>
  );
}
