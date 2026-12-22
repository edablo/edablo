// SPDX-License-Identifier: AGPL-3.0-or-later
// components/MaintenanceBanner.jsx -- T1993 (the maintainer, 2026-10-22).
//
// What it says: the panel is READ-ONLY for a few minutes. Two sources, one message
// family, both from /api/health via DbHealthContext:
//   * `maintenance` -- the planned switch (`edablo-maintenance on`, backend/maintenance.py).
//     While it is on, every Baserow write answers 423, so the banner is the warning
//     BEFORE the user loses an edit, and the 423 toast is the receipt AFTER.
//   * `baserowDown` -- Baserow stopped answering without the switch (an unplanned
//     restart). Writes would fail with a raw upstream error; this tells them why.
//
// ⚠ NOT DbOfflineOverlay. Reads keep working in both cases, so a full-screen
// "Reconnecting" would block exactly what still works. A pill that leaves the page
// usable is the honest shape of "you can look, you cannot save".
//
// Mounted in App.jsx next to DbOfflineOverlay, with the rest of the save-state
// family (see the T1698 note there): global, not dependent on a page having Layout.
// Bottom-centre, not top: the top edge belongs to the Topbar and the kiosk banner.
import { Wrench } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Z } from '../constants';
import { useDbHealth } from '../context/DbHealthContext';

export default function MaintenanceBanner() {
  const health = useDbHealth();
  const { t } = useTranslation('common');
  if (!health || !health.dbOnline) return null;   // offline: DbOfflineOverlay owns the screen
  const { maintenance, baserowDown } = health;
  if (!maintenance && !baserowDown) return null;

  const title = maintenance ? t('connection.maintenanceTitle') : t('connection.baserowDownTitle');
  // Every word here comes from i18n, in the viewer's language. The operator's free-text
  // `msg` (edablo-maintenance on "...") is NOT shown: it is typed once in one language and
  // read by users in five, so splicing it in mixed Polish into an English sentence on the
  // first real window (the maintainer, 2026-10-22). It stays in /api/health for operators.
  const body = t('connection.maintenanceBody');

  return (
    <div
      role="status"
      aria-live="polite"
      className="fixed bottom-4 left-1/2 -translate-x-1/2 max-w-[calc(100vw-32px)] flex items-start gap-3 px-4 py-2.5 rounded-xl shadow-modal border border-warn-line bg-warn-bg text-warn text-sm"
      style={{ zIndex: Z.alert }}
    >
      <Wrench size={16} className="shrink-0 mt-0.5" />
      <div className="min-w-0">
        <div className="font-semibold">{title}</div>
        <div className="opacity-95">{body}</div>
      </div>
    </div>
  );
}
