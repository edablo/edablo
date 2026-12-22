# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/tenant_paths.py — per-tenant config path resolver (E5 Slice 2, D4=A)
# EVERY tenant (northwind included, T54/T58-S3) stores its config under the data
# volume, OUTSIDE the repo: <data_root>/<tenant_id>/...  data_root defaults to a
# sibling of the project root ("{root}-data") so DEV (edablo-serve-dev ->
# edablo-serve-dev-data) and LIVE (edablo -> edablo-data) stay isolated,
# mirroring the checkout separation; publish copies DEV data_root -> LIVE.
# Override via env PANEL_DATA_DIR. Single source of truth for tenant config paths.
#
# An empty / unknown tenant id resolves to DEFAULT_TENANT (northwind) — the sensible
# routing default for hosts that don't map to a registry subdomain (apex / www /
# the DEV host). That default is pure id-normalisation: it no longer couples to
# any storage special-case (T54-S3 removed the in-repo northwind branch).

import os
import re
import time

_BACKEND      = os.path.dirname(os.path.abspath(__file__))
_PROJECT_ROOT = os.path.dirname(_BACKEND)
DATA_ROOT     = os.environ.get("PANEL_DATA_DIR") or (_PROJECT_ROOT + "-data")


def _compute_live_data_root():
    """The LIVE data root, used by the BETA build to mirror LIVE's per-tenant
    config (T84-S5). Primary source: env PANEL_LIVE_DATA_DIR (explicit, set on the
    DEV service). Fallback: derive it from this tree's DATA_ROOT by mapping the
    dev-serving suffix to the live one (edablo-serve-dev-data -> edablo-data) — used
    only if the derived dir actually exists and differs, so it never silently
    points at a wrong/missing path. None when neither yields a usable root (then
    the beta override simply never activates — safe no-op). Only ever consulted on
    the DEV build; on LIVE the beta middleware never fires."""
    env = (os.environ.get("PANEL_LIVE_DATA_DIR") or "").strip()
    if env:
        return env
    derived = DATA_ROOT.replace("-serve-dev-data", "-data")
    if derived != DATA_ROOT and os.path.isdir(derived):
        return derived
    return None


LIVE_DATA_ROOT = _compute_live_data_root()


def _active_data_root():
    """Per-tenant config root for THIS request: the LIVE override when a beta
    request set one (T84-S5), else this tree's own DATA_ROOT. The override is set
    by the beta middleware (main.py) only on the DEV build serving a real tenant
    host, so live requests and the dev sandbox host are unaffected (override None
    -> DATA_ROOT, zero overhead)."""
    try:
        from .channel_ctx import get_data_root_override
        return get_data_root_override() or DATA_ROOT
    except ImportError:   # T1300: only the lazy import can fail here (cycle at call time)
        return DATA_ROOT

# Tenant id used when the host/session yields none (apex/www/DEV host fallback).
# A file-path fallback, not a storage privilege.
DEFAULT_TENANT = (os.environ.get("EDABLO_DEFAULT_TENANT") or "main").strip().lower()
_SAFE_RE = re.compile(r"[^a-z0-9_-]")


def _safe_tenant(tenant_id):
    """Lowercase, strip anything but [a-z0-9_-] (no separators / path traversal)."""
    return _SAFE_RE.sub("", (tenant_id or "").lower())


# A workspace id as the registry stores it. A leading "_" or "." is a service
# folder or file of the data root (_runtime, _backups, .sessions.json).
_TENANT_ID_RE = re.compile(r"[a-z0-9][a-z0-9_-]*")


def is_tenant_id(value):
    """True iff `value` already IS a workspace id, with nothing to strip."""
    return bool(_TENANT_ID_RE.fullmatch(str(value or "").lower()))


_REGISTRY_PAUSE = 30.0      # seconds
_registry_retry_at = 0.0


def _is_registered(tenant_id):
    """Is there a registry row (suspended ones count)? A registry that does not
    answer is a "no" -- the caller then creates nothing -- and is left alone for
    a moment: a path helper runs many times per request and must not wait for a
    database that is down each time."""
    global _registry_retry_at
    if time.monotonic() < _registry_retry_at:
        return False
    try:
        from .tenant_manager import _load_tenants
        known = _load_tenants()          # {} = empty or unreadable
    except Exception as e:   # noqa: BLE001 -- no database, or a script without one
        from .observability.swallow import swallow
        swallow("tenant_paths.is_registered", reason=type(e).__name__)
        known = {}
    if not known:
        _registry_retry_at = time.monotonic() + _REGISTRY_PAUSE
    return tenant_id in known


def _ensure_dir(d, tenant_id):
    """Create a folder of a workspace on demand -- ONLY of a workspace (T2466).

    Asking for a path used to create it for any string, after _safe_tenant had
    stripped what did not fit: a check that listed the data root turned
    ".sessions.json" into a workspace "sessionsjson" on the production volume.
    Now the id must be exact, and its root must exist or the registry must know
    it. Otherwise the path comes back without a folder behind it. A NEW workspace
    is made by its first write (write_json_atomic), never by a read."""
    if tenant_id and not is_tenant_id(tenant_id):
        return d
    tid = _resolve_tenant(tenant_id)
    if os.path.isdir(os.path.join(_active_data_root(), tid)) or _is_registered(tid):
        try:
            os.makedirs(d, exist_ok=True)
        except FileExistsError:
            # T2498: makedirs asks "is it a folder?" after mkdir said "exists", and a Publish
            # may swap the folder between the two. A second look settles it; a FILE in that
            # place still raises.
            os.makedirs(d, exist_ok=True)
    return d


def tenant_dirs_on_disk(root=None):
    """Names of the workspace folders under a data root, sorted. The one way to
    walk a data root: no session files, logs, service or backup folders, and it
    writes nothing. [] when the root does not exist."""
    root = root or DATA_ROOT
    try:
        with os.scandir(root) as it:
            return sorted(e.name for e in it
                          if e.name == e.name.lower() and is_tenant_id(e.name) and e.is_dir())
    except FileNotFoundError:
        return []


def _resolve_tenant(tenant_id):
    """Normalise an id; empty/unknown -> DEFAULT_TENANT (northwind). Pure id math —
    no storage-layout coupling (T54-S3)."""
    return _safe_tenant(tenant_id) or DEFAULT_TENANT


def tenant_data_root(tenant_id):
    """Filesystem root holding a tenant's config dirs, under the data volume
    outside the repo. EVERY tenant incl. Northwind (T54/T58-S3 — the in-repo northwind
    branch is gone). Empty/unknown id -> DEFAULT_TENANT (northwind). T84-S5: on a beta
    request the active root is the LIVE data root (see _active_data_root), so beta
    mirrors LIVE's per-tenant config; otherwise this tree's own DATA_ROOT."""
    return os.path.join(_active_data_root(), _resolve_tenant(tenant_id))


def interface_publish_meta_path(tenant_id):
    """Path to the per-tenant interface-publish marker (.publish_meta.json) under
    the tenant's data root, OUTSIDE the draft/live namespaced dirs (so the atomic
    draft->live swap never touches it). Holds {epoch, forced}: written by
    /api/interface/publish, read by /api/health so the tenant's OWN live clients
    detect a republish (epoch bump) and whether it was a forced refresh. Per-tenant
    by construction -- one tenant's publish never pings another tenant's clients."""
    return os.path.join(tenant_data_root(tenant_id), ".publish_meta.json")


def interface_versions_dir(tenant_id):
    """Per-tenant dir holding interface-publish version snapshots (T59): each
    <version_id>/ is a frozen, immutable copy of the LIVE namespace at publish
    time, plus index.json (the newest-first order source). Flat under the
    tenant's data root, OUTSIDE the draft/live namespaced dirs (like
    .publish_meta.json) so the atomic draft->live swap never touches version
    history. Append-only -- rollback writes a NEW version, never mutates a
    snapshot."""
    d = os.path.join(tenant_data_root(tenant_id), "versions")
    return _ensure_dir(d, tenant_id)


# -- T58: interface config draft/live namespace (per tenant, in-production) ----
# Interface config (page_configs, sidebar_config, record_layouts, record_forms,
# record_miniatures) splits into two namespaces per tenant: draft (owner edits)
# and live (end-users read), side by side IN PRODUCTION. Reads default to live
# (end-user-safe); the few write sites pass NS_DRAFT explicitly. As of T58-S3
# this applies to EVERY tenant including Northwind — there is no longer a flat/inert
# exception. NOT namespaced (deliberately out of T58 scope, flat for all tenants):
# field_meta, conditional_rollups, raw_views, tenant_settings, avatars.
NS_DRAFT = "draft"
NS_LIVE  = "live"


def _uses_namespace(tenant_id):
    """All tenants use the draft/live namespace (T58-S3: Northwind migrated, so the
    former Northwind flat exception is gone). Kept as the single chokepoint should a
    non-namespaced tenant ever be reintroduced."""
    return True


def _interface_dir(tenant_id, subdir, namespace=NS_LIVE):
    """Resolve a draft/live-namespaced interface-config dir:
    <root>/<draft|live>/<subdir>. An unknown namespace falls back to live
    (fail-safe: never silently serve draft)."""
    root = tenant_data_root(tenant_id)
    if _uses_namespace(tenant_id):
        ns = namespace if namespace in (NS_DRAFT, NS_LIVE) else NS_LIVE
        root = os.path.join(root, ns)
    d = os.path.join(root, subdir)
    return _ensure_dir(d, tenant_id)


def page_configs_dir(tenant_id, namespace=NS_LIVE):
    return _interface_dir(tenant_id, "page_configs", namespace)


def sidebar_config_dir(tenant_id, namespace=NS_LIVE):
    return _interface_dir(tenant_id, "sidebar_config", namespace)


def record_layouts_dir(tenant_id, namespace=NS_LIVE):
    """Per-tenant dir for record-detail layouts (E1): every tenant -> data
    volume, draft/live-namespaced (T58; Northwind included since T58-S3)."""
    return _interface_dir(tenant_id, "record_layouts", namespace)


def record_forms_dir(tenant_id, namespace=NS_LIVE):
    """Per-tenant dir for record create-forms (F8 Slice B/F9): every tenant ->
    data volume, draft/live-namespaced (T58; Northwind included since T58-S3)."""
    return _interface_dir(tenant_id, "record_forms", namespace)


# Canonical set of draft/live-namespaced interface-config subdirs (T58). Single
# source of truth: each of the five named *_dir() resolvers above covers one of
# these, and interface-publish (T58-S1) iterates this tuple to promote the whole
# set draft -> live. Extending the namespaced surface = add a resolver + one
# entry here. Deliberately excludes the flat sidecars listed in the NS note
# above (field_meta, conditional_rollups, raw_views, tenant_settings, avatars).
def manual_orders_dir(tenant_id, namespace=NS_LIVE):
    """Per-tenant dir for T195 manual-row-order registries
    (manual_orders/{tableId}.json): draft/live-namespaced like record_layouts.
    The order VALUES live in a Baserow field; this only stores the registry."""
    return _interface_dir(tenant_id, "manual_orders", namespace)


NAMESPACED_SUBDIRS = ("page_configs", "sidebar_config", "record_layouts", "record_forms", "record_miniatures", "manual_orders")

# Built-in pages: page-config filenames that are REACHABLE but deliberately have
# no sidebar nav entry of their own. `home` is what pathToPageId yields for "/"
# and `default` ships with a freshly provisioned tenant. They live here, in the
# lowest module both readers already import, because two very different callers
# need the same list and a hand copy would drift: interface_versions labels them
# in the version diff, and dependencies.sidebar_page_map must NOT mistake them
# for orphan pages (T1084 S4 -- the T1084 S1 filter drops usages on pages that
# hang off no sidebar entry, and these two hang off none BY DESIGN).
BUILTIN_PAGE_LABELS = {"home": "Home", "default": "Default page"}


def interface_dir(tenant_id, subdir, namespace=NS_LIVE):
    """Public resolver for ANY draft/live-namespaced interface-config subdir
    (T58) -- the generic form of the five named *_dir() helpers. Used by
    interface-publish to iterate NAMESPACED_SUBDIRS uniformly."""
    return _interface_dir(tenant_id, subdir, namespace)


def conditional_rollups_dir(tenant_id):
    """Per-tenant dir for conditional-rollup sidecars (T9): one
    conditional_rollups/{tableId}.json per table holding the structured
    rollup/count + filter config (the source of truth) keyed by field_XXXX
    (D3); the Baserow Formula field it compiles to is a generated artefact.
    Flat (not draft/live-namespaced) under the tenant's data-volume root, Northwind
    included (T54-S3). Publish copies DEV->LIVE via cp -r."""
    d = os.path.join(tenant_data_root(tenant_id), "conditional_rollups")
    return _ensure_dir(d, tenant_id)


def field_meta_dir(tenant_id):
    """Per-tenant dir for panel-side field property overlays (E18 S0): one
    field_meta/{tableId}.json per table holding displayLabel /
    linkReplacementText / roleAccess / range keyed by field_XXXX (D3). Flat
    (not draft/live-namespaced) under the tenant's data-volume root, Northwind
    included (T54-S3). Publish copies DEV->LIVE via cp -r."""
    d = os.path.join(tenant_data_root(tenant_id), "field_meta")
    return _ensure_dir(d, tenant_id)


def tenant_settings_dir(tenant_id):
    """Per-tenant dir for panel-level tenant settings (T65: the tenant's role
    config lives in tenant_settings/settings.json; the E12 S4 Raw Data grant
    lists that used to share the file went out in T1568). Flat (not draft/live-
    namespaced) under the tenant's data-volume root, Northwind included (T54-S3).
    Publish copies DEV->LIVE."""
    d = os.path.join(tenant_data_root(tenant_id), "tenant_settings")
    return _ensure_dir(d, tenant_id)


def raw_views_dir(tenant_id):
    """Per-tenant dir for Raw Data saved views (E12 D2): one
    raw_views/{tableId}.json per table, holding {views, viewAccess} in the
    same shape as a page-widget v2 envelope. Flat (not draft/live-namespaced)
    under the tenant's data-volume root, Northwind included (T54-S3). Publish copies
    DEV->LIVE via cp -r."""
    d = os.path.join(tenant_data_root(tenant_id), "raw_views")
    return _ensure_dir(d, tenant_id)


def import_presets_dir(tenant_id):
    """Per-tenant dir for Excel-import mapping presets (T72-S2): one
    import_presets/{tableId}.json per table, holding a list of named mapping
    presets (header row + column->field mapping by field_XXXX, rename-safe +
    decimal mode + reserved per-field defaults). Flat (not draft/live-
    namespaced) under the tenant's data-volume root, Northwind included: these are
    owner/designer operator config, not end-user-rendered interface, so they
    don't need the draft/live split (same class as raw_views / field_meta)."""
    d = os.path.join(tenant_data_root(tenant_id), "import_presets")
    return _ensure_dir(d, tenant_id)
