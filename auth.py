# SPDX-License-Identifier: AGPL-3.0-or-later
# auth.py -- session management
# Sessions are kept in a JSON file, so they survive a restart of the service.
# remember=False -> TTL 8 h, remember=True -> TTL 30 days
# T1121: ONE file for every process that serves the panel (stable and beta may run
# side by side), hence the flock and the atomic write.

import os, time, hashlib, json, fcntl, contextlib, threading, uuid
from backend.session_cookie import COOKIE
from config import USERS, ALL_ROLES

SESSION_TTL_DEFAULT  = 8  * 3600        # 8 godzin
SESSION_TTL_REMEMBER = 30 * 24 * 3600   # 30 dni

# T1033: session-file path. The module dir IS the serving tree, and
# edablo-deploy REPLACES that tree on every deploy -- a session file living
# here died with each deploy and logged everyone out, which made the 30-day
# remember-me TTL (correct since day one) meaningless in practice. The
# deploy-proof default lives in the data root.
#
# T1121: ONE file for every tree. T1033 named the file after the serving tree's
# basename, which kept beta and stable apart -- but users reach both on the same
# address, and the proxy only picks the other upstream when `edablo_channel=beta` is set, so both
# channels send the SAME session cookie. A token minted on one channel was
# unknown on the other: 401, re-login, and the fresh Set-Cookie overwrote the
# other channel's token -- one forced login per hop, forever. Sharing the file is
# what commit 1aabd7d1 called "session sharing"; T1033 dropped it by accident.
# SESSION_FILE env still wins.
_DIR = os.path.dirname(os.path.abspath(__file__))
_DATA_DIR = os.environ.get("PANEL_DATA_DIR") or "/srv/edablo-data"
_SHARED_NAME = ".sessions.json"


def _default_session_file():
    if os.path.isdir(_DATA_DIR):
        return os.path.join(_DATA_DIR, _SHARED_NAME)
    return os.path.join(_DIR, "sessions.json")


_SESSION_FILE = os.environ.get("SESSION_FILE") or _default_session_file()
_LOCK_FILE = _SESSION_FILE + ".lock"
# T2441: removals are remembered on disk, so no writer can bring a dead session
# back. See `_save`.
_REVOKED_FILE = _SESSION_FILE + ".revoked.json"

# {key: {login, created, ttl, view_as}} -- key is the token itself, or its
# digest `session_key(token)` (T1787 P-16, below)
SESSIONS = {}
_last_mtime = 0.0   # kept for old callers/tests; the change signal is _last_sig
# T2441: (inode, mtime_ns, size) of the session file and of the revoked file as
# seen at the last load/save. `os.replace` gives every save a new inode, so two
# saves inside one second are no longer invisible (mtime had 1 s resolution).
_last_sig = None
# T2441: keys revoked anywhere -> time of revocation. Mirrors _REVOKED_FILE.
REVOKED = {}
# T2441: one in-process lock around EVERY read or write of SESSIONS/REVOKED.
# The threadpool runs up to 40 requests at once in one process; flock only
# serialises the file, not the dict. Re-entrant: login -> _save -> prune -> _save.
_MEM_LOCK = threading.RLock()
# A tombstone lives as long as the longest session could, plus a day of slack.
_REVOKED_KEEP_S = SESSION_TTL_REMEMBER + 24 * 3600


@contextlib.contextmanager
def _locked():
    """Exclusive lock around every read-modify-write of the session file. Two
    processes may share it (stable and beta); without the lock a save
    racing another save silently drops whatever the loser had just minted. A
    system that cannot give us the lock degrades to the old unlocked behaviour
    rather than refusing to log anyone in -- but LOUDLY (T2399): an unlocked
    write can lose a just-minted session or undo a revoke, and that used to
    happen without a trace."""
    fh = None
    try:
        fh = open(_LOCK_FILE, "a+")
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
    except Exception as exc:          # noqa: BLE001
        print(f"[auth] SESSION FILE LOCK FAILED ({type(exc).__name__}: {exc}); "
              f"writing {_LOCK_FILE!r} unlocked", flush=True)
        try:
            from backend.observability.swallow import swallow
            swallow("auth._locked", lock_file=_LOCK_FILE)
        except Exception:             # noqa: BLE001 -- logging must not block a sign-in
            pass
        if fh is not None:
            try:
                fh.close()
            except Exception:
                pass
        fh = None
    try:
        yield
    finally:
        if fh is not None:
            try:
                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
            except Exception:
                pass
            try:
                fh.close()
            except Exception:
                pass


def _read_file(path=None):
    """Sessions as they are ON DISK, expired entries dropped. Returns None when
    the file cannot be read or parsed -- None means "no answer", NOT "no
    sessions", and the callers keep that distinction."""
    path = path or _SESSION_FILE
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return None
    if not isinstance(data, dict):
        return None
    now = time.time()
    return {t: s for t, s in data.items()
            if isinstance(s, dict)
            and now - s.get("created", 0) <= s.get("ttl", SESSION_TTL_DEFAULT)}


def _read_revoked():
    """Tombstones on disk {key: revoked_at}, old ones dropped. {} when absent. A file
    that is there and will not read locks nobody out, but it does not forget either
    (T2464): the tombstones this process already holds stay, so a signed-out session
    does not come back and the next save writes them down again."""
    try:
        with open(_REVOKED_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        return dict(REVOKED)
    if not isinstance(data, dict):
        return dict(REVOKED)
    now = time.time()
    out = {}
    for k, v in data.items():
        try:
            if now - float(v) <= _REVOKED_KEEP_S:
                out[str(k)] = float(v)
        except (TypeError, ValueError):
            continue
    return out


def _write_json_atomic(path, data):
    """fsync'd write through a tmp file that is unique per process AND thread
    (T2441: `.tmp.<pid>` was shared by all 40 threadpool workers of a process,
    so two saves wrote into one file). 0600, see T1570 below."""
    tmp = "%s.tmp.%d.%d.%s" % (path, os.getpid(), threading.get_ident(), uuid.uuid4().hex[:8])
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _stat_sig(path):
    try:
        st = os.stat(path)
    except OSError:
        return None
    return (st.st_ino, st.st_mtime_ns, st.st_size)


def _files_sig():
    return (_stat_sig(_SESSION_FILE), _stat_sig(_REVOKED_FILE))


def _is_revoked(key, revoked=None):
    revoked = REVOKED if revoked is None else revoked
    if key in revoked:
        return True
    k = str(key)
    return not k.startswith(SESSION_KEY_PREFIX) and session_key(k) in revoked


def _tombstone_keys(keys):
    """Every shape a removed key can take: as named, and its digest."""
    out = set()
    for k in keys or ():
        if not k:
            continue
        out.add(k)
        if not str(k).startswith(SESSION_KEY_PREFIX):
            out.add(session_key(k))
    return out


def _rev(sess):
    """Revision of a session entry (T2457). Absent on entries written before it = 0."""
    try:
        return int((sess or {}).get("_rev") or 0)
    except (TypeError, ValueError):
        return 0


def _bump(sess):
    sess["_rev"] = _rev(sess) + 1


def _merge_newer(disk, mem, revoked):
    """The file merged with this process's memory, per key: the NEWER entry wins
    (higher `_rev`), memory on a tie, revoked keys left out.

    T2457 (Gemini re-audit R2-23): this used to be "memory wins", always. Two
    processes share the file, so a process still holding the copy from BEFORE a
    role or capability was taken away wrote it back on its next save for any
    reason -- somebody else signing in was enough -- and the demoted person was
    owner / designer again until the cookie ran out. Tombstones (T2441) cover a
    REMOVED session; a CHANGED one needs a version, and this is it. Every change
    to a stored entry goes through `_save(mutate=...)`, which bumps `_rev` on the
    merged entry under the file lock."""
    merged = dict(disk or {})
    for k, v in (mem or {}).items():
        if _is_revoked(k, revoked):
            continue
        cur = merged.get(k)
        if cur is None or _rev(v) >= _rev(cur):
            merged[k] = v
    for k in [k for k in merged if _is_revoked(k, revoked)]:
        merged.pop(k, None)
    return merged


def _migrate_legacy():
    """One-off fold of the per-tree files (T1033 shape) into the shared one, so
    switching to it does not log everybody out on the way in. Only ever runs
    while the shared file is still absent."""
    merged = {}
    try:
        names = sorted(n for n in os.listdir(os.path.dirname(_SESSION_FILE))
                       if n.startswith(".sessions-") and n.endswith(".json"))
    except Exception:
        return merged
    for n in names:
        merged.update(_read_file(os.path.join(os.path.dirname(_SESSION_FILE), n)) or {})
    return merged


def _load():
    """Wczytuje sesje z pliku. Dysk jest źródłem prawdy dla OBU kanałów: każdy
    zapis idzie tam natychmiast, pod lockiem."""
    global SESSIONS, REVOKED, _last_sig
    with _MEM_LOCK:
        _last_sig = _files_sig()
        REVOKED = _read_revoked()
        data = _read_file()
        if data is not None:
            SESSIONS = {k: v for k, v in data.items() if not _is_revoked(k)}
            return
        if not os.path.exists(_SESSION_FILE):
            legacy = _migrate_legacy()
            if legacy:
                SESSIONS = legacy
                _save()
            return
    # Plik istnieje, ale jest nieczytelny (np. przerwany zapis). Zerowanie
    # SESSIONS kosztowałoby wylogowanie WSZYSTKICH w każdym procesie — pamięć
    # zostaje, kolejny zapis odbuduje plik.


def _noted_at(key, stored, now):
    """The time written on the note of an ended session (T2691). A note is dropped
    _REVOKED_KEEP_S after it, so it is dated back until it ends an hour after the session
    itself would have. A key with no entry keeps the full time."""
    names = [key] if str(key).startswith(SESSION_KEY_PREFIX) else [key, session_key(key)]
    sess = next((d[n] for d in (stored or {}, SESSIONS) for n in names if n in d), None)
    try:
        ends = float(sess["created"]) + float(sess.get("ttl", SESSION_TTL_DEFAULT))
    except (TypeError, KeyError, ValueError):
        return now
    return min(now, ends + 3600 - _REVOKED_KEEP_S)


def _save(removed=None, mutate=None):
    """Zapisuje sesje. Plik moze byc wspoldzielony, wiec zapis SCALA: tokeny tego
    procesu wygrywaja, cudze przezywaja. Kasowanie trzeba NAZWAC (`removed`) —
    brak tokenu w pamieci tego procesu nie dowodzi, ze sesja nie istnieje; mogl
    ja przed chwila wystawic drugi kanal.

    T2441 (audyt Gemini, czesc 26): do tego dnia KASOWANIE PRZEGRYWALO z kazdym
    zapisem, ktory przyszedl po nim. `merged.update(SESSIONS)` wpisywal z powrotem
    kazdy token, ktory ten proces mial jeszcze w pamieci, a `removed` chronil tylko
    przed WLASNYM kasowaniem tego zapisu -- wiec wylogowanie, zmiana hasla albo
    dezaktywacja na jednym procesie (albo w jednym watku) wracaly przy nastepnym
    zapisie z drugiego. Teraz kazde kasowanie zostawia NAGROBEK w `_REVOKED_FILE`
    na czas zycia najdluzszej sesji, a scalanie, odczyt i wyszukiwanie pomijaja
    kazdy klucz z nagrobkiem -- skasowana sesja nie wraca niczyim zapisem.
    Ten sam proces trzyma `_MEM_LOCK` na calosc, wiec watki nie przeplataja sie.

    T2457 (R2-23): "this process wins" held for CHANGED entries too, so a stale
    copy undid a demotion made by the other process. The merge is now per key by
    revision (`_merge_newer`). `mutate(merged)` is the ONE way to change a stored
    entry: it runs on the merged, freshest entries while the file lock is held,
    bumps `_rev` (`_bump`) on what it changes and returns how many it changed;
    0 and nothing removed = nothing is written."""
    global SESSIONS, REVOKED, _last_mtime, _last_sig
    drop = _tombstone_keys(removed)
    with _MEM_LOCK:
        try:
            with _locked():
                revoked = _read_revoked()
                stored = _read_file()
                if drop:
                    now = time.time()
                    for k in drop:
                        revoked[k] = _noted_at(k, stored, now)
                merged = _merge_newer(stored, SESSIONS, revoked)
                if mutate is not None and not mutate(merged) and not drop:
                    return
                if _WRITE_HASHED:
                    _hash_plain_keys(merged)
                if drop:
                    _write_json_atomic(_REVOKED_FILE, revoked)
                # T1570 (decyzja opiekuna projektu 2026-09-06): 0600 NA PLIKU TYMCZASOWYM, nie na
                # docelowym. Ten zapis konczy sie `os.replace`, wiec plik sesji dziedziczy
                # tryb tymczasowego -- czyli `chmod 600` na samym `.sessions.json` zyje
                # dokladnie do nastepnego zalogowania i wraca do 0644 z umaska. Zmierzone
                # tego dnia: 1232 WAZNE tokeny czytelne dla kazdego procesu na maszynie.
                # Tryb ustawia `_write_json_atomic`, zeby przezyl migracje i odtworzenie
                # maszyny.
                _write_json_atomic(_SESSION_FILE, merged)
                SESSIONS = merged
                REVOKED = revoked
                _last_mtime = os.path.getmtime(_SESSION_FILE)
                _last_sig = _files_sig()
        except (OSError, ValueError, TypeError) as exc:
            # Nie rzucamy: zapis sesji nie moze wywrocic logowania. Ale kasowanie
            # MUSI dzialac tez wtedy -- w pamieci tego procesu sesja jest martwa.
            for k in drop:
                SESSIONS.pop(k, None)
                REVOKED[k] = time.time()
            if mutate is not None:
                # T2457: the file could not be written, but THIS process must still
                # honour the change (a demotion that only failed to persist).
                mutate(SESSIONS)
            print(f"[auth] session save failed: {exc}", flush=True)


def generate_token():
    return hashlib.sha256(os.urandom(32)).hexdigest()


# T1787 P-16: the session file used to hold tokens in PLAIN text, so one read of
# `.sessions.json` was a set of ready cookies. The file now holds a DIGEST of the token
# (`sha256` here is the digest at rest; the one in `generate_token` only draws a token).
#
# TWO PHASES, because two processes with different code versions may share the file:
#   phase 1 (_WRITE_HASHED = False): reads understand BOTH key shapes, writes stay plain.
#          Must reach every process that shares the file before phase 2 starts.
#   phase 2 (_WRITE_HASHED = True): new sessions are stored as a digest and every write
#          rewrites the plain keys it finds -- nobody is logged out, because a process
#          on phase 1 finds an entry in either shape.
# The prefix tells a digest from a plain token (both are 64 hex characters).
SESSION_KEY_PREFIX = "h1:"
# Phase 2 is on since 2026-09-25.
_WRITE_HASHED = True


def session_key(token):
    """Klucz sesji w spoczynku: skrot tokenu z prefiksem."""
    return SESSION_KEY_PREFIX + hashlib.sha256(str(token).encode("utf-8")).hexdigest()


def store_key(token):
    """Klucz, pod ktorym TEN kod zapisuje nowa sesje (zalezy od fazy)."""
    return session_key(token) if _WRITE_HASHED else token


def _keys_of(token):
    """Oba ksztalty, pod ktorymi token moze lezec w pliku.

    ⚠ Ciasteczko z prefiksem skrotu nie pasuje do NICZEGO. Prawdziwy token to czysty
    hex i nigdy go nie ma, a bez tej odmowy klucz przepisany z wykradzionego pliku
    trafilby w `SESSIONS[klucz]` wprost -- czyli skrot bylby ciasteczkiem i cala faza 2
    nie chronilaby niczego. Zlapane testem 10, nie przegladem."""
    if not token or str(token).startswith(SESSION_KEY_PREFIX):
        return ()
    return (token, session_key(token))


def _lookup(token):
    """(klucz, sesja) z pamieci -- jawny klucz albo skrot; (None, None) gdy brak."""
    with _MEM_LOCK:
        if any(k in REVOKED for k in _keys_of(token)):
            return None, None
        for k in _keys_of(token):
            s = SESSIONS.get(k)
            if s is not None:
                return k, s
    return None, None


def _hash_plain_keys(store):
    """Faza 2: jawne klucze -> skroty, w miejscu."""
    for k in [k for k in store if not str(k).startswith(SESSION_KEY_PREFIX)]:
        store.setdefault(session_key(k), store[k])
        store.pop(k, None)


# T2399: login(username, password) is gone. It compared PLAINTEXT passwords
# against USERS, which has been empty since T14; every sign-in goes through
# backend.tenant_auth.tenant_login (bcrypt). A dead plaintext path is exactly what a
# scanner flags, and the one thing nobody should revive by accident.


def logout(token):
    """Usuwa sesję — na dysku też, żeby wylogowanie objęło oba kanały."""
    if not get_session(token):
        return                      # unknown or already ended: nothing is written
    with _MEM_LOCK:
        for k in _keys_of(token):
            SESSIONS.pop(k, None)
        _save(removed=set(_keys_of(token)))


# T1787 (P-03): a password change used to leave every other session alive, so the one
# reaction a person knows after a suspected break-in did not log the intruder out.
# The cap keeps the file small: scripted runs sign in again and again and never log
# out, and a session lives up to 30 days.
SESSION_CAP_PER_LOGIN = 20


def _same_identity(sess, login, tenant_id):
    """Czy wpis nalezy do TEJ tozsamosci. Tenant porownujemy tylko, gdy podany --
    konta platformy (USERS) nie maja `tenant_id`, a konta tenantow maja, i jedna
    funkcja musi obsluzyc oba, inaczej powstalaby druga kopia tej samej logiki."""
    if (sess.get("login") or "").strip().lower() != (login or "").strip().lower():
        return False
    return tenant_id is None or sess.get("tenant_id") == tenant_id


def revoke_sessions(login, tenant_id=None, except_token=None):
    """Kasuje WSZYSTKIE sesje jednej tozsamosci. Zwraca liczbe skasowanych.

    ⚠ CZYTA PLIK, NIE PAMIEC TEGO PROCESU -- i to jest cala trudnosc tej funkcji.
    Plik moze byc wspoldzielony przez kilka procesow, wiec sesja moze
    istniec, a ten proces nigdy o niej nie slyszal. Uniewaznienie oparte na
    `SESSIONS` zostawiloby przy zyciu dokladnie te sesje, ktore siedza w drugim
    procesie -- czyli polowe problemu, wygladajaca na calosc.
    Z tego samego powodu tokeny trzeba NAZWAC w `_save(removed=...)`: sam ich brak
    w pamieci nic nie kasuje (patrz docstring `_save`)."""
    with _MEM_LOCK:
        merged = session_snapshot()
        spared = set(_keys_of(except_token)) if except_token else set()
        doomed = {t for t, sess in merged.items()
                  if t not in spared and _same_identity(sess, login, tenant_id)}
        if not doomed:
            return 0
        for t in doomed:
            SESSIONS.pop(t, None)
        _save(removed=doomed)
        return len(doomed)


def prune_login_sessions(login, tenant_id=None, keep=None):
    """Zostawia `keep` najnowszych sesji tej tozsamosci, kasuje starsze.

    Wolane PO zalozeniu sesji, z `login()` i z `mint_session()`. Bez tego liczba
    waznych tokenow rosla w nieskonczonosc az do ttl -- patrz pomiar wyzej.
    20, a nie 3: naszym najciezszym uzytkownikiem nie jest czlowiek, tylko przebieg
    headless, ktory loguje sie wielokrotnie w jednym zadaniu i nigdy nie wylogowuje.
    Czlowiek z telefonem, laptopem i drugim laptopem potrzebuje trzech; 20 daje zapas,
    ktorego nikt realnie nie dotknie, a i tak sciaga 1761 do rzedu 200."""
    keep = SESSION_CAP_PER_LOGIN if keep is None else keep
    with _MEM_LOCK:
        merged = session_snapshot()
        mine = [(sess.get("created", 0), t) for t, sess in merged.items()
                if _same_identity(sess, login, tenant_id)]
        if len(mine) <= keep:
            return 0
        mine.sort(reverse=True)                 # najnowsze pierwsze
        doomed = {t for _, t in mine[keep:]}
        for t in doomed:
            SESSIONS.pop(t, None)
        _save(removed=doomed)
        return len(doomed)


def session_snapshot():
    """Every live session this process can know of: the file merged with its own
    memory, tombstoned keys left out (T2441). A copy -- mutate SESSIONS, not this."""
    with _MEM_LOCK:
        revoked = dict(REVOKED)
        revoked.update(_read_revoked())
        # T2457: the newer entry per key, not "memory wins" -- see _merge_newer.
        return _merge_newer(_read_file(), SESSIONS, revoked)


def _reload_if_changed(force=False):
    """Przeladowuje sesje, jesli plik sesji albo plik nagrobkow sie zmienil.
    T2441: porownuje (inode, mtime_ns, size) obu plikow, nie samo mtime w
    sekundach -- dwa zapisy w tej samej sekundzie byly dla starej heurystyki
    niewidoczne, wiec uniewaznienie z drugiego procesu moglo przejsc bokiem."""
    global _last_mtime
    sig = _files_sig()
    if sig[0] is None:
        return
    if force or sig != _last_sig:
        _load()
        try:
            _last_mtime = os.path.getmtime(_SESSION_FILE)
        except OSError:
            pass


# T2457 (Gemini re-audit R2-32): an unknown token used to force a re-read of both
# session files on EVERY request -- parsed under _MEM_LOCK although nothing had
# changed -- so random cookies from anybody slowed every signed-in user down.
# `_reload_if_changed()` already sees every write of the other process: each one
# ends in os.replace (new inode) and the signature is (inode, mtime_ns, size) of
# BOTH files (test_t2457_fake_cookie_reload part 3 proves it with the net off).
# The forced re-read stays only as a net under that signature -- an inode number
# can be reused by a later save -- and runs at most once per this many seconds.
_FORCE_RELOAD_MIN_S = 1.0
_last_forced = 0.0


def _force_reload_due():
    global _last_forced
    now = time.monotonic()
    with _MEM_LOCK:
        if now - _last_forced < _FORCE_RELOAD_MIN_S:
            return False
        _last_forced = now
        return True


def get_session(token):
    """Zwraca dane sesji lub None jesli wygasla / nie istnieje."""
    if not token:
        return None
    _reload_if_changed()
    key, s = _lookup(token)
    if s is None and _force_reload_due():
        # "Nieznany tutaj" znaczy czesto "wystawiony przed chwila na drugim
        # kanale" — zanim odrzucimy ciasteczko, pytamy dysk. T2457: at most once
        # per _FORCE_RELOAD_MIN_S, see _force_reload_due.
        _reload_if_changed(force=True)
        key, s = _lookup(token)
    if not s:
        return None
    ttl = s.get("ttl", SESSION_TTL_DEFAULT)
    if time.time() - s.get("created", 0) > ttl:
        with _MEM_LOCK:
            SESSIONS.pop(key, None)
            _save(removed={key})
        return None
    return s


def get_user_from_request(cookies_str):
    """Parsuje cookie z requestu, zwraca (user_dict, session) lub (None, None)."""
    token = session_token(cookies_str)
    session = get_session(token)
    if not session:
        return None, None
    user = USERS.get(session["login"])
    if not user:
        return None, None
    return user, session


def get_effective_role(user, session):
    """Zwraca efektywną rolę. Owner może podglądać jako inne role (View-As).
    T56: view_as bywa listą -> zwróć reprezentatywną pojedynczą rolę (najwyższa
    wg ALL_ROLES) dla konsumentów oczekujących stringa. Egzekwowanie i tak
    ignoruje View-As (permissions.effective_roles czyta realną rolę)."""
    if user.get("role") == "owner":
        va = session.get("view_as")
        if isinstance(va, list) and va:
            valid = [r for r in va if r in ALL_ROLES]
            if valid:
                return sorted(valid, key=ALL_ROLES.index)[-1]
        elif isinstance(va, str) and va:
            return va
    return user["role"]


def set_view_as(token, roles):
    """Ustawia podgląd jako inne role (View-As). Tylko owner. T56: przyjmuje
    listę (lub pojedynczy string -> [string]); odrzuca 'owner'/nieznane; pusto
    -> None (tryb owner, bez podglądu)."""
    _, session = _lookup(token)
    if not session:
        return
    user = USERS.get(session["login"])
    # Owner check tolerant of both stores: legacy USERS dict and the tenant-auth
    # session snapshot (_pu) used by panel_users-backed logins.
    real_role = (user or {}).get("role") or (session.get("_pu") or {}).get("role")
    if real_role != "owner":
        return
    if isinstance(roles, str):
        roles = [roles]
    seen = set()
    clean = []
    for r in (roles or []):
        if not isinstance(r, str):
            continue
        rr = r.strip().lower()
        if rr in ALL_ROLES and rr != "owner" and rr not in seen:
            seen.add(rr)
            clean.append(rr)
    patch_session(session, {"view_as": clean or None})


def patch_session(session, patch):
    """Change top-level fields of ONE stored session and persist. `session` is the
    object `get_session` handed out. Returns True when an entry was changed.

    T2457 (R2-23): the old shape -- mutate the object in SESSIONS, then `_save()`
    -- wrote the WHOLE in-memory entry, `_pu` included, over whatever the other
    process had stored since. The change is now applied to the merged entry under
    the file lock, so it cannot carry a stale role along."""
    if not isinstance(session, dict):
        return False
    ident = (session.get("login"), session.get("tenant_id"), session.get("created"))
    with _MEM_LOCK:
        key = next((k for k, v in SESSIONS.items() if v is session), None)
        if key is None:      # SESSIONS was reloaded since the caller got its object
            key = next((k for k, v in SESSIONS.items()
                        if (v.get("login"), v.get("tenant_id"), v.get("created")) == ident), None)
        if key is None:
            return False
        done = []

        def change(store):
            entry = store.get(key)
            if not isinstance(entry, dict):
                return 0
            entry.update(patch)
            _bump(entry)
            done.append(1)
            return 1

        _save(mutate=change)
        session.update(patch)       # the caller's reference answers the same in this request
        return bool(done)


def parse_cookie(cookie_str, name):
    """Parsuje wartość ciasteczka po nazwie."""
    if not cookie_str:
        return None
    for part in cookie_str.split(";"):
        k, _, v = part.strip().partition("=")
        if k.strip() == name:
            return v.strip()
    return None


def session_token(cookie_str):
    """The session token of a request's Cookie header, or None (backend/session_cookie.py)."""
    return parse_cookie(cookie_str, COOKIE) or None


# Wczytaj sesje przy imporcie modułu
_load()
