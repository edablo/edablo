# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/security_alerts.py -- T2286 (security audit 2026-10-26, findings F-17, F-10):
# security events reach a PERSON, on the Telegram notifications group.
#
# Until this file the panel RECORDED sign-in failures, "log out everywhere" and the
# rest (audit.log_auth, T1788) and nobody consumed them: a guessing run against an
# account, a designer flag granted to a stranger, a new workspace -- all of it sat
# in panel.audit_log waiting for somebody to ask the right query after the fact.
#
# WHY INLINE (at event time) AND NOT A CRON SCANNER OVER THE AUDIT LOG:
#   * the loudest part of a guessing run is not in the log at all. attempt_guard
#     locks an account after 5 failures and an address after 10, and a REFUSED
#     attempt (429) is deliberately not written as auth.login_failed -- so a scanner
#     would see five rows and then silence exactly while the attack continues.
#     Here every refused attempt is counted too;
#   * a role grant or a new workspace is known, with the actor, at the line that
#     writes it -- a scanner would have to re-derive "what changed" from two row
#     snapshots;
#   * no new cron, no cursor file, no five-minute delay.
# The cost, named: the burst counter is process-local (like attempt_guard itself),
# so a restart mid-run forgets the count. The hourly throttle is NOT process-local
# -- it lives in a small state file shared by the LIVE and beta processes, so a
# deploy does not turn one alert into two.
#
# Host-side events (SSH logins, sudo, reboot-required, unattended-upgrades, a LIVE
# release) are NOT here: they are facts about the machine, not about a request, and
# live in backend/scripts/host_security_alert.py (cron on the serving box).
#
# NEVER RAISES, NEVER BLOCKS: an alert is a side effect of a sign-in or an admin
# write and must not be able to fail or slow either. Sends run on a daemon thread.
#
# SECRETS: the bot token is part of the Telegram URL, and `requests` puts the URL
# into its exception text. So a send failure logs the exception CLASS and the HTTP
# status only -- never str(exc), never the response body.
#
# Configuration (environment, i.e. the service's .env):
#   TELEGRAM_BOT_TOKEN          the existing alert bot (shared with the backup job)
#   TELEGRAM_REPORT_CHAT_ID     the notifications GROUP (never Saved Messages)
#   SECURITY_ALERT_CHAT_ID      optional override of the chat for these alerts only
#   SECURITY_ALERTS=0           silences everything from this module
#   SECURITY_ALERT_TEST_TENANTS comma list, default "sandbox": events on these
#                               tenants are prefixed "[TEST]"
#   SECURITY_ALERT_STATE_FILE   throttle state; default <edablo-state>/security_alert_state.json

import collections
import fcntl
import json
import os
import threading
import time
from datetime import datetime, timezone

from .edablo_mode import is_self_hosted

try:
    from zoneinfo import ZoneInfo
    _TZ = ZoneInfo("Europe/Warsaw")
except Exception:   # silent-ok: no tzdata on the box -> local time, still a time
    _TZ = None

BURST_FAILS = 10          # failed sign-ins ...
BURST_WINDOW = 600        # ... within this many seconds, per address or per account
THROTTLE_S = 3600         # at most one alert per (event type, key) per hour
ACCOUNTS_PER_IP = 3       # T2713: account messages one address can cause per hour
_MAX_KEYS = 5000          # bound on the burst map, like attempt_guard's

_lock = threading.Lock()
_fails = {}               # ("ip"|"acct", key) -> deque[timestamps]
_mem_throttle = {}        # fallback when the state file is unusable
_warned_unconfigured = False

# Tests replace these two; production never touches them.
_sender = None            # callable(text) -> bool
_sync = False             # send on the calling thread


def _state_file():
    return (os.environ.get("SECURITY_ALERT_STATE_FILE")
            or os.path.join(os.environ.get("EDABLO_STATE_DIR") or "/srv/edablo-state",
                            "security_alert_state.json"))


def _t(pl, en):
    """Our operators read Polish; a self-hosted installation gets English (T2357)."""
    return en if is_self_hosted() else pl


def _enabled():
    return os.environ.get("SECURITY_ALERTS", "1") != "0"


def _test_tenants():
    raw = os.environ.get("SECURITY_ALERT_TEST_TENANTS", "sandbox")
    return {t.strip().lower() for t in raw.split(",") if t.strip()}


def _env_label():
    return "beta" if os.environ.get("PANEL_ENV") == "dev" else "live"


def _now_str(ts=None):
    if is_self_hosted():   # the container's clock is UTC, and whose zone it should be is unknown
        return datetime.fromtimestamp(ts or time.time(), timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    d = datetime.fromtimestamp(ts or time.time(), _TZ) if _TZ else datetime.fromtimestamp(ts or time.time())
    return d.strftime("%Y-%m-%d %H:%M")


def _stamps(state, now, keys, also, places):
    """The keys this alert stamps, or None when it may not go out: one of `keys` alerted
    within THROTTLE_S, or every one of `places` is taken. `also` is stamped, never asked."""
    def held(k):
        return now - float(state.get(k) or 0) < THROTTLE_S
    free = [p for p in places if not held(p)][:1]
    if any(held(k) for k in keys) or (places and not free):
        return None
    return [*keys, *also, *free]


def _claim(keys, now=None, also=(), places=()):
    """True when the alert may go out (_stamps) -- and then the stamps are written,
    atomically across processes (flock on the state file). Several keys in
    one claim is what keeps one sign-in burst that trips both the address and the
    account counter from producing two messages."""
    now = now or time.time()
    path = _state_file()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        # T2437 p4: the lock lives on a SIDE file and the state is replaced
        # atomically (atomic_json.write_json_atomic). Truncating and rewriting the state in
        # place left an empty or half-written file whenever a process died or
        # the disk filled between the two -- and an unreadable state reads as
        # "nothing alerted", i.e. a duplicate alert, or worse a lost throttle.
        with open(path + ".lock", "a+") as lk:
            fcntl.flock(lk, fcntl.LOCK_EX)
            try:
                with open(path, encoding="utf-8") as f:
                    raw = f.read()
            except FileNotFoundError:
                raw = ""
            try:
                state = json.loads(raw) if raw.strip() else {}
            except ValueError:
                state = {}
            if not isinstance(state, dict):
                state = {}
            stamps = _stamps(state, now, keys, also, places)
            if stamps is None:
                return False
            state = {k: v for k, v in state.items() if now - float(v or 0) < THROTTLE_S}
            for k in stamps:
                state[k] = now
            from .atomic_json import write_json_atomic
            write_json_atomic(path, state)
            return True
    except OSError:
        # No usable state file (read-only disk, a test box): fall back to this
        # process's memory. Weaker across restarts, never silent.
        with _lock:
            stamps = _stamps(_mem_throttle, now, keys, also, places)
            if stamps is None:
                return False
            for k in stamps:
                _mem_throttle[k] = now
            return True


def _telegram(text):
    global _warned_unconfigured
    bot = os.environ.get("TELEGRAM_BOT_TOKEN")
    chat = os.environ.get("SECURITY_ALERT_CHAT_ID") or os.environ.get("TELEGRAM_REPORT_CHAT_ID")
    if not bot or not chat:
        if not _warned_unconfigured:
            _warned_unconfigured = True
            print("[SECURITY-ALERT] not configured (TELEGRAM_BOT_TOKEN / "
                  "TELEGRAM_REPORT_CHAT_ID) -- alerts are NOT delivered")
        return False
    try:
        import requests
        resp = requests.post("https://api.telegram.org/bot%s/sendMessage" % bot,
                             data={"chat_id": chat, "text": text,
                                   "disable_web_page_preview": "true"}, timeout=15)
        if not resp.ok:
            print("[SECURITY-ALERT] telegram refused: HTTP %s" % resp.status_code)
            return False
        return True
    except Exception as exc:   # noqa: BLE001 -- class only: str(exc) carries the token
        print("[SECURITY-ALERT] telegram send failed: %s" % type(exc).__name__)
        return False


def _deliver(text):
    send = _sender or _telegram
    if _sync:
        send(text)
        return
    threading.Thread(target=send, args=(text,), daemon=True,
                     name="security-alert").start()


def alert(kind, keys, title, lines, tenant=None, hint=None, also=(), places=()):
    """Raise one alert unless (kind, key) already alerted within the hour.

    keys   one key or a list; ALL are stamped when the alert goes out.
    also   stamped with them, but do not hold this alert back.
    places a fixed number of places per hour, one of which this alert takes.
    lines  body lines (already human, PL). tenant decides the [TEST] prefix."""
    try:
        if not _enabled():
            return False
        if isinstance(keys, str):
            keys = [keys]
        if not _claim(["%s|%s" % (kind, k) for k in keys],
                      also=["%s|%s" % (kind, k) for k in also], places=["%s|%s" % (kind, k) for k in places]):
            return False
        t = (tenant or "").strip().lower()
        head = ("[TEST] " if t in _test_tenants() else "") + _t("edablo bezpieczenstwo: ", "edablo security: ") + title
        body = [head]
        if t and not is_self_hosted():
            body.append("Tenant: %s (%s)" % (t, _env_label()))
        body.extend(l for l in lines if l)
        body.append(_t("Czas: %s", "Time: %s") % _now_str())
        if hint:
            body.append(_t("Sprawdz: ", "Check: ") + hint)
        _deliver("\n".join(body))
        return True
    except Exception as exc:   # noqa: BLE001 -- an alert must never break its caller
        print("[SECURITY-ALERT] alert(%s) failed: %s" % (kind, type(exc).__name__))
        return False


# ── (a) burst of failed sign-ins ─────────────────────────────────────────────

def _make_room(now):
    """Called with _lock held and the map full. Stale keys go first; if the map is
    still full, the keys with the FEWEST recent attempts go (a tenth at a time).

    T2437 p4 (Gemini audit part 22): this used to refuse a NEW key once the map
    was full -- `return 0` -- so 5000 failed sign-ins on random non-existing
    logins inside ten minutes silenced the counter for every real account
    afterwards, i.e. a spray switched the brute-force alert off. A guessing run
    against one real account piles attempts on ONE key, so evicting the
    least-hit keys keeps exactly the counters an alert is made of."""
    for k in [k for k, v in _fails.items() if not v or now - v[-1] > BURST_WINDOW]:
        del _fails[k]
    if len(_fails) < _MAX_KEYS:
        return
    drop = max(1, _MAX_KEYS // 10)
    for k, _q in sorted(_fails.items(), key=lambda kv: (len(kv[1]), kv[1][-1]))[:drop]:
        del _fails[k]


def _count(slot, now):
    with _lock:
        q = _fails.get(slot)
        if q is None:
            if len(_fails) >= _MAX_KEYS:
                _make_room(now)
            q = _fails[slot] = collections.deque(maxlen=BURST_FAILS * 20)
        q.append(now)
        while q and now - q[0] > BURST_WINDOW:
            q.popleft()
        return len(q)


def sign_in_failed(tenant, login, ip, refused=False):
    """One failed OR refused (429) sign-in attempt. Called from both sign-in steps.

    `login` may be empty (an address-level refusal happens before the account is
    known) -- then only the address is counted."""
    try:
        now = time.time()
        tenant = (tenant or "").strip().lower()
        login = (login or "").strip().lower()
        # T2718: the name is whatever was typed; in the message it stays one short piece of one line
        login = "".join(c if c.isprintable() else " " for c in login)[:100].replace("://", "[://]")
        n_ip = _count(("ip", ip), now) if ip else 0
        n_acct = _count(("acct", "%s:%s" % (tenant, login)), now) if login else 0
        keys, lines, also, places = [], [], [], []
        if n_acct >= BURST_FAILS:
            keys.append("acct:%s:%s" % (tenant, login))
            lines.append(_t("Konto: %s -- %d nieudanych prob w %d min", "Account: %s -- %d failed attempts in %d min") % (login, n_acct, BURST_WINDOW // 60))
        if n_ip >= BURST_FAILS:
            # per tenant: one says nothing about another. T2713: an account under attack has
            # its own message also when its address had one, at most ACCOUNTS_PER_IP an hour.
            (also if keys else keys).append("ip:%s:%s" % (tenant, ip))
            lines.append(_t("Adres IP: %s -- %d nieudanych prob w %d min", "IP address: %s -- %d failed attempts in %d min") % (ip, n_ip, BURST_WINDOW // 60))
        if not keys:
            return False
        if n_acct >= BURST_FAILS and ip:
            places = ["ipacct:%s:%s:%d" % (tenant, ip, i) for i in range(ACCOUNTS_PER_IP)]
        if n_acct < BURST_FAILS and login:
            lines.append(_t("Ostatnie konto: %s", "Last account: %s") % login)
        if n_ip < BURST_FAILS and ip:
            lines.append(_t("Ostatni adres IP: %s", "Last IP address: %s") % ip)
        if refused:
            lines.append(_t("Blokada prob jest aktywna (kolejne proby sa odrzucane).", "Sign-in is blocked for now (further attempts are refused)."))
        return alert("login_burst", keys, _t("seria nieudanych logowan", "many failed sign-ins"), lines, tenant=tenant, also=also, places=places,
                     hint=_t("Workspace > Users (ostatnie logowanie, IP). Jesli to nie wlasciciel "
                             "konta: zmien haslo i uzyj 'Log out everywhere'.",
                             "Workspace > Users (last sign-in, IP). If it was not the account's "
                             "owner: change the password and use 'Log out everywhere'."))
    except Exception as exc:   # noqa: BLE001
        print("[SECURITY-ALERT] sign_in_failed failed: %s" % type(exc).__name__)
        return False


# ── (b) owner / designer / developer granted ─────────────────────────────────

def role_granted(tenant, email, granted, by=None, new_user=False):
    """`granted` = the privileged things this write ADDED: any of
    'owner', 'designer', 'developer'. Empty -> nothing to say."""
    granted = [g for g in ("owner", "designer", "developer") if g in set(granted or ())]
    if not granted:
        return False
    email = (email or "").strip().lower()
    return alert(
        "role_grant", "%s:%s:%s" % (tenant, email, "+".join(granted)),
        _t("nadano uprawnienia: %s", "rights granted: %s") % ", ".join(granted),
        [_t("Uzytkownik: %s%s", "User: %s%s") % (email, _t(" (NOWE konto)", " (NEW account)") if new_user else ""),
         _t("Nadal: %s", "Granted by: %s") % (by or "?")],
        tenant=tenant,
        hint=_t("czy to nadanie bylo zamierzone (Workspace > Users). Nieznane konto z "
                "takimi uprawnieniami = dezaktywuj i zmien haslo nadajacego.",
                "was this intended (Workspace > Users)? An unknown account with these rights: "
                "deactivate it and change the password of whoever granted them."))


def privileged(roles=(), designer=False, developer=False):
    """The privileged subset of a user's state, as a set -- so a caller computes
    'what this write added' as privileged(after) - privileged(before)."""
    out = set()
    if "owner" in (roles or ()):
        out.add("owner")
    if designer:
        out.add("designer")
    if developer:
        out.add("developer")
    return out


# ── (c) two-factor sign-in switched off ──────────────────────────────────────

def twofa_off(tenant, login, ip=None, by=None):
    """T2403: losing the second factor is worth a look. By the person themselves, or
    (T2674) by an owner for them: `by`."""
    login = (login or "").strip()
    return alert(
        "2fa_disabled", "%s:%s" % (tenant, login.lower()),
        _t("wylaczono logowanie dwuetapowe", "two-factor sign-in was switched off"),
        [_t("Konto: %s", "Account: %s") % login,
         _t("Zresetowal: %s", "Reset by: %s") % by if by else None,
         _t("Adres IP: %s", "IP address: %s") % ip],
        tenant=tenant,
        hint=_t("jesli to nie wlasciciel konta, zakoncz jego sesje i zresetuj haslo.",
                "if the owner of the account did not do this, end its sessions and reset its password."))


# ── (d) log out everywhere ───────────────────────────────────────────────────

def logout_everywhere(tenant, login, ip=None, revoked=None):
    return alert(
        "logout_everywhere", "%s:%s" % (tenant, (login or "").lower()),
        _t("uzyto 'Log out everywhere'", "'Log out everywhere' was used"),
        [_t("Konto: %s", "Account: %s") % login,
         _t("Zakonczone sesje: %s", "Sessions ended: %s") % revoked if revoked is not None else None,
         _t("Adres IP: %s", "IP address: %s") % ip if ip else None],
        tenant=tenant,
        hint=_t("uzytkownik robi to, gdy podejrzewa obce wejscie -- zapytaj go i przejrzyj "
                "logowania tego konta.",
                "people do this when they suspect somebody else got in: ask them, and look at "
                "this account's sign-ins."))


# ── (e) new tenant ───────────────────────────────────────────────────────────

def tenant_created(slug, owner_email, by=None, subdomain=None):
    return alert(
        "tenant_created", str(slug),
        _t("utworzono nowy tenant", "a new tenant was created"),
        [_t("Nowy tenant: %s%s", "New tenant: %s%s") % (slug, _t(" (subdomena %s)", " (subdomain %s)") % subdomain if subdomain else ""),
         _t("Wlasciciel: %s", "Owner: %s") % owner_email,
         _t("Utworzyl: %s", "Created by: %s") % (by or "?")],
        tenant=slug,
        hint=_t("czy ten workspace byl zamowiony. Nieznany = zawies go w rejestrze tenantow.",
                "was this workspace ordered? If nobody knows it, suspend it in the tenant registry."))
