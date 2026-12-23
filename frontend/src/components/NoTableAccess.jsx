// SPDX-License-Identifier: AGPL-3.0-or-later
// components/NoTableAccess.jsx -- T2561: what stands in place of a page widget whose
// table is closed to the person looking at it.
//
// Drawn by the canvas for EVERY kind of widget: the server marks the widget
// (permissions._mark_no_access), and each renderer used to answer in its own way --
// "No records", a load error, an empty frame. It names nothing: not the table, not the
// widget's title (often the name of the table), not how many records there are.
import { Lock } from 'lucide-react';
import { useTranslation } from 'react-i18next';

export default function NoTableAccess() {
  const { t } = useTranslation('table');
  return (
    <div data-no-table-access className="h-full rounded-xl bg-surface">
      {/* a tall widget keeps the sentence near its top, not below the fold */}
      <div className="h-full max-h-60 px-3 flex items-center justify-center gap-1.5 text-xs text-fg-faint text-center">
        <Lock size={12} className="shrink-0" />
        <span>{t('controls.noTableAccess')}</span>
      </div>
    </div>
  );
}
