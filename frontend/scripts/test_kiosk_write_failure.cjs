// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_kiosk_write_failure.cjs -- T1698 (c).
 *
 * Dowodzi RZECZY NOSNEJ tego ticketu, a nie tego, ze kod sie uruchamia:
 * nieudany zapis TRZYMA odswiezenie kiosku. Bez tego baner istnieje, ale kiosk
 * przeladowuje sie i kasuje jedyny slad po utraconej wartosci -- czyli mechanizm
 * chroniacy przed cicha utrata sam bywa cicho kasowany.
 *
 * ⚠ Wyciaga PRAWDZIWE funkcje ze zrodla (konwencja `test_view_formatting.cjs`), a nie
 * ich kopie: kopia przeszlaby takze wtedy, gdyby zrodlo sie rozjechalo. Jedyne, co jest
 * podstawione, to `normaliseKiosk` -- import spoza badanego pliku.
 *
 * ⚠ CZEGO TA SONDA NIE DOWODZI, powiedziane wprost: nie dotyka przegladarki, wiec nie
 * mowi, czy baner jest WIDOCZNY ani czy `Retry` klika sie palcem. Mowi o kontrakcie
 * stanu, na ktorym baner stoi. Kroki przegladarkowe sa w polu Verify ticketu.
 */
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const SRC = path.join(__dirname, '..', 'src', 'state', 'kioskMode.js');
let code = fs.readFileSync(SRC, 'utf8');

// Import spoza badanego pliku -> podstawiony. `normaliseKiosk` tylko normalizuje ksztalt.
code = code.replace(/^import\s+\{[^}]*\}\s+from\s+'[^']*';\s*$/m,
  "function normaliseKiosk(raw){ return { enabled: !!(raw && raw.enabled), intervalS: (raw && raw.intervalS) || 0, keepAwake: !!(raw && raw.keepAwake) }; }");
code = code.replace(/^export\s+/gm, '');

const sandbox = {};
vm.createContext(sandbox);
vm.runInContext(code + '\n;({ setKioskConfig, getKiosk, markDirty, clearDirty, isDirty,'
  + ' recordWriteFailure, clearWriteFailure, getWriteFailures, resetKioskState, subscribeKiosk });',
  sandbox, { filename: 'kioskMode.js' });
const K = vm.runInContext('({ setKioskConfig, getKiosk, markDirty, clearDirty, isDirty,'
  + ' recordWriteFailure, clearWriteFailure, getWriteFailures, resetKioskState, subscribeKiosk })',
  sandbox);

let pass = 0, fail = 0;
const ok = (what, cond, detail) => {
  if (cond) { pass++; console.log('  ok  ' + what); }
  else { fail++; console.log('  FAIL ' + what + (detail ? ' -- ' + detail : '')); }
};

// --- KONTROLA UJEMNA NAJPIERW: poza kioskiem nic sie nie zmienia -------------
// Celowo pierwsza. Gdyby stala na koncu, przebieg "wszystko zielone" nie odrozniilby
// sie od "wlaczylem te powierzchnie wszystkim, takze poza kioskiem".
K.resetKioskState();
K.setKioskConfig({ enabled: false });
const offId = K.recordWriteFailure({ label: 'Cena', message: 'nie', retry: async () => {} });
ok('poza kioskiem recordWriteFailure NIE rejestruje nic', offId === null, 'zwrocil ' + offId);
ok('...i nie zmienia stanu dirty', K.isDirty() === false);
ok('...i lista porazek zostaje pusta', K.getWriteFailures().length === 0);

// --- NA KIOSKU: porazka rejestruje sie I TRZYMA odswiezenie -----------------
K.resetKioskState();
K.setKioskConfig({ enabled: true, intervalS: 30 });
ok('kiosk czysty na starcie', K.isDirty() === false && K.getWriteFailures().length === 0);

let emits = 0;
const unsub = K.subscribeKiosk(() => { emits++; });
const id = K.recordWriteFailure({ label: 'Cena', message: 'Not a number', retry: async () => {} });
ok('porazka dostaje id', typeof id === 'string' && id.length > 0, String(id));
ok('LIST: porazka jest widoczna z etykieta i trescia', (() => {
  const f = K.getWriteFailures();
  return f.length === 1 && f[0].label === 'Cena' && f[0].message === 'Not a number';
})(), JSON.stringify(K.getWriteFailures()));
ok('HOLD: porazka czyni kiosk brudnym (to jest cala pointa ticketu)', K.isDirty() === true);
ok('subskrybent zostal powiadomiony (inaczej baner by sie nie przerysowal)', emits >= 1, 'emits=' + emits);

// --- DWIE PORAZKI NIE ZNOSZA SIE NAWZAJEM -----------------------------------
const id2 = K.recordWriteFailure({ label: 'Ilosc', message: 'zla', retry: async () => {} });
ok('druga porazka ma INNY id (inaczej dwie komorki dziela jeden wpis)', id2 !== id, id + ' vs ' + id2);
ok('obie stoja na liscie', K.getWriteFailures().length === 2);
K.clearWriteFailure(id2);
ok('zdjecie drugiej NIE konczy holdu pierwszej', K.isDirty() === true && K.getWriteFailures().length === 1);

// --- ZDJECIE OSTATNIEJ ZWALNIA ODSWIEZANIE ----------------------------------
K.clearWriteFailure(id);
ok('zdjecie ostatniej porazki konczy hold', K.isDirty() === false, 'kiosk zostalby zamrozony na zawsze');
ok('...i lista jest pusta', K.getWriteFailures().length === 0);

// --- ZDJECIE NIEISTNIEJACEJ NIC NIE PSUJE -----------------------------------
const before = K.isDirty();
K.clearWriteFailure('writefail#nie-ma-takiego');
ok('zdjecie nieznanego id jest bez skutku', K.isDirty() === before);
unsub();

// --- POWIEDZ, ZE POWTORZONA PORAZKA TEGO SAMEGO POLA to DWA wpisy -----------
// Nazwane, a nie przemilczane: dwa razy odrzucona ta sama komorka daje dwa pasma.
// Kazdy niesie wlasne `retry`, wiec zwijanie ich do jednego wymagaloby decyzji,
// KTORA wartosc ponawiac -- a to nie jest pytanie, na ktore ten ticket odpowiada.
K.setKioskConfig({ enabled: true, intervalS: 30 });
const a = K.recordWriteFailure({ label: 'Cena', message: 'x', retry: async () => {} });
const b = K.recordWriteFailure({ label: 'Cena', message: 'x', retry: async () => {} });
ok('ta sama etykieta dwa razy = DWA wpisy (udokumentowane, nie przypadkowe)',
   a !== b && K.getWriteFailures().length === 2);

// --- RESET (wylogowanie) CZYSCI PORAZKI -------------------------------------
K.resetKioskState();
ok('reset czysci porazki (cudza nieudana proba nie wita nastepnego czlowieka)',
   K.getWriteFailures().length === 0 && K.isDirty() === false);

console.log('\n' + pass + ' passed, ' + fail + ' failed');
process.exit(fail ? 1 : 0);
