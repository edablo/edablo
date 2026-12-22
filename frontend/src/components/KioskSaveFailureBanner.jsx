// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * components/KioskSaveFailureBanner.jsx -- T1698 (c), decyzja opiekuna projektu 2026-09-14.
 *
 * Co robi: pokazuje zapisy, ktore serwer NA PEWNO odrzucil, i daje je ponowic.
 * Zyje tak dlugo, jak dlugo wartosc jest niezapisana -- w przeciwienstwie do
 * `setFieldError`/`setErrorCell`, ktore gasna po 4 s. Na kiosku nie ma kogo
 * zdazyc poinformowac w cztery sekundy, a po nich odswiezenie kasuje slad.
 *
 * ⚠ DLACZEGO MONTUJE SIE W `App.jsx`, A NIE W `Layout`: kiosk ODMONTOWUJE chrome.
 * Dokladnie ten sam powod postawil tam `DbOfflineOverlay` i jest to sprawdzone
 * zdanie z T1698, a nie domysl -- baner bedacy czescia `Layout` znikalby na
 * jedynej powierzchni, dla ktorej powstal.
 *
 * ⚠ CZEGO TU CELOWO NIE MA: przypadku NIEPEWNEJ porazki (abort nawigacji, timeout,
 * siec, 5xx). Tam zapis czesto wsiadl i wlascicielem komunikatu jest
 * `DbOfflineOverlay`; pokazanie „nie zapisano" byloby klamstwem w druga strone.
 * Rozstrzyga `isDefiniteWriteFailure` po stronie wolajacego -- jedyne zrodlo prawdy.
 *
 * Ksztalt wizualny swiadomie przepisany z `SaveErrorBanner` (czerwone pasmo,
 * `AlertTriangle`, `RotateCw`, Retry po prawej): to jest ta sama rzecz dla
 * czytelnika -- „zapis nie wszedl, praca jest u Ciebie" -- a dwa rozne wyglady
 * dla jednego znaczenia musialby ktos kiedys ujednolicic.
 */
import { useEffect, useState, useCallback } from 'react';
import { AlertTriangle, RotateCw, X } from 'lucide-react';
import { subscribeKiosk, getWriteFailures, clearWriteFailure } from '../state/kioskMode';

export default function KioskSaveFailureBanner() {
  const [items, setItems] = useState(getWriteFailures);
  const [busy, setBusy] = useState({});

  useEffect(() => subscribeKiosk(() => setItems(getWriteFailures())), []);

  const onRetry = useCallback(async (it) => {
    if (!it.retry) { clearWriteFailure(it.id); return; }
    setBusy(b => ({ ...b, [it.id]: true }));
    try {
      await it.retry();
      clearWriteFailure(it.id);   // dopiero PO odpowiedzi serwera -- to jest caly ten ticket
    } catch {
      // Ponowienie tez padlo: wpis ZOSTAJE. Zdjecie go tutaj zamienialoby
      // „nie zapisano" w „zapisano" bez zadnego dowodu ze strony serwera.
      setBusy(b => { const n = { ...b }; delete n[it.id]; return n; });
    }
  }, []);

  if (!items.length) return null;

  return (
    <div className="fixed top-0 inset-x-0 z-[60] flex flex-col">
      {items.map(it => (
        <div key={it.id}
          className="flex items-center justify-between gap-3 px-4 py-2 bg-red-500 text-white text-sm">
          <div className="flex items-center gap-2 min-w-0">
            <AlertTriangle size={16} className="shrink-0" />
            <span className="truncate">
              {`Not saved${it.label ? `: ${it.label}` : ''}. ${it.message || 'The server rejected this change.'} Your value is still here — retry.`}
            </span>
          </div>
          <div className="flex items-center gap-2 shrink-0">
            <button onClick={() => onRetry(it)} disabled={!!busy[it.id]}
              className="flex items-center gap-1 px-3 py-1 rounded-lg text-xs font-semibold bg-red-600 hover:bg-red-700 disabled:opacity-60 transition-colors">
              <RotateCw size={12} /> {busy[it.id] ? 'Retrying…' : 'Retry'}
            </button>
            {/* Odrzucenie jest JAWNE i tylko ludzkie -- nic nie zdejmuje tego wpisu
                samo z siebie, bo wtedy wrocilaby cisza, ktora ten ticket usuwa. */}
            <button onClick={() => clearWriteFailure(it.id)} aria-label="Dismiss"
              className="p-1 rounded-lg hover:bg-red-600 transition-colors">
              <X size={14} />
            </button>
          </div>
        </div>
      ))}
    </div>
  );
}
