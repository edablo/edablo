# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/attempt_guard.py -- T1424: counting FAILED sign-in attempts, and
# locking a key out for a while once there are too many of them.
#
# Two problems live at POST /api/auth/login and they are not the same problem
# (audit 2026-09-06, section 5):
#   * guessing -- unlimited tries against one account, with nothing slowing them
#     down but the cost of the hash;
#   * that cost ITSELF -- bcrypt is ~0.1-0.3 s of CPU per try (tenant_users.py),
#     so anyone on the internet, with no account at all, can occupy the shared
#     thread pool with nothing but sign-in requests.
# The second one is why the check has to come BEFORE the password is verified:
# a limiter that runs after bcrypt stops the guessing and pays the DoS in full.
#
# Deliberately NOT merged with the two limiters already in the tree, though it
# borrows their shape (sliding window, one lock, a bounded dict):
#   router_public_form._rate_limit   counts EVERY request from an IP in a window
#   router_auth._forgot_throttled    counts EVERY reset mail per (ip|account)
# Those two are about VOLUME. This one is about FAILURE -- a correct password
# forgets the count, so someone who signs in forty times a day never meets it,
# while a guesser meets it on the eleventh try. Same pattern, different question,
# and folding them together would give one of them the wrong policy.
#
# It is also NOT geo_common.pace (T1425), which the shape recalls: that one
# protects a foreign service FROM US and makes the caller wait; this one protects
# US from a caller and never waits at all. Waiting is the whole thing being
# avoided here -- a held thread is exactly what the attack is asking for.
#
# Process-local, like auth.SESSIONS and both limiters above. Two workers would
# each hold their own counters, so the real ceiling is (workers x max_fails);
# the panel runs one uvicorn process per service today, and a shared store is
# only worth it when that stops being true.

import contextlib
import hashlib
import hmac
import ipaddress
import math
import os
import secrets
import socket
import sys
import threading
import time

from .edablo_mode import is_self_hosted


# ── whose X-Forwarded-For is believed (T2356) ───────────────────────────────
# The header is only as good as the machine that wrote it. On our servers the
# firewall lets nobody but Caddy reach the port (T1785), so there every peer is
# the proxy. A self-hosted panel publishes its port, and whoever reaches that port
# directly could write any address into the header and so reset its own limits.
#
#   EDABLO_TRUSTED_PROXIES   comma-separated: IP, network (10.0.0.0/8), host name,
#                            `gateway` (the Docker host, for a proxy running on it),
#                            `*` (any peer), `none`
#   unset or empty           multi: `*`, as before;  single: `caddy`, the proxy in
#                            selfhosted/docker-compose.yml
#   self-hosted, any value   plus `mcp`, the MCP server of the `mcp` profile (T2392);
#                            only `none` turns that off too
_NAMES_TTL = 30.0          # a restarted proxy container may come back on a new address
_NAMES_KEPT = 300.0         # an answer older than its TTL by this much is not used
_names_lock = threading.Lock()
_names_asked = set()        # names being looked up again right now
_names = {}                # name -> (valid until, frozenset of addresses)


def _address(text):
    """An ip_address, with an IPv4 peer of a dual-stack socket as plain IPv4; None
    when the text is not an address."""
    try:
        ip = ipaddress.ip_address((text or "").strip())
    except ValueError:
        return None
    return getattr(ip, "ipv4_mapped", None) or ip


def _default_gateway():
    """This machine's default gateway: inside a container, the Docker host."""
    try:
        with open("/proc/net/route", encoding="ascii") as f:
            for row in f.readlines()[1:]:
                col = row.split()
                if col[1] == "00000000" and int(col[3], 16) & 2:
                    return {ipaddress.ip_address(int(col[2], 16).to_bytes(4, sys.byteorder))}
    except (OSError, ValueError, IndexError):
        pass   # silent-ok: no such file or no default route = no gateway to trust
    return set()


def _resolve(name):
    now = time.monotonic()
    with _names_lock:
        hit = _names.get(name)
        if hit and hit[0] <= now - _NAMES_KEPT:
            hit = None                  # nobody asked for long: look it up now
        if hit and hit[0] <= now and name not in _names_asked:
            _names_asked.add(name)      # answer with what is known, ask again beside the request
            threading.Thread(target=_ask_again, args=(name,), daemon=True, name="proxy-name").start()
    return hit[1] if hit else _look_up(name)


def _ask_again(name):
    try:
        _look_up(name)
    finally:
        with _names_lock:
            _names_asked.discard(name)


def _look_up(name):
    if name == "gateway":
        found = _default_gateway()
    else:
        try:
            found = {_address(i[4][0]) for i in socket.getaddrinfo(name, None)} - {None}
        except (OSError, UnicodeError):
            found = set()   # no such host, e.g. the `https` profile is off: nobody to trust
    with _names_lock:
        _names[name] = (time.monotonic() + _NAMES_TTL, frozenset(found))
        return _names[name][1]


def _proxy_entries():
    raw = (os.environ.get("EDABLO_TRUSTED_PROXIES") or "").strip().lower()
    if not raw:
        raw = "caddy" if is_self_hosted() else "*"
    given = [e.strip() for e in raw.split(",") if e.strip()]
    entries = [e for e in given if e != "none"]
    # T2392: the MCP server of the compose profile `mcp` calls the panel for every client
    # of every AI assistant, and passes their address on the way a proxy does. Without
    # believing it, all of them were ONE address here, so a stranger's ten invented tokens
    # locked out every MCP user (personal_tokens._throttled). Trusted by its service name
    # alone: nothing else in the compose network answers to `mcp`, and with the profile
    # off the name resolves to nothing, so nobody is trusted in its place. Added on top of
    # the operator's own list, which describes THEIR proxy and knows nothing of this hop.
    if is_self_hosted() and "none" not in given and "*" not in entries and "mcp" not in entries:
        entries.append("mcp")
    return entries


def _is_trusted(ip, entries):
    if ip is None:
        return False
    for e in entries:
        try:
            if ip in ipaddress.ip_network(e, strict=False):
                return True
        except ValueError:
            if ip in _resolve(e):
                return True
    return False


def drop_inner_hop(hops):
    """T2691: with EDABLO_TLS=external the panel's own proxy stands behind another one and
    adds THAT proxy's (private) address after the visitor's. That one entry is left out;
    what stands before it was written by the proxy in front."""
    if (os.environ.get("EDABLO_TLS") or "").strip().lower() == "external" and len(hops) > 1:
        ip = _address(hops[-1])
        if ip is not None and (ip.is_private or ip.is_loopback):
            return hops[:-1]
    return hops


def client_ip(request) -> str:
    """The caller's address: the socket's, or -- when the socket belongs to a trusted
    proxy -- the hop that proxy wrote, which is the LAST entry of X-Forwarded-For,
    never the first.

    This is the difference between a limiter and a decoration. Caddy's
    reverse_proxy APPENDS the peer address to whatever the client already sent,
    and the panel's blocks carry no `header_up X-Forwarded-For` to overwrite it
    (only the n8n block does -- one occurrence in the whole Caddyfile). So the
    header arrives as `<whatever the caller claimed>, <the real peer>`, and
    reading [0] reads the CLAIM: anyone could reset their own rate limit by
    inventing a new address per request, which is precisely the brake T1424
    exists to install. [-1] is the hop Caddy itself wrote, the only entry in
    that header that is not client input.

    With several trusted proxies in a row, the ones that are themselves on the list
    are skipped from the right: the first address nobody vouches for is the caller.

    The three inline copies this replaces (two in router_auth, one in
    router_public_form) all read [0]."""
    peer = (request.client.host if request.client else "") or ""
    parts = [p.strip() for p in (request.headers.get("x-forwarded-for") or "").split(",")
             if p.strip()]
    if not parts:
        return peer or "?"
    entries = _proxy_entries()
    if "*" not in entries and not _is_trusted(_address(peer), entries):
        return peer or "?"
    if is_self_hosted():
        parts = drop_inner_hop(parts)
    if "*" in entries:
        return parts[-1]
    for hop in reversed(parts):
        if not _is_trusted(_address(hop), entries):
            return hop
    return parts[0]


def address_group(address):
    """The key a caller's address is counted under. An IPv6 customer is handed a whole
    /64 and picks any address inside it, so the /64 is what gets counted. Logs keep the
    full address."""
    ip = _address(address)
    if ip is None or ip.version != 6:
        return address
    return str(ipaddress.ip_network((int(ip), 64), strict=False))


class AttemptGuard:
    """Failures per key in a sliding window; too many and the key is locked out.

    The lockout DOUBLES for a key that keeps tripping (60 s, 120 s, 240 s ... up
    to `max_lockout`), which is the "growing delay" the ticket asks for without
    ever holding a thread to deliver it: the delay is the client's to wait out,
    not ours to sleep through. After QUIET seconds with no failure and no lockout
    the doubling starts over.
    """

    QUIET = 3600.0

    def __init__(self, name, max_fails, window, lockout, max_lockout, max_keys=5000,
                 key_of=None):
        self.name = name
        self._key_of = key_of or (lambda key: key)
        self.max_fails = max_fails
        self.window = float(window)
        self.lockout = float(lockout)
        self.max_lockout = float(max_lockout)
        self.max_keys = max_keys
        self._lock = threading.Lock()
        self._keys = {}          # key -> {"fails": [ts], "until": ts, "strikes": n}
        self._running = {}       # key -> checks being made right now
        self._turn = threading.Condition()

    @contextlib.contextmanager
    def attempt(self, key, wait_s=15):
        """Around the check AND the fail() / passed() that follows it. Gives 0 when
        the caller may check, else the seconds to wait. No more checks of one key
        run at once than it has failures left; the others wait for their result."""
        k = self._key_of(key)
        end = time.monotonic() + wait_s
        with self._turn:
            while True:
                wait = self.retry_after(key)
                if wait:
                    break
                now = time.monotonic()
                with self._lock:
                    fails = (self._keys.get(k) or {}).get("fails", ())
                    left = self.max_fails - sum(1 for t in fails if now - t < self.window)
                if self._running.get(k, 0) < max(1, left):
                    self._running[k] = self._running.get(k, 0) + 1
                    break
                if now >= end:
                    wait = 1
                    break
                self._turn.wait(end - now)
        try:
            yield wait
        finally:
            if not wait:
                with self._turn:
                    self._running[k] -= 1
                    if not self._running[k]:
                        del self._running[k]
                    self._turn.notify_all()

    # ── the three calls a caller makes ──────────────────────────────────────
    def retry_after(self, key):
        """Seconds this key must still wait, or 0 when it may try. Cheap enough
        to sit in front of everything else on the request."""
        key = self._key_of(key)
        now = time.monotonic()
        with self._lock:
            rec = self._keys.get(key)
            if not rec:
                return 0
            left = rec["until"] - now
            return int(math.ceil(left)) if left > 0 else 0

    def fail(self, key):
        """One failed attempt. Returns the seconds of lockout this call caused,
        or 0 if the key is still inside its allowance."""
        key = self._key_of(key)
        now = time.monotonic()
        with self._lock:
            rec = self._keys.setdefault(key, {"fails": [], "until": 0.0, "strikes": 0})
            # Prune AFTER the key is in, and never the key itself: pruning first let
            # the next call evict this very key, so once the map was full of locked
            # keys a new key under attack lost its count on every attempt (T2403
            # review).
            self._prune(now, keep=key)
            if rec["strikes"] and now - max([rec["until"]] + rec["fails"][-1:]) >= self.QUIET:
                rec["strikes"] = 0
            rec["fails"] = [t for t in rec["fails"] if now - t < self.window] + [now]
            if len(rec["fails"]) < self.max_fails:
                return 0
            rec["strikes"] += 1
            # Each further lockout of the SAME key is twice as long as the last.
            wait = min(self.lockout * (2 ** (rec["strikes"] - 1)), self.max_lockout)
            rec["until"] = now + wait
            rec["fails"] = []        # the window starts again after the lockout
            return wait              # float: retry_after() is what rounds, for the header

    def passed(self, key):
        """A successful sign-in: forget this key entirely. Without this, a user
        who mistypes twice a day would eventually be locked out for being human."""
        with self._lock:
            self._keys.pop(self._key_of(key), None)

    # ── housekeeping ────────────────────────────────────────────────────────
    # Past this multiple of max_keys even locked keys are dropped (T2403).
    HARD_FACTOR = 10

    def _prune(self, now, keep=None):
        """Drop records that no longer say anything, and keep the map bounded.

        Called under the lock, from fail() only: reads must stay free of it, and
        a key nobody fails against is a key nobody is attacking. `keep` is the key
        failing right now: it is never dropped, or a full map would forget every
        new key under attack between two of its attempts.

        Locked keys survive the soft bound (max_keys) -- dropping those would hand
        an attacker a way to clear a lockout with a few fresh keys. They do NOT
        survive the hard bound (HARD_FACTOR x max_keys), or invented usernames would
        grow the map without end. Past it the lockouts that END SOONEST go first:
        the least protection is lost, and clearing one given lockout costs the
        attacker a whole hard bound of newer locked keys (each max_fails attempts,
        each also counted by the per-address guard) inside that lockout. The
        T2403 first version dropped the NEWEST keys instead, which kept old
        lockouts but let a flood switch the lockout off for every key attacked
        after it (review finding)."""
        if len(self._keys) <= self.max_keys:
            return
        dead = [k for k, r in self._keys.items()
                if k != keep and r["until"] <= now
                and not [t for t in r["fails"] if now - t < self.window]]
        for k in dead:
            self._keys.pop(k, None)
        # Warm keys (counting, not locked) have their own budget of max_keys,
        # oldest first. It does not shrink when locked keys pile up: otherwise a
        # map full of lockouts forgets a new target between two of its attempts.
        # Making a target forget its count still costs max_keys fresh keys
        # between two guesses -- the trade this map always made.
        warm = sorted((r["fails"][-1], k) for k, r in self._keys.items()
                      if k != keep and r["until"] <= now and r["fails"])
        cur = self._keys.get(keep)
        budget = self.max_keys - (1 if cur and cur["until"] <= now else 0)
        for _ts, k in warm[:max(0, len(warm) - budget)]:
            self._keys.pop(k, None)
        hard = self.max_keys * self.HARD_FACTOR
        if len(self._keys) > hard:
            locked = sorted((r["until"], k) for k, r in self._keys.items()
                            if k != keep and r["until"] > now)
            for _u, k in locked[:len(self._keys) - hard]:
                self._keys.pop(k, None)

    def snapshot(self):
        """(keys tracked, keys locked right now) -- for tests and diagnostics."""
        now = time.monotonic()
        with self._lock:
            return len(self._keys), sum(1 for r in self._keys.values() if r["until"] > now)


# ── the sign-in guards, shared by BOTH steps of the sign-in ─────────────────
# One pair of counters for the password step (router_auth.login) and the TOTP
# step (router_twofa.login_2fa), because they are one act. Counting them apart
# would leave the second step as an unmetered way to keep guessing -- moving the
# problem one floor down rather than fixing it, which the ticket calls out.
#
# The numbers come from the audit's own suggestion (10/min/ip, 5/min/account).
# The account limit is the tighter one because it is the one that stops guessing;
# the IP limit is looser because a household, an office or a phone network shares
# one address and honest people must not fall over it. Both start at a 60 s
# lockout, so a mistyped password costs a minute, not a support ticket.
SIGN_IN_IP = AttemptGuard("sign-in/ip", max_fails=10, window=60,
                          lockout=60, max_lockout=900, key_of=address_group)
SIGN_IN_ACCOUNT = AttemptGuard("sign-in/account", max_fails=5, window=60,
                               lockout=60, max_lockout=900)

# What every refused attempt says. It names no account and no reason beyond the
# limit itself: whether the address exists must not leak here any more than it
# does from "Invalid username or password". The account counter is kept for
# ANY username, existing or not, which is what keeps that true.
TOO_MANY = "Too many sign-in attempts. Try again in %d seconds."


# ── a browser that has signed in to the account before (T2691) ──────────────
# The account counter is shared by everybody who types that login. A browser that
# completed a sign-in carries a signed note and is counted on its own, with the same
# numbers, so what others type does not count against it.
_DEVICE_KEY = secrets.token_bytes(32)    # without FILE_TOKEN_KEY the notes end with a restart
DEVICE_COOKIE_PREFIX = "edablo_device_"
DEVICE_MAX_AGE = 365 * 24 * 3600


def _device_mac(*parts):
    base = (os.environ.get("FILE_TOKEN_KEY") or "").strip().encode("utf-8") or _DEVICE_KEY
    key = hmac.new(base, b"sign-in-device-v1", hashlib.sha256).digest()
    return hmac.new(key, "\x00".join(parts).encode("utf-8"), hashlib.sha256).hexdigest()


def device_cookie_name(tenant_id, login):
    return DEVICE_COOKIE_PREFIX + _device_mac("name", str(tenant_id), (login or "").strip().lower())[:16]


def known_device(request, tenant_id, login) -> str:
    """The id of this browser's note for the account, or "" when it has no valid one."""
    raw = (getattr(request, "cookies", None) or {}).get(device_cookie_name(tenant_id, login)) or ""
    try:
        device, until, mac = raw.split(".")
        if int(until) < time.time():
            return ""
    except ValueError:
        return ""   # deny-ok: no note = the shared count of the account
    want = _device_mac("note", str(tenant_id), (login or "").strip().lower(), device, until)
    return device if hmac.compare_digest(want.encode(), mac.encode("utf-8", "replace")) else ""


def new_device_note(request, tenant_id, login) -> str:
    device = known_device(request, tenant_id, login) or secrets.token_hex(12)
    until = str(int(time.time()) + DEVICE_MAX_AGE)
    return "%s.%s.%s" % (device, until, _device_mac(
        "note", str(tenant_id), (login or "").strip().lower(), device, until))


def checked_sign_in(guards, failed, check):
    """T2718: (seconds to wait, None) or (0, check()), `check` being tenant_login. `guards`
    = ((SIGN_IN_IP, address), (SIGN_IN_ACCOUNT, key)); a wrong password calls `failed`
    before the turn ends."""
    (ips, ip), (accounts, key) = guards
    with ips.attempt(ip) as ip_wait, accounts.attempt(key) as account_wait:
        if ip_wait or account_wait:
            return ip_wait or account_wait, None
        result = check()
        token, _tenant, must_reset, error = result
        if error == "deactivated" or (error not in ("unavailable", "totp_required")
                                      and not must_reset and (error or not token)):
            failed()
        return 0, result


def account_key(request, tenant_id, login) -> str:
    """Under which key SIGN_IN_ACCOUNT counts this request."""
    name = (login or "").lower()
    if len(name) > 254:   # longer than an address can be: kept as a digest of fixed size
        name = "sha256:" + hashlib.sha256(name.encode("utf-8", "replace")).hexdigest()
    key = "%s:%s" % (tenant_id, name)
    device = known_device(request, tenant_id, login)
    return "device:%s:%s" % (device, key) if device else key


def password_ok_guarded(key, verify):
    """T2412: a password check outside the sign-in form (the current password on
    PATCH /api/provision/password) is counted with the same numbers as sign-in, so a
    held session cannot guess faster there. T2691: on a count of its own -- the caller is
    signed in, and what is typed on the sign-in form does not count against them.
    429 while locked; True / False otherwise. `key` is "<tenant>:<login>"."""
    from fastapi import HTTPException
    key = "session:" + key
    with SIGN_IN_ACCOUNT.attempt(key) as wait:
        if wait:
            raise HTTPException(429, TOO_MANY % wait, headers={"Retry-After": str(wait)})
        if not verify():
            SIGN_IN_ACCOUNT.fail(key)
            return False
        SIGN_IN_ACCOUNT.passed(key)
        return True
