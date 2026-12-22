// SPDX-License-Identifier: AGPL-3.0-or-later
// T764 group B (the maintainer, 2026-08-26): the system overlays stop being an
// exception -- card, spinner and status all ride theme tokens. The card was
// already on bg-popover; what stayed literal was the spinner (#f97316), the
// circle behind it (bg-orange-100) and the status glyphs. Accepted with the
// trade-off named at decision time: the spinner now follows the TENANT's
// accent, so these screens no longer look identical across tenants.
// components/DbOfflineOverlay.jsx
// Full-screen overlay shown when the connection to the server is lost.
//
// Two tiers, so a normal service restart (an update, ~5s) shows only a calm
// "Reconnecting…" message — NOT the alarming "database lost / read-only" one, which
// would make users think the system crashed. The serious message appears only after
// a prolonged outage (> GRACE), which actually indicates a real problem.
// Polling/state managed by DbHealthContext.

// T1985: every string through i18n (`common` -> connection.*). `common` is
// preloaded by i18nReady before first paint, so the translation is already in
// memory when the server goes away -- no fetch is needed to show this screen.
import { Loader2, ServerOff } from 'lucide-react';
import { useTranslation, Trans } from 'react-i18next';
import { Z } from '../constants';   // T1600: the layer scale
import { useDbHealth } from '../context/DbHealthContext';

const GRACE_MS = 25_000; // below this, treat an outage as a routine reconnect (e.g. a restart)

export default function DbOfflineOverlay() {
  const { dbOnline, retryIn, retryNow, offlineSince } = useDbHealth();
  const { t } = useTranslation('common');
  if (dbOnline) return null;

  // Re-rendered every second by the retryIn countdown, so this elapsed check stays fresh.
  const elapsed = offlineSince ? Date.now() - offlineSince : 0;
  const serious = elapsed >= GRACE_MS;

  return (
    <div
      className="fixed inset-0 flex items-center justify-center"
      // T1600: Z.alert, not a dialog tier -- this message exists for the moment a
      // dialog is frozen, so it has to be ABOVE whatever the user had open.
      style={{ zIndex: Z.alert, background: serious ? 'rgba(15, 23, 42, 0.65)' : 'rgba(15, 23, 42, 0.45)', backdropFilter: 'blur(4px)' }}
    >
      <div className="bg-popover rounded-2xl shadow-modal p-10 flex flex-col items-center w-full max-w-sm mx-4">
        {serious ? (
          <>
            <div className="w-16 h-16 rounded-full bg-danger-bg flex items-center justify-center mb-6">
              <ServerOff size={32} stroke="var(--danger)" strokeWidth={1.75} />
            </div>
            <h2 className="text-lg font-semibold text-fg mb-2 text-center">
              {t('connection.lostTitle')}
            </h2>
            <p className="text-sm text-fg-faint text-center mb-8 leading-relaxed">
              {t('connection.lostBody')}
            </p>
            <p className="text-sm text-fg-faint mb-4">
              {retryIn > 0
                ? <Trans t={t} i18nKey="connection.reconnectingIn" values={{ seconds: retryIn }}
                    components={{ b: <span className="font-medium text-fg-2" /> }} />
                : <span className="text-orange-500">{t('connection.connecting')}</span>}
            </p>
            <button
              onClick={retryNow}
              className="px-5 py-2 rounded-lg bg-accent hover:bg-accent-strong text-accent-fg text-sm font-medium transition-colors"
            >
              {t('connection.retryNow')}
            </button>
          </>
        ) : (
          <>
            <div className="w-16 h-16 rounded-full bg-accent-bg flex items-center justify-center mb-6">
              <Loader2 size={30} className="animate-spin" stroke="var(--accent)" strokeWidth={2} />
            </div>
            <h2 className="text-lg font-semibold text-fg mb-2 text-center">
              {t('connection.reconnectingTitle')}
            </h2>
            <p className="text-sm text-fg-faint text-center leading-relaxed">
              {t('connection.reconnectingBody')}
            </p>
          </>
        )}
      </div>
    </div>
  );
}
