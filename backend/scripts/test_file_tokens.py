#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# T137 S0 regression: mint/verify of signed file-access tokens.
# Headless: injects a test key via env BEFORE importing the module; no PG,
# no Baserow. Auto-discovered by edablo-build-ok (backend/scripts/test_*.py).
import os
import sys
import time

os.environ["FILE_TOKEN_KEY"] = "t137-test-key-not-a-secret"
os.environ.pop("FILE_TOKEN_ENFORCE", None)

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from backend import file_tokens as ft  # noqa: E402

FAILS = []


def check(label, cond):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        FAILS.append(label)


NAME = "a1b2c3d4e5f6a1b2c3d4e5f6a1b2c3d4e5f6.pdf"

# valid
tok = ft.mint(NAME, "northwind")
check("mint returns (sig, exp)", isinstance(tok, tuple) and len(tok) == 2)
sig, exp = tok
check("valid token verifies", ft.verify(NAME, "northwind", sig, exp))

# T2615: a link lives 45 to 60 minutes, whatever the moment it was made; then it is refused
ttl = 3600
now = int(time.time())
check("exp within [3/4 TTL, TTL]", now + ttl * 3 // 4 - 5 <= exp <= now + ttl + 5)
_clock = time.time
lives = []
try:
    for start in range(1_790_000_000, 1_790_000_000 + 3600, 97):
        ft.time.time = lambda: start
        s_, e_ = ft.mint(NAME, "northwind")
        ft.time.time = lambda: start + 44 * 60
        early = ft.verify(NAME, "northwind", s_, e_)
        ft.time.time = lambda: start + 3600
        lives.append((early, ft.verify(NAME, "northwind", s_, e_)))
        cc = ft.cache_control(e_)
finally:
    ft.time.time = _clock
check("moved clock: opens after 44 minutes, refused after 60", set(lives) == {(True, False)})
check("moved clock: the browser keeps no copy of a dead link", cc == "private, max-age=0")
check("the browser keeps a copy as long as the link lives", 0 < int(ft.cache_control(exp).split("=")[1]) <= 3600)
check("a link without exp (grace mode) is cached for one life", ft.cache_control("") == "private, max-age=3600")

# window-stable: immediate re-mint yields the identical pair (browser cache)
tok2 = ft.mint(NAME, "northwind")
check("re-mint inside window is stable", tok2 == tok)

# expired
old_exp = now - 10
old_sig = ft._sig_for(NAME, "northwind", old_exp, ft._key())
check("expired token rejected", not ft.verify(NAME, "northwind", old_sig, old_exp))

# tampered name
check("tampered name rejected", not ft.verify(NAME[:-1] + "x", "northwind", sig, exp))

# wrong tenant
check("wrong tenant rejected", not ft.verify(NAME, "customer1", sig, exp))

# tampered exp
check("tampered exp rejected", not ft.verify(NAME, "northwind", sig, exp + 1))

# malformed inputs
check("garbage sig rejected", not ft.verify(NAME, "northwind", "!!!", exp))
check("non-int exp rejected", not ft.verify(NAME, "northwind", sig, "soon"))
check("empty name rejected", not ft.verify("", "northwind", sig, exp))

# enrichment: file objects get sig/exp; collaborator/link/select objects do not
rows = [{
    "Id": 1,
    "Zalacznik": [{"name": NAME, "visible_name": "oferta.pdf", "mime_type": "application/pdf"}],
    "Osoby": [{"id": 5, "name": "Jan Kowalski", "email": "jan@example.com"}],
    "Projekt": [{"id": 9, "value": "P-001"}],
    "Status": [{"value": "open", "color": "green"}],
}]
ft.enrich_files(rows, "northwind")
f0 = rows[0]["Zalacznik"][0]
check("file object enriched", f0.get("sig") == sig and f0.get("exp") == exp)
check("collaborator untouched", "sig" not in rows[0]["Osoby"][0])
check("link untouched", "sig" not in rows[0]["Projekt"][0])
check("select untouched", "sig" not in rows[0]["Status"][0])

# sig_query helper
qs = ft.sig_query(NAME, "northwind")
check("sig_query format", qs.startswith("&sig=") and "&exp=" in qs)

# page-config image enrichment + strip (S3)
cfg = {"widgets": [{"type": "image", "config": {"srcMode": "upload", "fileName": NAME, "mimeType": "image/png"}},
                   {"type": "text", "config": {"text": "hello"}}]}
_OWNED = {"northwind": {NAME}}
_real_owned = ft.owned_names
ft.owned_names = lambda t, names: set(names) & _OWNED.get(t, set())   # no PG here
ft.enrich_config_images(cfg, "northwind")
img = cfg["widgets"][0]["config"]
check("config image enriched", img.get("fileSig") == sig and img.get("fileExp") == exp)
check("non-image config untouched", "fileSig" not in cfg["widgets"][1]["config"])
ft.strip_config_tokens(cfg)
check("strip removes config tokens", "fileSig" not in img and "fileExp" not in img)
check("fileName survives strip", img.get("fileName") == NAME)

# T2434: the config GET signs ONLY names the tenant owns -- a designer of
# customer1 who saves northwind's file name into a draft gets no token for it.
FOREIGN = {"widgets": [{"type": "image", "config": {"srcMode": "upload", "fileName": NAME}},
                       {"type": "tabs", "tabs": [{"preview": {"fileName": NAME}}]}]}
ft.enrich_config_images(FOREIGN, "customer1")
check("foreign name NOT signed (widget)", "fileSig" not in FOREIGN["widgets"][0]["config"])
check("foreign name NOT signed (nested)", "fileSig" not in FOREIGN["widgets"][1]["tabs"][0]["preview"])
MIX = {"a": {"fileName": NAME}, "b": {"fileName": "../../etc/passwd"}, "c": {"fileName": "zz" * 10 + ".png"}}
ft.enrich_config_images(MIX, "northwind")
check("owned name signed in a mixed config", "fileSig" in MIX["a"])
check("path-shaped name never signed", "fileSig" not in MIX["b"])
check("unowned well-formed name not signed", "fileSig" not in MIX["c"])
def _boom(t, names):
    raise RuntimeError("db down")
ft.owned_names = _boom
DOWN = {"fileName": NAME}
ft.enrich_config_images(DOWN, "northwind")
check("ledger unreachable -> sign nothing (fail closed)", "fileSig" not in DOWN)
ft.owned_names = _real_owned
check("config_file_names finds every fileName", ft.config_file_names(MIX) == {NAME, "../../etc/passwd", "zz" * 10 + ".png"})
check("VALID_NAME refuses a path", not ft.VALID_NAME.match("../x/abcdefghij.png"))
# T2434: the one-time seed must not grandfather a file written after the
# process started (save-then-read would otherwise promote a foreign name).
import json as _json, tempfile as _tf
from backend import tenant_paths as _tp
_tmp = _tf.mkdtemp()
_old_root = _tp.tenant_data_root
_tp.tenant_data_root = lambda t: _tmp
OLDN, NEWN = "o" * 12 + ".png", "n" * 12 + ".png"
for fn, nm, age in (("old.json", OLDN, -3600), ("new.json", NEWN, +5)):
    fp = os.path.join(_tmp, fn)
    _json.dump({"w": {"fileName": nm}}, open(fp, "w"))
    os.utime(fp, (ft._SEED_CUTOFF + age, ft._SEED_CUTOFF + age))
_r, got = ft._scan_tenant_configs("t", cutoff=ft._SEED_CUTOFF)
check("seed keeps a file older than process start", OLDN in got)
check("seed skips a file saved after process start", NEWN not in got)
check("operator scan (no cutoff) sees both", ft._scan_tenant_configs("t")[1] == {OLDN, NEWN})
_tp.tenant_data_root = _old_root


# T2434 (release review): the cutoff is stored by the tree's FIRST process; a
# restart must not move it, or a name saved today is grandfathered next deploy.
class _Cur:
    rows = {}
    def execute(self, sql, args=()):
        self._last = None
        if sql.startswith("INSERT"):
            self.rows.setdefault(args[0], args[1])
        elif sql.startswith("SELECT extract"):
            self._last = (self.rows[args[0]],)
    def fetchone(self):
        return self._last
_c, _keep = _Cur(), ft._SEED_CUTOFF
first = ft._seed_cutoff(_c)
ft._SEED_CUTOFF = _keep + 86400          # the next deploy's process starts a day later
check("restart: the stored cutoff stays the first process's", ft._seed_cutoff(_c) == first == _keep)
ft._SEED_CUTOFF = _keep
check("owned_names ignores malformed names without a DB call", _real_owned("northwind", {"../a"}) == set())

# T2434 (release review): a malformed name the STORED page already carries does
# not block the save -- only a new one does (router_pageconfig._stored_file_names).
from backend import router_pageconfig as _rp
_pdir = _tf.mkdtemp()
_old_dir = _rp.page_configs_dir
_rp.page_configs_dir = lambda t, ns: os.path.join(_pdir, ns)
os.makedirs(os.path.join(_pdir, _rp.NS_DRAFT))
_json.dump({"w": {"fileName": "old bad name.png"}},
           open(os.path.join(_pdir, _rp.NS_DRAFT, "x_pg.json"), "w"))
_stored = _rp._stored_file_names("x_pg", "t")
check("stored malformed name is known to the save check", "old bad name.png" in _stored)
check("a new malformed name is not", "../../etc/passwd" not in _stored)
check("no file -> nothing stored", _rp._stored_file_names("x_none", "t") == set())
_rp.page_configs_dir = _old_dir

# grace behaviour without a key
_saved = os.environ.pop("FILE_TOKEN_KEY")
check("no key -> mint None", ft.mint(NAME, "northwind") is None)
check("no key -> verify False", not ft.verify(NAME, "northwind", sig, exp))
check("no key -> enforce off", not ft.enforce_mode())
check("no key -> sig_query empty", ft.sig_query(NAME, "northwind") == "")
os.environ["FILE_TOKEN_KEY"] = _saved

# enforce toggle
os.environ["FILE_TOKEN_ENFORCE"] = "1"
check("enforce on with key+flag", ft.enforce_mode())
os.environ.pop("FILE_TOKEN_ENFORCE", None)
check("T2434: unset with a key -> ENFORCED", ft.enforce_mode())
os.environ["FILE_TOKEN_ENFORCE"] = "0"
check("explicit 0 -> grace", not ft.enforce_mode())
os.environ.pop("FILE_TOKEN_ENFORCE", None)

if FAILS:
    print(f"{len(FAILS)} FAILED")
    sys.exit(1)
print("ALL PASS")
