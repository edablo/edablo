#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T1787 (audyt P-03, P-16): uniewaznianie sesji, przycinanie przy logowaniu
i skrot tokenu w spoczynku (obie fazy).

Czysty python, bez frameworka -- wzorzec `backend/scripts/test_*.py`.
Test siega po PRAWDZIWE funkcje z auth.py; nic tu nie jest przepisane.

⚠ SESSION_FILE USTAWIAMY PRZED IMPORTEM auth. `_SESSION_FILE` wyliczane jest
w czasie importu modulu, wiec ustawienie zmiennej pozniej nie ma zadnego skutku
i test po cichu operowalby na PRODUKCYJNYM pliku sesji.
"""
import atexit
import json
import os
import shutil
import sys
import tempfile
import time

_TMP = tempfile.mkdtemp(prefix="t1787_")
os.environ["SESSION_FILE"] = os.path.join(_TMP, "sessions.json")

# SPRZATANIE PRZEZ atexit, NIE NA KONCU SKRYPTU. Pierwsza wersja zostawiala katalog
# i `check_session_store` slusznie sie o to potknal ("stray session store"). Na koncu
# skryptu by nie wystarczylo: test konczy sie `sys.exit(1)` przy porazce -- czyli
# dokladnie wtedy, gdy ktos bedzie go uruchamial w kolko, zasmiecajac /tmp i zapalajac
# bramke calodrzewowa w CUDZYCH przebiegach (T1660: bramki czytaja drzewo robocze).
atexit.register(lambda: shutil.rmtree(_TMP, ignore_errors=True))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

import auth  # noqa: E402

FAILED = []


def check(name, got, want):
    if got == want:
        print(f"  ok  {name}")
    else:
        print(f"  FAIL {name}: got {got!r}, want {want!r}")
        FAILED.append(name)


def put(token, login, tenant, created, in_memory=True):
    """Zaklada sesje. `in_memory=False` udaje DRUGI PROCES: wpis trafia wprost do
    pliku i nie ma go w `auth.SESSIONS` -- dokladnie ten przypadek, dla ktorego
    revoke_sessions czyta plik zamiast pamieci."""
    rec = {"login": login, "created": created, "ttl": auth.SESSION_TTL_REMEMBER,
           "view_as": None, "tenant_id": tenant}
    _NAMES[auth.session_key(token)] = token
    if in_memory:
        auth.SESSIONS[token] = rec
        auth._save()
    else:
        cur = auth._read_file() or {}
        cur[token] = rec
        with open(os.environ["SESSION_FILE"], "w", encoding="utf-8") as fh:
            json.dump(cur, fh)


def reset():
    auth.SESSIONS.clear()
    with open(os.environ["SESSION_FILE"], "w", encoding="utf-8") as fh:
        json.dump({}, fh)


_NAMES = {}   # digest -> readable test token (P-16 faza 2 trzyma w pliku skroty)


def raw_disk():
    return auth._read_file() or {}


def on_disk():
    """Plik z kluczami przetlumaczonymi na nazwy z testu -- grupy 1-8 sprawdzaja
    KTORE sesje zostaly, a nie w jakim ksztalcie klucza leza."""
    return {_NAMES.get(k, k): v for k, v in raw_disk().items()}


now = time.time()

# ── 1. revoke kasuje wszystkie sesje tozsamosci, cudze zostawia ──────────────
reset()
put("a1", "ala@example.org", "northwind", now - 10)
put("a2", "ala@example.org", "northwind", now - 20)
put("b1", "bob@example.org", "northwind", now - 30)
check("revoke zwraca liczbe skasowanych", auth.revoke_sessions("ala@example.org", "northwind"), 2)
check("sesje ali znikly z dysku", sorted(on_disk()), ["b1"])
check("sesje ali znikly z pamieci", sorted(_NAMES.get(k, k) for k in auth.SESSIONS), ["b1"])

# ── 2. PRZYPADEK, DLA KTOREGO TA FUNKCJA ISTNIEJE: sesja z DRUGIEGO procesu ──
reset()
put("mine", "ala@example.org", "northwind", now - 10)
put("theirs", "ala@example.org", "northwind", now - 20, in_memory=False)
check("plik widzi obie", len(on_disk()), 2)
check("pamiec widzi tylko swoja", len(auth.SESSIONS), 1)
auth.revoke_sessions("ala@example.org", "northwind")
check("revoke zabil TAKZE sesje drugiego procesu", on_disk(), {})

# ── 3. except_token: wlasna sesja przezywa zmiane wlasnego hasla ─────────────
reset()
put("keep", "ala@example.org", "northwind", now - 10)
put("kill", "ala@example.org", "northwind", now - 20)
check("revoke z wyjatkiem", auth.revoke_sessions("ala@example.org", "northwind", except_token="keep"), 1)
check("wyjatek przezyl", sorted(on_disk()), ["keep"])

# ── 4. granica tenanta: ta sama poczta w dwoch tenantach to DWIE osoby ───────
reset()
put("t1", "ala@example.org", "northwind", now - 10)
put("t2", "ala@example.org", "sandbox", now - 10)
auth.revoke_sessions("ala@example.org", "northwind")
check("tenant obcy nietkniety", sorted(on_disk()), ["t2"])

# ── 5. tenant_id=None obejmuje wszystko (konta platformy nie maja tenanta) ───
reset()
put("p1", "ala@example.org", None, now - 10)
put("p2", "ala@example.org", "northwind", now - 10)
auth.revoke_sessions("ala@example.org")
check("bez tenanta kasuje wszystkie", on_disk(), {})

# ── 6. przycinanie zostawia N NAJNOWSZYCH ────────────────────────────────────
reset()
for i in range(25):
    put(f"s{i:02d}", "ala@example.org", "northwind", now - i)     # s00 najnowsza
dropped = auth.prune_login_sessions("ala@example.org", "northwind", keep=20)
left = sorted(on_disk())
check("przyciete 5 z 25", dropped, 5)
check("zostalo 20", len(left), 20)
check("zostaly NAJNOWSZE", left, [f"s{i:02d}" for i in range(20)])

# ── 7. ponizej progu nie rusza nic ───────────────────────────────────────────
reset()
for i in range(3):
    put(f"x{i}", "ala@example.org", "northwind", now - i)
check("ponizej progu: zero", auth.prune_login_sessions("ala@example.org", "northwind", keep=20), 0)
check("ponizej progu: nic nie zniklo", len(on_disk()), 3)

# ── 8. stala jest NAZWANA i ma rozsadna wartosc ──────────────────────────────
check("SESSION_CAP_PER_LOGIN istnieje", isinstance(auth.SESSION_CAP_PER_LOGIN, int), True)
check("SESSION_CAP_PER_LOGIN = 20", auth.SESSION_CAP_PER_LOGIN, 20)

# ── 9. P-16 faza 1: kod czyta skrot, ktory zapisal drugi kanal w fazie 2 ─────
reset()
check("faza 2 jest wlaczona w kodzie", auth._WRITE_HASHED, True)
auth._WRITE_HASHED = False          # grupa 9 odgrywa kanal, ktory jeszcze pisze jawnie
tok = auth.generate_token()
put(auth.session_key(tok), "ala@example.org", "northwind", now - 10, in_memory=False)
auth.SESSIONS.clear()
got = auth.get_session(tok)
check("ciasteczko znajduje wpis zapisany jako skrot", (got or {}).get("login"), "ala@example.org")
check("po jawnym tokenie nie ma wpisu", tok in raw_disk(), False)
auth.logout(tok)
check("logout kasuje wpis w ksztalcie skrotu", raw_disk(), {})

reset()
keep = auth.generate_token()
put(auth.session_key(keep), "ala@example.org", "northwind", now - 10)
put("plainkill", "ala@example.org", "northwind", now - 20)
auth.revoke_sessions("ala@example.org", "northwind", except_token=keep)
check("except_token oszczedza wlasna sesje zapisana jako skrot",
      sorted(raw_disk()), [auth.session_key(keep)])

auth._WRITE_HASHED = True

# ── 10. P-16 faza 2: zapis skrotow + przepisanie zastanych, NIKT nie wylogowany ─
reset()
old = auth.generate_token()
put(old, "ala@example.org", "northwind", now - 10, in_memory=False)      # sprzed fazy 2, jawny
auth.SESSIONS.clear()
auth._WRITE_HASHED = True
try:
    new = auth.generate_token()
    auth.SESSIONS[auth.store_key(new)] = {"login": "bob@example.org", "created": now,
                                          "ttl": auth.SESSION_TTL_DEFAULT,
                                          "view_as": None, "tenant_id": "northwind"}
    auth._save()
    disk = raw_disk()
    check("faza 2: w pliku ZERO jawnych tokenow",
          [k for k in disk if not k.startswith(auth.SESSION_KEY_PREFIX)], [])
    check("faza 2: stary token przepisany na skrot", auth.session_key(old) in disk, True)
    auth.SESSIONS.clear()
    check("faza 2: stare ciasteczko dalej wazne", (auth.get_session(old) or {}).get("login"), "ala@example.org")
    check("faza 2: nowe ciasteczko wazne", (auth.get_session(new) or {}).get("login"), "bob@example.org")
    check("faza 2: sam skrot z pliku NIE jest ciasteczkiem", auth.get_session(auth.session_key(new)), None)
finally:
    auth._WRITE_HASHED = True

# -- T2687: signing out without a session changes nothing ----------------------
reset()
put("real", "ala@example.org", "northwind", time.time())


def stamp():
    return [(os.stat(f).st_ino, os.stat(f).st_mtime_ns) if os.path.exists(f) else None
            for f in (auth._SESSION_FILE, auth._REVOKED_FILE)]


before = stamp()
for token in ("never-issued", "", None):
    auth.logout(token)
check("T2687: no session, both files stay as they were", stamp(), before)
auth.logout("real")
check("T2687: a real session still ends", auth.get_session("real"), None)
put("other", "ola@example.org", "northwind", time.time(), in_memory=False)
auth.logout("other")
check("T2687: a session written by the other process ends too", on_disk(), {})

print()
if FAILED:
    print(f"{len(FAILED)} failed, {8 - 0} groups run")
    sys.exit(1)
print("wszystkie asercje przeszly")
