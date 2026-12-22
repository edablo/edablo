// SPDX-License-Identifier: AGPL-3.0-or-later
// state/kioskMode.js -- is the page currently on screen a KIOSK, and is anything
// unsaved on it (T1534 S3).
//
// Two facts that live in different components and have to meet:
//   * the FLAG comes from the page config, which only InterfacePage loads;
//   * the CHROME is drawn by Layout, which is InterfacePage's parent and never
//     sees that config.
// A store rather than a context for the same reason accentTheme.js is
// a store: the value changes on a page load, not on a render,
// and threading a prop up through the router would put kiosk in the signature of
// components that have no business knowing about it.
//
// ⚠ THE DIRTY REGISTRY IS NOT A CONVENIENCE, it carries the maintainer's decision of
// 2026-09-12: a kiosk HOLDS its refresh while a form has unsaved changes, and
// SAYS SO. That means "is anything dirty" has to be answerable from outside the
// form -- and nothing in this app answered it before. Forms register themselves
// while they hold changes and drop out when they save or discard; the count, not
// a boolean, because two forms can be open and the second closing must not clear
// the first one's hold.
//
// The rejected options decided something the question never asked and it belongs
// here too, where the next reader stands: A KIOSK IS EDITABLE. Read-only would
// have made the whole question moot. See utils/kioskRefresh.js.
import { normaliseKiosk } from '../utils/kioskRefresh';

let kiosk = normaliseKiosk(null);      // { enabled, intervalS, keepAwake }
const dirty = new Set();               // opaque keys, one per unsaved form
const subs = new Set();

function emit() { for (const fn of subs) { try { fn(); } catch { /* a bad subscriber must not stop the others */ } } }

/** Called by whoever loads the page config. Idempotent: same answer, no emit. */
export function setKioskConfig(raw) {
  const next = normaliseKiosk(raw);
  if (next.enabled === kiosk.enabled && next.intervalS === kiosk.intervalS
      && next.keepAwake === kiosk.keepAwake) return;
  kiosk = next;
  emit();
}

export function getKiosk() { return kiosk; }

/**
 * A form says "I hold unsaved changes" with a key of its own choosing, and drops
 * it on save or discard. Returns the un-register, so a caller can hand it
 * straight to an effect cleanup and cannot forget the pair -- a forgotten
 * clearDirty would freeze the kiosk permanently, which is the worst outcome of
 * the three the decision weighed.
 */
export function markDirty(key) {
  if (!key) return () => {};
  const before = dirty.size;
  dirty.add(key);
  if (dirty.size !== before) emit();
  return () => clearDirty(key);
}

export function clearDirty(key) {
  if (dirty.delete(key)) emit();
}

// T1698 (decyzja opiekuna projektu 2026-09-14): "zapisane" ma znaczyc PRZYJETE, nie WYSLANE.
// Zatwierdzenie pola zdejmowalo hold w chwili wyslania PATCH-a, a `window.location
// .reload()` w locie ANULUJE zadanie -- czyli kiosk niszczyl WLASNY zapis, nie zas
// przegrywal z siecia. Zmierzone po stronie serwera (sesja `calculator`): PATCH
// wyslany +31 ms, hold zdjety +1538 ms, przeladowanie +4251 ms, odpowiedz nigdy,
// a GET wiersza po wszystkim NIE zawiera wartosci -- przy kontroli dodatniej, w
// ktorej przebiegi bez opoznienia zapisaly sie poprawnie.
//
// ⚠ DLACZEGO TO NIE JEST HOOK, mimo ze reszta rejestru nim jest: lot zadania nie
// jest stanem KOMPONENTU. Trwa przez `await` na sciezce zatwierdzania i musi
// przezyc odmontowanie edytora -- ten zamyka sie, zanim serwer odpowie. Hook
// zwolnilby hold dokladnie wtedy, kiedy jest najbardziej potrzebny.
//
// Token powstaje TUTAJ i nie przechodzi przez wolajacego, wiec kolizji dwoch
// rownoleglych zapisow NIE DA SIE napisac -- to samo ograniczenie, ktore wewnatrz
// Reacta zalatwia `useId` (KL o wspolnym wpisie w `Set`). `finally` pokrywa
// sukces, blad i odrzucenie, wiec hold nie moze zostac na zawsze.
let _flight = 0;
export function holdWhile(promise, label = 'save') {
  const release = markDirty('inflight:' + label + '#' + (++_flight));
  return Promise.resolve(promise).finally(release);
}

// T1698 (c) (decyzja opiekuna projektu 2026-09-14: „OBA -- (b) hold do odpowiedzi serwera ORAZ
// (c) powierzchnia bledu z ponowieniem"). (b) zamknal utrate przez ANULOWANIE lotu.
// To zamyka druga, rozlaczna sciezke: zapis, ktory serwer NA PEWNO odrzucil (4xx).
//
// ⚠ DLACZEGO NIE WYSTARCZYLA ISTNIEJACA POWIERZCHNIA: obie sciezki juz cos pokazuja
// -- `setFieldError` w detalu rekordu i `setErrorCell` w komorce -- ale OBIE gasna po
// 4 s (1,5 s bez tresci bledu). Na biurku to jest poprawne: czlowiek patrzy, gdy
// klika. Na kiosku NIE MA KOGO: edytor zamknal sie przy zatwierdzeniu, wartosc
// zostala cofnieta, komunikat gasnie po czterech sekundach, a odswiezenie kasuje
// ostatni slad. Trzy rzeczy znikaja po kolei i zadna nie zostawia pytania.
//
// ⚠ I DLATEGO PORAZKA WCHODZI DO TEGO SAMEGO REJESTRU `dirty`, a nie do wlasnego:
// niezapisana wartosc JEST niezapisana zmiana, wiec kiosk ma ja trzymac dokladnie
// tak, jak trzyma otwarty edytor (decyzja opiekuna projektu z T1693). Gdyby porazka miala
// wlasny rejestr, odswiezenie skasowaloby jedyny dowod na to, ze cos przepadlo --
// czyli mechanizm chroniacy przed cicha utrata sam bylby cicho kasowany. Jeden
// rejestr znaczy tez, ze `announce` z `kioskRefresh.js` obejmuje ten przypadek bez
// jednej dodatkowej linii.
//
// Polityka „tylko kiosk" stoi TU, a nie w dwoch miejscach wolajacych: to jest
// decyzja o tym, KIEDY ta powierzchnia obowiazuje, a nie szczegol zapisu pola. Poza
// kioskiem zwracamy null i zostaje dotychczasowe zachowanie -- swiadomie, bo tam
// gasnacy komunikat ma adresata.
let _failSeq = 0;
const failures = new Map();   // id -> { id, label, message, retry }

export function recordWriteFailure({ label = '', message = '', retry = null } = {}) {
  if (!kiosk.enabled) return null;
  const id = 'writefail#' + (++_failSeq);
  failures.set(id, { id, label, message, retry });
  markDirty(id);   // emituje; trzyma odswiezenie, dopoki porazka stoi na ekranie
  return id;
}

export function clearWriteFailure(id) {
  if (failures.delete(id)) clearDirty(id);   // emituje i zdejmuje hold
}

export function getWriteFailures() { return [...failures.values()]; }

export function isDirty() { return dirty.size > 0; }

export function subscribeKiosk(fn) {
  subs.add(fn);
  return () => subs.delete(fn);
}

// Tests and the logout path: a store that survives a user change would tell the
// next person's page that the previous person's form is still unsaved.
export function resetKioskState() {
  kiosk = normaliseKiosk(null);
  dirty.clear();
  failures.clear();   // T1698 (c): inaczej cudza nieudana proba zapisu wita nastepnego czlowieka
  emit();
}
