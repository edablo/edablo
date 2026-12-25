#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T1788 (audyt P-05): zdarzenia uwierzytelnienia w panel.audit_log.

Czysty python, bez frameworka i BEZ BAZY -- `log_change` jest podmieniany, wiec
test sprawdza to, co naprawdę może się zepsuć po cichu: ksztalt aktora, zakres
tenanta i to, ze te zdarzenia NIE wpadaja do strumienia historii rekordu.
Zapis do PG jest wspolny z `log_change`, ktory dziala od T1225 -- nie ma sensu
testowac go po raz drugi przez atrape polaczenia.
"""
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
os.environ.setdefault("AUDIT_STRICT", "1")      # nieznana akcja ma tu RZUCAC

from backend import audit  # noqa: E402

FAILED = []


def check(name, got, want):
    if got == want:
        print(f"  ok  {name}")
    else:
        print(f"  FAIL {name}: got {got!r}, want {want!r}")
        FAILED.append(name)


CAPTURED = []
audit.log_change = lambda *a, **k: CAPTURED.append((a, k))   # noqa: E731

AUTH = tuple(a for a in audit.AUDIT_ACTIONS if a.startswith("auth."))

# ── 1. wszystkie akcje auth.* sa zarejestrowane i NIE sa wierszowe ───────────
check("jest siedemnascie akcji auth.* (T2399/T2403: invite_accepted, invite_deactivated, 2fa_enabled, 2fa_disabled, 2fa_disable_failed; T2605: login_unavailable)", len(AUTH), 17)
check("zadna nie trafia do strumienia wiersza",
      [a for a in AUTH if a in audit.row_actions()], [])
check("wszystkie sa na liscie wykluczonych",
      sorted(a for a in AUTH if a in audit.excluded_actions()), sorted(AUTH))

# ── 2. kazda ma CZYTELNA etykiete, nie surowy klucz ──────────────────────────
raw = [a for a in AUTH if audit.action_label(a) == a]
check("zadna etykieta nie jest surowym kluczem", raw, [])

# ── 3. log_auth sklada aktora tak, ze _actor/_tenant go WIDZA ────────────────
# To jest sedno: przy logowaniu nie ma `current`, wiec gdyby ksztalt byl zly,
# kazdy wpis mialby actor=None i dziennik bylby bezuzyteczny -- bez zadnego bledu.
CAPTURED.clear()
audit.log_auth("auth.login", "Ala@EXAMPLE.org ", "northwind", ip="1.2.3.4", remember=True)
(args, kw) = CAPTURED[0]
current = kw["current"]
check("akcja przekazana", args[0], "auth.login")
check("bez table_id i row_id", (args[1], args[2]), (None, None))
check("_actor widzi login", audit._actor(current), "Ala@EXAMPLE.org ")
check("_tenant widzi tenanta", audit._tenant(current), "northwind")
check("source = auth", kw["source"], "auth")
check("ip w changes", args[3]["ip"], "1.2.3.4")
check("dodatkowe pola przechodza", args[3]["remember"], True)

# ── 4. None w extra jest POMIJANE (zeby nie zasmiecac kolumny changes) ───────
CAPTURED.clear()
audit.log_auth("auth.password_change", "bob@example.org", "northwind", by=None, sessions_revoked=3)
args, _ = CAPTURED[0]
check("None odsiane z extra", "by" in args[3], False)
check("wartosc 0/liczba zostaje", args[3]["sessions_revoked"], 3)

# ── 5. brak ip nie wysypuje wpisu (nieudana proba bez naglowka) ──────────────
CAPTURED.clear()
audit.log_auth("auth.login_failed", "nikt@example.org", None)
args, kw = CAPTURED[0]
check("ip=None gdy nieznane", args[3]["ip"], None)
check("tenant None nie wywala", audit._tenant(kw["current"]), None)

print()
if FAILED:
    print(f"{len(FAILED)} failed")
    sys.exit(1)
print("wszystkie asercje przeszly")
