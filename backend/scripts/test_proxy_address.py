#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2594: the address of a browser-set-up installation cannot be planted by a stranger.

Before anybody has shown the setup code, the only thing the server hears about its own
address is the Host header, which the caller writes. The attempts:

  1. THE RELAY: a stranger names his own server in the Host header, and that server passes
     our own proof on. Nothing is adopted, written into the proxy's configuration or told
     to the owner's open page -- over HTTP, over HTTPS, with a wrong code, and with a
     name; and no request makes the server call an address at all;
  2. the owner confirms the address with the code: the Host of that request, checked
     against a strict pattern; it is then settled;
  3. a reverse-DNS name is a hint, never adopted, and only when it points back;
  4. a saved state that confirm() did not write is not believed;
  5. the owner's domain is added only when it resolves to the server's IP;
  6. the configuration: read-only over HTTP and the proxy's own certificate on every host
     while no address is confirmed; a short-lived
     certificate for an IP with the proxy's own as the second choice; the shared part is
     cut from selfhosted/Caddyfile (so the two cannot drift); EDABLO_ADDRESS and
     EDABLO_TLS=external;
  7. which address the page is told: a trusted one first, the host name before the IP;
  8. the address in e-mails: EDABLO_ADDRESS wins over what an earlier start remembered.
Static, no Docker, no network.
"""
import json
import os
import ssl
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)
from backend import proxy_address as pa, setup_room as sr   # noqa: E402

fails = []


def check(name, cond, detail=""):
    print(("ok    " if cond else "FAIL  ") + name + ("" if cond else f"\n      {detail}"))
    if not cond:
        fails.append(name)


class Net:
    """A fake internet: DNS, reverse DNS, and which IP is really this server."""

    def __init__(self, me="93.184.216.5"):
        self.me, self.dns, self.ptr, self.calls, self.certs, self.t = me, {}, {}, [], {}, 0.0
        self.keeper, self.relays = None, set()

    def clock(self):
        return self.t

    def resolve(self, name):
        return self.dns.get(name, [])

    def reverse(self, ip):
        return self.ptr.get(ip, "")

    def fetch(self, url, verify=True, timeout=4.0):
        self.calls.append(url)
        scheme, rest = url.split("://", 1)
        host, _, path = rest.partition("/")
        host = host.strip("[]")
        if scheme == "http":
            if host != self.me and host not in self.relays:      # a relay asks us and passes it on
                return "<html>some other server</html>"
            n = path.split("n=")[1]
            return self.keeper.echo(n)
        if "n=" in path and set(path.split("n=")[1]) != {"0"}:   # the question whether an address leads here
            return self.keeper.echo(path.split("n=")[1]) if host == self.me else "<html>some other server</html>"
        cert = self.certs.get(host, "none")
        if cert == "none":
            raise OSError("refused")
        if cert == "own" and verify:
            raise ssl.SSLCertVerificationError("self-signed")
        return "x"


def keeper(net=None, env=None, proxy=True, d=None):
    net = net or Net()
    d = d or tempfile.mkdtemp(prefix="t2594-addr-")
    px = os.path.join(d, "proxy")
    os.makedirs(px, exist_ok=True)
    logs = []
    a = pa.Address(os.path.join(d, "state"), px if proxy else "", env=env or {}, resolve=net.resolve,
                   reverse=net.reverse, fetch=net.fetch, clock=net.clock, log=logs.append)
    net.keeper = a
    a._net, a._logs, a._dir = net, logs, d
    return a


def conf(a):
    with open(os.path.join(a.proxy_dir, "Caddyfile"), encoding="utf-8") as f:
        return f.read()


# ── helpers on text ──────────────────────────────────────────────────────────
for h, want in (("93.184.216.5", "93.184.216.5"), ("93.184.216.5:80", "93.184.216.5"), ("Example.COM:8080", "example.com"),
                ("[2001:db8::1]:443", "2001:db8::1"), ("a b", ""), ("x{y}", ""), ("x\ny", ""), ("x/y", ""), ("", "")):
    check(f"host_of({h!r})", pa.host_of(h) == want, pa.host_of(h))
for ip in ("10.0.0.5", "192.168.1.1", "127.0.0.1", "172.18.0.3", "169.254.1.1", "0.0.0.0", "224.0.0.1", "::1",
           "fe80::1", "fd00::1", "999.1.1.1", "1.2.3", "localhost"):
    check(f"clean_ip({ip!r}) is refused", pa.clean_ip(ip) == "", pa.clean_ip(ip))
check("a public IPv4 and IPv6 are accepted", pa.clean_ip("8.8.8.8") == "8.8.8.8"
      and pa.clean_ip("[2606:4700::1111]") == "2606:4700::1111")
for n in ("localhost", "a", "-a.com", "a..com", "a.com}", "a.com\n{", "a_b.com", "1.2.3.4", "a.b" + "c" * 70,
          "*.example.com", "exa mple.com", "example.com/x", "{$EDABLO}", "a.123"):
    check(f"clean_name({n!r}) is refused", pa.clean_name(n) == "", pa.clean_name(n))
check("ordinary names are accepted", pa.clean_name("Panel.Example.COM.") == "panel.example.com"
      and pa.clean_name("srv123456.hstgr.cloud") == "srv123456.hstgr.cloud")

# ── 6a: nothing confirmed ────────────────────────────────────────────────────
a = keeper()
a.write()
c = conf(a)
check("no address: plain HTTP passes GET/HEAD only", "\nhttp:// {" in c and "@read method GET HEAD" in c and "respond 405" in c)
check("... HTTPS answers on every host with the proxy's own certificate, and asks no authority for one",
      "https://localhost, https:// {\n\ttls internal\n" in c and "default_sni localhost" in c
      and "fallback_sni localhost" in c and "issuer" not in c and "on_demand" not in c, c[-500:])
check("the shared part comes from selfhosted/Caddyfile", pa.caddy_snippets() in c
      and "Strict-Transport-Security" in c and "Reconnecting" in c and "(mcp) {" in c)
with open(os.path.join(ROOT, "selfhosted", "Caddyfile"), encoding="utf-8") as f:
    src = f.read()
check("... all of it between the global options and the sites", pa.caddy_snippets().strip() in src
      and "{$EDABLO_DOMAIN}" not in c)
check("the log still hides the secrets in addresses", '"(/mcp|/api/webhooks)/[^/?]+"' in c)

# ── 1: the relay ─────────────────────────────────────────────────────────────
ME, EVIL = "93.184.216.5", "93.184.216.66"


def room(a):
    logs = []
    r = sr.Room(os.path.join(a._dir, "state"), validate=lambda f: {}, address=a, log=logs.append)
    r.open()
    r.code = next(m for m in logs if m.startswith("SETUP CODE: ")).split(": ")[1]
    return r


def ask(r, method, path, host, body=None, https=True, who="198.51.100.7"):
    h = {"host": host, "x-forwarded-for": who, "content-type": "application/json"}
    if https:
        h["x-forwarded-proto"] = "https"
    st, _, out = r.handle(method, path, h, json.dumps(body).encode() if body is not None else b"", "172.18.0.5")
    try:
        return st, json.loads(out)
    except ValueError:
        return st, out.decode()


a = keeper()
a.write()
net, r, before = a._net, room(a), conf(a)
net.relays = {EVIL, "93.184.216.77"}
net.dns["evil.example"] = [EVIL]
net.ptr[EVIL] = "evil.example"
net.certs[EVIL] = net.certs["evil.example"] = "ca"
check("(the relay works: the stranger's server gives our own proof back)", a._leads_here(EVIL))
net.calls.clear()
for host in (EVIL, EVIL + ":80", "evil.example", "93.184.216.77", ME, "10.0.0.5", "evil}\n:80 { respond `x` }", "", "x" * 300):
    for https in (False, True):
        for path in ("/", "/panel/", "/setup/app.js", "/api/setup/state", "/api/setup/echo?n=" + "a" * 32, "/api/health"):
            ask(r, "GET", path, host, https=https)
    st, _ = ask(r, "POST", "/api/setup/address", host, {"code": r.code}, https=False)
    check(f"confirming {host[:20]!r} over plain HTTP: 400, although the code is RIGHT", st == 400, st)
for i, body in enumerate(({}, {"code": ""}, {"code": "AAAA-AAAA-AAAA"}, {"code": None}, {"domain": "evil.example"})):
    for path in ("/api/setup/address", "/api/setup/domain"):
        st, _ = ask(r, "POST", path, EVIL, dict({"domain": "evil.example"}, **body), who=f"198.51.100.{20 + i}")
        check(f"{path} with {body}: 403", st == 403, st)
a.probe()
check("a stranger with a relay: nothing is adopted", a.hosts() == [] and a.unconfirmed, a.state)
check("... nothing is written into the proxy's configuration", conf(a) == before)
check("... nothing is saved for the next start", not os.path.exists(a.state_path))
check("... and the server called no address at all (nobody can use up a budget or aim it at others)",
      net.calls == [], net.calls)
st, state = ask(r, "GET", "/api/setup/state", ME, https=False)
check("the owner's page over plain HTTP is told no address", state["address"] == {}, state)
st, state = ask(r, "GET", "/api/setup/state", ME)
check("... over HTTPS: none either, only that the owner has to confirm one",
      state["address"] == {"url": "", "trust": "", "ip": "", "suggest": "", "confirm": True}, state)
with open(os.path.join(ROOT, "backend", "setup_page", "app.js"), encoding="utf-8") as f:
    js = f.read()
plain = js[js.index("function insecure(state)"):js.index("// ── HTTPS ─")]
check("the plain-HTTP part of the page goes to the host it was opened at, on a click",
      "'https://' + window.location.hostname" in plain and "outer = a.trust === 'external' && a.url;" in plain
      and "url = outer ? a.url : 'https://'" in plain and plain.count("a.url") == 2 and plain.count("go(") == 1 and "run: function () { go(" in plain, plain)
check("... and asks for no code there", "code" not in plain and "show('address')" not in plain)
st, out = ask(r, "POST", "/api/setup/create", ME, {"code": r.code, "company": "A"})
check("no account before the address is confirmed: 409", st == 409 and "address" in out["error"], (st, out))

# ── 2: the owner confirms ────────────────────────────────────────────────────
st, out = ask(r, "POST", "/api/setup/address", ME, {"code": r.code})
check("the owner, with the code: the address the page is open at is adopted", st == 200 and a.hosts() == [ME], (st, out))
check("... without the server having to reach itself at it", not any("echo" in u for u in net.calls), net.calls)
c = conf(a)
check("the IP gets a short-lived certificate, the proxy's own as second choice",
      f"https://{ME} {{" in c and "profile shortlived" in c
      and c.index("issuer acme") < c.index("issuer internal") and f"default_sni {ME}" in c, c[-500:])
check("the setup site on every host and the read-only :80 site are gone", "http://" not in c.replace("http://panel", "").split("(mcp) {")[1] and "https://localhost" not in c)
st, _ = ask(r, "POST", "/api/setup/address", EVIL, {"code": r.code})
check("a settled address is not replaced", a.hosts() == [ME] and EVIL not in conf(a), a.hosts())
st, _ = ask(r, "POST", "/api/setup/create", ME, {"code": r.code, "company": "A"})
check("... and the account can be created", st == 202, st)
again = keeper(d=a._dir)
check("a restart reads the address back", again.hosts() == [ME] and not again.unconfirmed)

for host in ("10.0.0.5", "192.168.1.10:80", "127.0.0.1", "localhost", "evil}\n:80 { respond `x` }", "a b c", "[::1]", "",
             "x" * 300, "172.18.0.2"):
    b = keeper()
    b.write()
    before = conf(b)
    ok, info = b.confirm(host)
    check(f"confirm({host[:20]!r}): refused, nothing written", not ok and "public address" in info["error"]
          and conf(b) == before and b.unconfirmed, info)

a = keeper()
a._net.dns["srv1.provider.example"] = ["10.0.0.1", ME]
a.confirm("srv1.provider.example")
check("a name the owner confirmed is served, before the server's IP; a private address behind it is not",
      a.hosts() == ["srv1.provider.example", ME] and "https://srv1.provider.example {" in conf(a)
      and f"default_sni {ME}" in conf(a), a.hosts())
check("... the name gets an ordinary certificate, not the short-lived profile",
      "profile shortlived" not in conf(a).split("https://srv1.provider.example {")[1].split("}")[0]
      and conf(a).count("profile shortlived") == 1)
a = keeper()
a._net.dns["panel.example.org"] = ["93.184.216.99"]
a.confirm("panel.example.org")
check("a name behind a content network: the name is served, the network's IP is not taken for the server's",
      a.hosts() == ["panel.example.org"], a.hosts())
ok, info = a.add_domain("b.example.org")
check("... and a further domain is refused, saying what to do", not ok and "EDABLO_ADDRESS" in info["error"], info)
a = keeper(Net(me="2606:4700::1111"))
a.confirm("[2606:4700::1111]")
check("an IPv6 address is written in brackets", "https://[2606:4700::1111] {" in conf(a), conf(a)[-300:])

# ── 3: reverse DNS ───────────────────────────────────────────────────────────
a = keeper()
a._net.ptr[ME] = "old-customer.example"
a._net.dns["old-customer.example"] = [ME]
a.confirm(ME)
check("a reverse-DNS name that points back is a hint, not an address: whoever owns it can move it",
      a.hosts() == [ME] and "old-customer.example" not in conf(a) and a.status()["suggest"] == "old-customer.example",
      (a.hosts(), a.status()))
check("... the page shows it as text and does not fill it in", "$('suggest-name').textContent" in js
      and "$('domain').value = " not in js)
for ptr, dns in (("liar.example", ["151.101.1.1"]), ("bad}name\n", [ME]), ("", [])):
    a = keeper()
    a._net.ptr[ME], a._net.dns[ptr] = ptr, dns
    a.confirm(ME)
    check(f"reverse DNS {ptr!r}: not even a hint", a.status()["suggest"] == "" and "bad}" not in conf(a))

# ── 4: the saved state ───────────────────────────────────────────────────────
a = keeper()
os.makedirs(os.path.dirname(a.state_path))
with open(a.state_path, "w") as f:
    json.dump({"ip": EVIL, "names": ["evil.example"], "suggest": "evil.example", "primary": "https://evil.example"}, f)
b = keeper(d=a._dir)
check("an address saved before confirming existed (learned from a request) is not believed",
      b.hosts() == [] and b.unconfirmed and b.public_url() == "", b.state)
with open(a.state_path, "w") as f:
    json.dump({"confirmed": True, "ip": "10.0.0.9", "names": ["ok.example.com", "bad}name", "x\n{"], "suggest": "{x}",
               "primary": "https://evil.example"}, f)
b = keeper(d=a._dir)
check("a damaged state file cannot put text into the configuration, or a foreign address into e-mails",
      b.hosts() == ["ok.example.com"] and b.state["suggest"] == "" and b.public_url() == "https://ok.example.com", b.state)

# ── 5: the owner's domain ────────────────────────────────────────────────────
a = keeper()
ok, info = a.add_domain("panel.example.org")
check("a domain before the server's address is confirmed: refused", not ok and "not known" in info["error"], info)
a.confirm("93.184.216.5")
for bad in ("", "localhost", "panel", "pa nel.example.org", "panel.example.org}", "10.0.0.1", "*.example.org"):
    ok, info = a.add_domain(bad)
    check(f"domain {bad!r}: refused as not a name", not ok and "not a domain" in info["error"], info)
ok, info = a.add_domain("panel.example.org")
check("a domain without a DNS record: refused, with what was found", not ok and "nowhere yet" in info["error"], info)
a._net.dns["panel.example.org"] = ["151.101.1.9"]
ok, info = a.add_domain("panel.example.org")
check("a domain that points elsewhere: refused, naming where", not ok and "151.101.1.9" in info["error"]
      and "panel.example.org" not in conf(a), info)
a._net.dns["panel.example.org"] = ["93.184.216.5"]
ok, info = a.add_domain("Panel.Example.org")
check("a domain that points here: added, first; not ready before its certificate",
      ok and info == {"url": "https://panel.example.org", "ready": False}
      and a.hosts() == ["panel.example.org", "93.184.216.5"], (info, a.hosts()))
check("... the IP stays served (the first address keeps working)", "https://93.184.216.5 {" in conf(a))
a._net.certs["panel.example.org"] = "ca"
ok, info = a.add_domain("panel.example.org")
check("asked again when the certificate works: ready, and it is the public address",
      ok and info["ready"] and a.public_url() == "https://panel.example.org" and a.hosts().count("panel.example.org") == 1)
for i in range(6):
    a._net.dns[f"n{i}.example.org"] = ["93.184.216.5"]
    last = a.add_domain(f"n{i}.example.org")
check("no more than five names", not last[0] and len(a.state["names"]) == pa.MAX_NAMES, a.state["names"])

# ── 6b: set by hand ──────────────────────────────────────────────────────────
a = keeper(env={"EDABLO_ADDRESS": "Panel.Example.com, 93.184.216.5, bad}name, localhost"})
a.write()
c = conf(a)
check("EDABLO_ADDRESS: the valid entries are served, the broken one is named in the log and left out",
      a.hosts() == ["panel.example.com", "93.184.216.5", "localhost"] and "bad}" not in c
      and any("not used" in m for m in a._logs), (a.hosts(), a._logs))
check("... localhost gets the proxy's own certificate without asking anybody",
      "https://localhost {\n\timport mcp\n\timport edablo\n}" in c)
a.confirm("8.8.8.8")
check("... there is nothing to confirm, and no other address is taken", a.hosts()[0] == "panel.example.com"
      and len(a.hosts()) == 3 and not a.unconfirmed and a.status()["confirm"] is False and a.add_domain("x.example.org")[0] is False)
a = keeper(env={"EDABLO_ADDRESS": "panel.example.com", "EDABLO_TLS": "external"})
a.write()
c = conf(a)
check("EDABLO_TLS=external: plain HTTP for the proxy in front, whose HTTPS mark is believed",
      "\n:80 {\n\timport mcp\n\timport edablo\n}" in c and "trusted_proxies static private_ranges" in c
      and "https://" not in c.split("(mcp) {")[1].split("}\n")[-1] and "issuer" not in c, c[-300:])
check("... the page is told the address without a check from inside",
      a.status()["url"] == "https://panel.example.com" and a.status()["trust"] == "external")
a = keeper(env={"EDABLO_TLS": "passthrough"})
a.write()
c = conf(a)
check("EDABLO_TLS=passthrough: the setup page as without a proxy in front, and the PROXY header is read on 443",
      a.unconfirmed and "https://localhost, https:// {\n\ttls internal" in c and "servers :443 {" in c
      and "proxy_protocol {" in c and "default_sni localhost" in c, c[:600])
check("... from addresses on this server only: a visitor cannot write his own", "0.0.0.0/0" not in c and "::/0" not in c
      and f"allow {pa._NEAR}\n" in c)
a._net.dns["panel.example.com"] = [ME]
a.confirm("panel.example.com")
c = conf(a)
check("... a name is confirmed and the server's IP learned over HTTPS (the proxy in front only redirects HTTP)",
      a.state["ip"] == ME and not any(u.startswith("http://") for u in a._net.calls), (a.state, a._net.calls))
check("... no certificate is asked for over port 80, which is not ours", c.count("disable_http_challenge") == 2
      and "profile shortlived\n\t\t\tdisable_http_challenge" in c and "issuer internal" in c, c[-700:])
check("... the page is still told an address only when it answers", a.status()["trust"] == "pending")
a = keeper()
a.write()
a.confirm(ME)
check("... and without the variable nothing of it is written", "proxy_protocol" not in conf(a) and "disable_http" not in conf(a))
a = keeper(proxy=False)
a.confirm("93.184.216.5")
check("without a proxy of its own nothing is written or confirmed", not a.unconfirmed and a.write() is False and a.hosts() == [])

# ── 7: where the page is sent ────────────────────────────────────────────────
a = keeper()
a._net.dns["srv1.provider.example"] = ["93.184.216.5"]
a.confirm("srv1.provider.example")
a.probe()
check("no certificate yet: pending", a.status()["trust"] == "pending")
a._net.certs["93.184.216.5"] = "ca"
a.probe()
check("the IP is trusted first: the page waits for the host name", a.status()["trust"] == "pending")
a._net.t += pa.HEAD_START_S + 1
check("... and takes the IP after the head start", a.status()["url"] == "https://93.184.216.5"
      and a.status()["trust"] == "trusted")
a._net.certs["srv1.provider.example"] = "ca"
a.probe()
check("the host name, once trusted, is preferred", a.status()["url"] == "https://srv1.provider.example")
check("settle() makes it the public address", a.settle() == "https://srv1.provider.example"
      and a.public_url() == "https://srv1.provider.example")
a = keeper()
a.confirm("93.184.216.5")
a._net.certs["93.184.216.5"] = "own"
a.probe()
check("only the proxy's own certificate: not offered at once", a.status()["trust"] == "pending")
a._net.t += pa.UNTRUSTED_AFTER_S + 1
s = a.status()
check("... offered after 90 s, marked untrusted (the page explains the warning)",
      s["url"] == "https://93.184.216.5" and s["trust"] == "untrusted", s)
a._net.certs["93.184.216.5"] = "ca"
a.probe()
check("a certificate that arrives later wins", a.status()["trust"] == "trusted")
check("status carries nothing but url, trust, ip, suggest, confirm",
      set(a.status()) == {"url", "trust", "ip", "suggest", "confirm"})

# ── 8: the address in e-mails ────────────────────────────────────────────────
a = keeper()
a.confirm(ME)
a._net.certs[ME] = "ca"
check("set up on the IP: links carry the IP", a.settle() == f"https://{ME}" and keeper(d=a._dir).public_url() == f"https://{ME}")
b = keeper(a._net, env={"EDABLO_ADDRESS": "panel.example.org"}, d=a._dir)
check("then EDABLO_ADDRESS is a domain and the panel restarts: links carry the domain",
      b.public_url() == "https://panel.example.org", b.public_url())
check("... also when the domain's certificate is not there yet and settle() runs again",
      b.settle() == "https://panel.example.org" and keeper(env={"EDABLO_ADDRESS": "panel.example.org"}, d=a._dir).public_url()
      == "https://panel.example.org")
check("... and without the variable the installation is back at the address it was set up on",
      keeper(d=a._dir).public_url() == f"https://{ME}")

print()
if fails:
    print(f"{len(fails)} FAILED: " + "; ".join(fails))
    sys.exit(1)
print("all passed")
