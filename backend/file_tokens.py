# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/file_tokens.py
# T137: short-lived signed file-access tokens -- the tenant gate on the file /
# thumbnail proxies. The Baserow media pool is GLOBAL (media/user_files/{name});
# before T137 the only isolation was the unguessability of `name` (sha256 of
# content) = authz-by-obscurity. A leaked `name` (cell payloads, automation
# event_payload, webhooks, audit log, copy-paste) meant a PERMANENT cross-tenant
# read. The token binds `name` to the requesting tenant:
#
#   sig = base64url( HMAC-SHA256( FILE_TOKEN_KEY, f"{name}|{tenant_id}|{exp}" ) )
#
# Minted ONLY on already-guarded row-serving paths (require_table_in_tenant +
# blocked_cols passed -> the user proved access to the record carrying the
# attachment). The proxies verify before any fetch/render/write. The token is
# only a GATE -- cache keys are unchanged, so Baserow-level dedup (two tenants
# holding the same bytes) still works: each tenant mints its own token.
#
# Key discipline (T53/T123 ENV-parity trap): FILE_TOKEN_KEY must live in the
# .env of ALL THREE trees (edablo-dev / edablo-serve-dev / edablo) and the
# service must be restarted after adding it. A missing key degrades to
# grace-mode (mint returns None, enforcement logs WARN and allows) so a deploy
# without the env update never bricks file serving. A self-hosted installation
# (EDABLO_MODE=single) does not start without the key: bootstrap.check_env (T2356).
#
# exp is QUANTIZED to quarter-TTL windows so repeated mints inside a window yield
# a byte-identical URL -> the browser cache keyed by full URL keeps working
# across row refetches. Tokens are therefore valid for 3/4 TTL .. TTL (45..60 min).
import base64
import hashlib
import hmac
import json
import os
import re
import threading
import time

_DEFAULT_TTL = 3600               # seconds; override with FILE_TOKEN_TTL. T2615 (the maintainer, 2026-12-25): was 24 h.
                                  # An open page asks for new links itself (frontend/src/state/fileLinks.js).


def _key() -> bytes | None:
    k = (os.environ.get("FILE_TOKEN_KEY") or "").strip()
    return k.encode("utf-8") if k else None


def _ttl() -> int:
    try:
        v = int(os.environ.get("FILE_TOKEN_TTL") or _DEFAULT_TTL)
        return v if v > 0 else _DEFAULT_TTL
    except (TypeError, ValueError):
        return _DEFAULT_TTL


def enforce_mode() -> bool:
    """True = hard enforcement (missing/invalid sig -> 403). False = grace
    (log WARN, allow). A missing FILE_TOKEN_KEY always forces grace.

    FILE_TOKEN_ENFORCE=1 / =0 in .env decides when it is set (+ restart, no
    deploy needed). When it is NOT set, every installation with a key ENFORCES:
    T2371 made that the default for a self-hosted one (it cannot boot without
    the key, bootstrap.check_env, T2356), and T2434 for our own multi-tenant
    platform too -- "any signed-in account reads any file by its name" is not a
    default to ship, and both LIVE and beta set =1 explicitly anyway (measured
    2026-12-17), so the change of default moves nothing that runs today.
    Grace stays reachable only by writing =0 on purpose."""
    if _key() is None:
        return False
    v = (os.environ.get("FILE_TOKEN_ENFORCE") or "").strip().lower()
    if v in ("0", "false", "no", "off"):
        return False
    return True


def _sig_for(name: str, tenant_id: str, exp: int, key: bytes) -> str:
    msg = f"{name}|{tenant_id}|{exp}".encode("utf-8")
    digest = hmac.new(key, msg, hashlib.sha256).digest()
    return base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")


def mint(name: str, tenant_id: str, ttl: int | None = None):
    """(sig, exp) for this name+tenant, or None when no key is configured or
    the inputs are unusable. exp = end of the FOURTH next quarter-TTL window,
    so the pair is stable inside a window (browser-cache friendly) and every
    token lives at least 3/4 TTL and at most TTL seconds."""
    key = _key()
    if key is None or not name or not tenant_id:
        return None
    window = max(1, (ttl or _ttl()) // 4)
    exp = (int(time.time()) // window + 4) * window
    return _sig_for(str(name), str(tenant_id), exp, key), exp


def verify(name: str, tenant_id: str, sig: str, exp) -> bool:
    """Constant-time signature check + expiry. False on ANY malformed input.
    Returns False when no key is configured (callers must consult
    enforce_mode() to decide grace vs hard)."""
    key = _key()
    if key is None or not name or not tenant_id or not sig:
        return False
    try:
        exp_i = int(exp)
    except (TypeError, ValueError):
        return False
    if exp_i <= int(time.time()):
        return False
    expected = _sig_for(str(name), str(tenant_id), exp_i, key)
    return hmac.compare_digest(expected, str(sig))


def cache_control(exp) -> str:
    """Cache-Control of a file answer: the browser keeps its copy as long as the link
    lives and no longer (T2615), so a link that ran out is not answered from the disk."""
    try:
        left = int(exp) - int(time.time())
    except (TypeError, ValueError):   # grace mode: no link at all
        left = _ttl()
    return "private, max-age=%d" % max(0, min(left, _ttl()))


# ── payload enrichment (S1) ──────────────────────────────────────
def _is_file_obj(d) -> bool:
    """A Baserow file object as it appears in cell payloads / lookups:
    {name, visible_name, mime_type, is_image, size, uploaded_at, ...}.
    The discriminator keys keep collaborator ({id,name,email}), link
    ({id,value}) and select ({value,color}) objects out."""
    return (
        isinstance(d, dict)
        and isinstance(d.get("name"), str)
        and ("visible_name" in d or "mime_type" in d or "is_image" in d)
    )


def enrich_files(obj, tenant_id: str, _memo=None):
    """Recursively walk a JSON-ish payload (rows list, row dict, REST echo)
    and stamp sig/exp onto every Baserow file object, minted for tenant_id.
    In-place mutation; returns obj for convenience. No-op without a key."""
    if _key() is None or not tenant_id:
        return obj
    if _memo is None:
        _memo = {}
    if isinstance(obj, list):
        for item in obj:
            enrich_files(item, tenant_id, _memo)
    elif isinstance(obj, dict):
        if _is_file_obj(obj):
            name = obj["name"]
            tok = _memo.get(name)
            if tok is None:
                tok = mint(name, tenant_id)
                _memo[name] = tok
            if tok:
                obj["sig"], obj["exp"] = tok[0], tok[1]
        else:
            for v in obj.values():
                if isinstance(v, (list, dict)):
                    enrich_files(v, tenant_id, _memo)
    return obj


def sig_query(name: str, tenant_id: str) -> str:
    """'&sig=...&exp=...' suffix for server-built /api/file URLs (avatars),
    or '' when minting is unavailable."""
    tok = mint(name, tenant_id)
    if not tok:
        return ""
    return f"&sig={tok[0]}&exp={tok[1]}"


# ── which config file names belong to a tenant (T2434) ───────────
# A page config is written by its designer, so a `fileName` in it is CLAIMED,
# not proven: before T2434 the GET below signed every name it found, and a
# designer of company A who typed company B's file name into a draft got a
# valid token for B's file (the Baserow media pool is global, T137). Row files
# do not have this problem -- they are signed on the row path, which proves
# access to the record. Config images have no record, so ownership is RECORDED:
#
#   panel.tenant_file_names (tenant_id, name)  -- the names a tenant may sign
#
# filled by (1) the upload endpoints, for the uploader's tenant (router_files);
# (2) operator seeds (scripts/demo_seed_kit.write_configs); (3) a ONE-TIME seed
# per tenant and data root from the configs as they stand at the first read
# after this shipped -- the images every tenant has today keep showing. The
# seed is one-time on purpose: re-reading configs later would let a designer
# promote any name by saving it first. For the same reason the seed reads only
# files last written BEFORE the cutoff (_seed_cutoff): a draft saved
# under this code -- e.g. by a designer who saves a foreign name and then reads
# the page, which is the first read that triggers the seed -- is never
# grandfathered (measured on beta 2026-12-17: without the cutoff that exact
# sequence signed the other company's file). copy2/copytree keep a snapshot's
# original mtime, so .history and versions/ carry the age of their content.
# The cutoff is FIXED: the first process of a serving tree that runs this code
# stores its start in SEEDS_TABLE (row tenant '*', data_root = the code tree),
# and every later process of that tree reads it back. A process-start cutoff
# would move with each restart, so a name saved today would be grandfathered
# after the next deploy (release review 2026-12-17). Per tree, because beta and
# LIVE share the database but not the moment this code reached them.
# Measured on LIVE 2026-12-17 before the change: 3 names in all configs, none
# foreign (the one shared name is demo-public, seeded from demo-ux).
NAMES_TABLE = "panel.tenant_file_names"
SEEDS_TABLE = "panel.tenant_file_name_seeds"
# The rule router_thumbnail / cad_derivative already apply to a media name.
VALID_NAME = re.compile(r"^[A-Za-z0-9_.-]{10,300}$")
# What the ledger itself takes (T2604): a stored name keeps the ending of the
# uploaded file, so it is one path segment without control characters, not a
# fixed character set (router_files._safe_media_name says the same).
LEDGER_NAME = re.compile(r"^(?!\.)[^/\\?#%\x00-\x1f\x7f]{10,300}\Z")
_ddl_done = False
_ddl_lock = threading.Lock()
_SEED_CUTOFF = time.time()   # this process's start: the cutoff only if it is the tree's FIRST
_CODE_TREE = os.path.realpath(os.path.join(os.path.dirname(__file__), ".."))


def _seed_cutoff(cur):
    """The tree's persisted cutoff (epoch), stored by its first process."""
    cur.execute(f"INSERT INTO {SEEDS_TABLE} (tenant_id, data_root, names, seeded_at) "
                "VALUES ('*', %s, 0, to_timestamp(%s)) ON CONFLICT DO NOTHING",
                (_CODE_TREE, _SEED_CUTOFF))
    cur.execute(f"SELECT extract(epoch FROM seeded_at) FROM {SEEDS_TABLE} "
                "WHERE tenant_id='*' AND data_root=%s", (_CODE_TREE,))
    return float(cur.fetchone()[0])


def _conn():
    from .pg import pg_connect
    return pg_connect(connect_timeout=6)


def _ensure(cur):
    global _ddl_done
    if _ddl_done:
        return
    with _ddl_lock:
        if _ddl_done:
            return
        cur.execute("CREATE SCHEMA IF NOT EXISTS panel")
        cur.execute(
            f"CREATE TABLE IF NOT EXISTS {NAMES_TABLE} ("
            "  tenant_id  TEXT        NOT NULL,"
            "  name       TEXT        NOT NULL,"
            "  source     TEXT        NOT NULL,"
            "  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),"
            "  PRIMARY KEY (tenant_id, name))")
        cur.execute(
            f"CREATE TABLE IF NOT EXISTS {SEEDS_TABLE} ("
            "  tenant_id  TEXT        NOT NULL,"
            "  data_root  TEXT        NOT NULL,"
            "  names      INTEGER     NOT NULL,"
            "  seeded_at  TIMESTAMPTZ NOT NULL DEFAULT now(),"
            "  PRIMARY KEY (tenant_id, data_root))")
        _seed_cutoff(cur)   # pin the tree's cutoff at the first use, see above
        _ddl_done = True


def pin_cutoff():
    """Make sure this tree's cutoff is stored. Called by a page save that carries
    a fileName, so a name saved under this code is always AFTER the cutoff.
    One DB round trip per process; a no-op afterwards."""
    if _ddl_done:
        return
    conn = _conn()
    try:
        with conn.cursor() as cur:
            _ensure(cur)
        conn.commit()
    finally:
        conn.close()


def config_file_names(obj, out=None):
    """Every string `fileName` anywhere in a config-shaped JSON value."""
    if out is None:
        out = set()
    if isinstance(obj, list):
        for it in obj:
            config_file_names(it, out)
    elif isinstance(obj, dict):
        fn = obj.get("fileName")
        if isinstance(fn, str) and fn:
            out.add(fn)
        for v in obj.values():
            if isinstance(v, (list, dict)):
                config_file_names(v, out)
    return out


def _scan_tenant_configs(tenant_id, cutoff=None):
    """fileNames in every JSON under the tenant's data root (draft, live,
    versions, .history -- restoring an old version must keep its image),
    counting only files last written before `cutoff` (None = all, operator)."""
    from . import tenant_paths as tp
    root = tp.tenant_data_root(tenant_id)
    names = set()
    for dp, _dn, fns in os.walk(root):
        for f in fns:
            if not f.endswith(".json"):
                continue
            fp = os.path.join(dp, f)
            try:
                if cutoff is not None and os.path.getmtime(fp) >= cutoff:
                    continue
                with open(fp, encoding="utf-8") as fh:
                    config_file_names(json.load(fh), names)
            except (OSError, ValueError):
                continue   # silent-ok: a broken file holds no name to keep
    return root, {n for n in names if VALID_NAME.match(n)}


def _insert(cur, tenant_id, names, source):
    for n in sorted(names):   # noqa: collation -- media ids
        cur.execute(f"INSERT INTO {NAMES_TABLE} (tenant_id, name, source) "
                    "VALUES (%s, %s, %s) ON CONFLICT DO NOTHING",
                    (tenant_id, n, source))


def register(tenant_id, names, source):
    """Record that `tenant_id` owns these media names (an upload, a seed)."""
    names = {n for n in (names or ()) if isinstance(n, str) and LEDGER_NAME.match(n)}
    if not tenant_id or not names:
        return
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            _ensure(cur)
            _insert(cur, str(tenant_id), names, source)
    finally:
        conn.close()


def register_config_names(tenant_id, source="operator"):
    """Operator path (seed scripts): own every name in the tenant's configs.
    NEVER call this from a request a designer can drive -- it is the step the
    one-time seed exists to keep away from them."""
    _root, names = _scan_tenant_configs(tenant_id)
    register(tenant_id, names, source)
    return len(names)


def _seed_once(cur, tenant_id):
    from . import tenant_paths as tp
    root = os.path.realpath(tp.tenant_data_root(tenant_id))
    cur.execute(f"SELECT 1 FROM {SEEDS_TABLE} WHERE tenant_id=%s AND data_root=%s",
                (tenant_id, root))
    if cur.fetchone():
        return
    cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))",
                ("file_tokens.seed:%s:%s" % (tenant_id, root),))
    cur.execute(f"SELECT 1 FROM {SEEDS_TABLE} WHERE tenant_id=%s AND data_root=%s",
                (tenant_id, root))
    if cur.fetchone():
        return
    _r, names = _scan_tenant_configs(tenant_id, cutoff=_seed_cutoff(cur))
    _insert(cur, tenant_id, names, "seed")
    cur.execute(f"INSERT INTO {SEEDS_TABLE} (tenant_id, data_root, names) "
                "VALUES (%s, %s, %s) ON CONFLICT DO NOTHING", (tenant_id, root, len(names)))
    print(f"[FILE-TOKEN] seeded {len(names)} config file name(s) for tenant={tenant_id} "
          f"root={root}", flush=True)


def owned_names(tenant_id, names):
    """The subset of `names` this tenant may have signed. Raises on a database
    failure -- the caller decides (the config GET then signs nothing)."""
    names = {n for n in (names or ()) if isinstance(n, str) and LEDGER_NAME.match(n)}
    if not tenant_id or not names:
        return set()
    tenant_id = str(tenant_id)
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            _ensure(cur)
            _seed_once(cur, tenant_id)
            cur.execute(f"SELECT name FROM {NAMES_TABLE} WHERE tenant_id=%s AND name = ANY(%s)",
                        (tenant_id, sorted(names)))   # noqa: collation -- media ids
            return {r[0] for r in cur.fetchall()}
    finally:
        conn.close()


# ── page-config images (T137 S3) ─────────────────────────────────
def enrich_config_images(obj, tenant_id: str, owned=None):
    """Page-config walk: a dict carrying a string `fileName` (Image widget,
    DisplayTabs preview) gets fileSig/fileExp minted for tenant_id -- ONLY when
    the tenant owns that name (T2434, see owned_names). A foreign or malformed
    name is left unsigned, so the file proxies refuse it under enforcement.
    `owned` = precomputed set (tests); None looks it up once for the whole
    config. GET-time only: strip_config_tokens() runs on save so tokens never
    persist into the config file."""
    if _key() is None or not tenant_id:
        return obj
    if owned is None:
        wanted = config_file_names(obj)
        if not wanted:
            return obj
        try:
            owned = owned_names(tenant_id, wanted)
        except Exception:   # noqa: BLE001 -- psycopg2/OS errors; signing nothing is the safe side
            from .observability.swallow import swallow
            swallow("file_tokens.enrich_config_images", tenant=tenant_id, names=len(wanted))
            owned = set()
        foreign = wanted - owned
        if foreign:
            print(f"[FILE-TOKEN] not signing {len(foreign)} config file name(s) the tenant "
                  f"does not own: tenant={tenant_id}", flush=True)
    _sign_owned(obj, tenant_id, owned)
    return obj


def _sign_owned(obj, tenant_id, owned):
    if isinstance(obj, list):
        for it in obj:
            _sign_owned(it, tenant_id, owned)
    elif isinstance(obj, dict):
        fn = obj.get("fileName")
        if isinstance(fn, str) and fn and fn in owned:
            tok = mint(fn, tenant_id)
            if tok:
                obj["fileSig"], obj["fileExp"] = tok[0], tok[1]
        for v in obj.values():
            if isinstance(v, (list, dict)):
                _sign_owned(v, tenant_id, owned)


def strip_config_tokens(obj):
    """Remove GET-minted fileSig/fileExp before persisting a page config."""
    if isinstance(obj, list):
        for it in obj:
            strip_config_tokens(it)
    elif isinstance(obj, dict):
        obj.pop("fileSig", None)
        obj.pop("fileExp", None)
        for v in obj.values():
            if isinstance(v, (list, dict)):
                strip_config_tokens(v)
    return obj
