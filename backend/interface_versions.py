# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/interface_versions.py
# T59-S0 -- interface-publish version store: on every interface-publish (T58
# draft->live promotion) freeze an IMMUTABLE copy of the just-promoted LIVE
# namespace + metadata. Version history (S2) + one-click rollback (S3) build on
# this.
#
# Philosophy = the two-tree CODE model: NEVER destructive, ALWAYS
# forward-recoverable. A version is written once and never mutated; rollback (S3)
# will append a NEW version whose content is an old one's -- so you can always
# roll forward again.
#
# Layout (per tenant, OUTSIDE the draft/live namespace so the atomic publish swap
# never touches history -- tenant_paths.interface_versions_dir):
#   <tenant-root>/versions/
#     index.json                 # {"versions": [entry, ...]} newest-first -- the
#                                #  CANONICAL order source (never derive from mtime)
#     <version_id>/
#       meta.json                # the entry, self-contained
#       page_configs/...         # frozen copy of each NAMESPACED_SUBDIR at publish
#       sidebar_config/...
#       ...
#
# entry = {version_id, created_ms, timestamp, title, comment, author_email,
#          author_name, subdirs}

import os
import json
import re
import time
import shutil
import hashlib
from datetime import datetime, timezone

from .tenant_paths import (
    BUILTIN_PAGE_LABELS,
    interface_dir,
    interface_versions_dir,
    NAMESPACED_SUBDIRS,
    NS_DRAFT,
    NS_LIVE,
)
from .atomic_json import write_json_atomic
from .interface_diff import published_file
from .observability.swallow import swallow

_INDEX_NAME = "index.json"
_META_NAME = "meta.json"

# Retention cap: keep only the N newest versions per tenant; publishing or rolling
# back beyond this prunes the oldest snapshots (T59 -- keep history meaningful and
# disk bounded).
MAX_VERSIONS = 20


def _version_dir(tenant_id, version_id):
    """The folder of one version, or None when the id is not one record_publish_version
    makes (digits only) -- the ONE place an id becomes a path (T2512)."""
    vid = str(version_id or "").strip()
    if not re.fullmatch(r"[0-9]+", vid):
        return None
    return os.path.join(interface_versions_dir(tenant_id), vid)


def _index_path(tenant_id):
    return os.path.join(interface_versions_dir(tenant_id), _INDEX_NAME)


def _read_index(tenant_id):
    """Newest-first list of version entries (the canonical order). A missing or
    unreadable index -> empty list (the store simply has no history yet)."""
    try:
        with open(_index_path(tenant_id), "r", encoding="utf-8") as f:
            data = json.load(f)
        vs = data.get("versions")
        return vs if isinstance(vs, list) else []
    except FileNotFoundError:
        return []          # silent-ok: no history yet is the normal empty case
    except Exception:
        # An UNREADABLE index is not an empty one -- for self-service restore
        # that is the difference between 'no backups' and 'cannot read them'.
        swallow('interface_versions._read_index', tenant_id=tenant_id)
        return []


def _write_index(tenant_id, versions):
    """Atomically replace index.json (temp file + os.replace) so a reader never
    observes a half-written index."""
    path = _index_path(tenant_id)
    write_json_atomic(path, {"versions": versions}, ensure_ascii=False, indent=2)


def record_publish_version(tenant_id, author_email="", author_name="",
                           title="", comment=""):
    """Freeze the just-promoted LIVE namespace into a new immutable version and
    prepend it to the index (newest-first). Returns the entry.

    Atomic: the whole version dir (every namespaced subdir + meta.json) is built
    out-of-place in a staging dir and rename(2)'d into place, so a reader never
    observes a half-copied version; the index is updated only after the dir is in
    place. Raises on failure -- the publish path treats this as best-effort (the
    configs are already live)."""
    vroot = interface_versions_dir(tenant_id)

    # Stable, unique, monotonic id (ms epoch). Bump on the (improbable) same-ms
    # collision so the version dir name is always free. NOT mtime-derived -- the
    # id is stored and the index is the order source.
    vid = str(int(time.time() * 1000))
    version_dir = os.path.join(vroot, vid)
    while os.path.exists(version_dir):
        vid = str(int(vid) + 1)
        version_dir = os.path.join(vroot, vid)

    now = datetime.now(timezone.utc)
    entry = {
        "version_id":   vid,
        "created_ms":   int(now.timestamp() * 1000),
        "timestamp":    now.isoformat(),
        "title":        title or "",
        "comment":      comment or "",
        "author_email": author_email or "",
        "author_name":  author_name or "",
        "subdirs":      list(NAMESPACED_SUBDIRS),
    }

    staging = os.path.join(vroot, f".staging.{vid}.{os.getpid()}")
    if os.path.exists(staging):
        shutil.rmtree(staging, ignore_errors=True)
    os.makedirs(staging, exist_ok=True)
    try:
        # Freeze every namespaced subdir's LIVE content (post-swap). interface_dir
        # ensures the source dir exists, so empty subdirs copy as empty.
        for sub in NAMESPACED_SUBDIRS:
            src = interface_dir(tenant_id, sub, NS_LIVE)
            # T1517: the rotating bin does NOT belong in a frozen version. It is
            # page_configs/.history -- the Designer's undo for the last 20 saves
            # of a DRAFT page (_HISTORY_KEEP, router_pageconfig) -- and freezing
            # it into all 20 versions made 325 of edablo-data's 428 MB copies of
            # a bin, which then went offsite hourly and into the nightly dump.
            # Nothing reads a version's .history: a rollback restores configs,
            # and the undo a user reaches for is the one in the live tree.
            shutil.copytree(src, os.path.join(staging, sub),
                            ignore=shutil.ignore_patterns('.history'))
        # Plain write on purpose: this lands inside a staging dir that is
        # installed atomically by the os.rename below, so no reader can
        # observe it half-written (T793).
        with open(os.path.join(staging, _META_NAME), "w", encoding="utf-8") as f:
            json.dump(entry, f, ensure_ascii=False, indent=2)
        os.rename(staging, version_dir)   # atomic install
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise

    # Index last; if it fails, drop the orphan version dir so the store stays
    # consistent (an unindexed dir is invisible anyway, but never leak it).
    # Retention: keep only the MAX_VERSIONS newest -- older snapshots are pruned.
    # Append-only is preserved within the kept window: rollback still appends a new
    # entry and you can still roll forward across the retained versions.
    drop = []
    try:
        versions = _read_index(tenant_id)
        versions.insert(0, entry)
        drop = versions[MAX_VERSIONS:]   # oldest beyond the cap
        del versions[MAX_VERSIONS:]
        _write_index(tenant_id, versions)
    except Exception:
        shutil.rmtree(version_dir, ignore_errors=True)
        raise

    # Best-effort prune of the dropped snapshot dirs (an index miss leaves a
    # harmless orphan dir, never a broken history).
    for old in drop:
        dir_old = _version_dir(tenant_id, old.get("version_id")) if isinstance(old, dict) else None
        if dir_old:
            shutil.rmtree(dir_old, ignore_errors=True)

    return entry


def get_version(tenant_id, version_id):
    """A single version: metadata + its frozen config payload, shaped
    {..meta, "config": {subdir: {filename: parsed_json}}}. None if the version id
    is unknown / its snapshot dir is missing (-> 404 at the endpoint). Read-only:
    never mutates the snapshot (View in S2 renders from this)."""
    vid = (version_id or "").strip()
    if not vid:
        return None
    version_dir = _version_dir(tenant_id, vid)
    if not version_dir or not os.path.isdir(version_dir):
        return None

    # Authoritative meta = the snapshot's own meta.json; fall back to the index
    # entry if it is somehow absent.
    meta = None
    try:
        with open(os.path.join(version_dir, _META_NAME), "r", encoding="utf-8") as f:
            meta = json.load(f)
    except Exception:
        meta = next((e for e in _read_index(tenant_id)
                     if e.get("version_id") == vid), None)
    if not isinstance(meta, dict):
        meta = {"version_id": vid}

    config = {}
    for sub in NAMESPACED_SUBDIRS:
        sub_dir = os.path.join(version_dir, sub)
        if not os.path.isdir(sub_dir):
            continue
        files = {}
        for fn in sorted(os.listdir(sub_dir)):
            if not fn.endswith(".json"):
                continue
            try:
                with open(os.path.join(sub_dir, fn), "r", encoding="utf-8") as f:
                    files[fn] = json.load(f)
            except Exception:
                continue
        config[sub] = files

    out = dict(meta)
    out["config"] = config
    return out


def _version_title(tenant_id, version_id):
    """Title of an existing version (from its self-contained meta.json; falls back
    to the index). '' if unknown."""
    vid = (version_id or "").strip()
    vdir = _version_dir(tenant_id, vid)
    if not vdir:
        return ""
    try:
        with open(os.path.join(vdir, _META_NAME),
                  "r", encoding="utf-8") as f:
            return (json.load(f) or {}).get("title", "") or ""
    except Exception:
        e = next((x for x in _read_index(tenant_id) if x.get("version_id") == vid), None)
        return (e.get("title", "") or "") if isinstance(e, dict) else ""


def rollback_to_version(tenant_id, version_id, author_email="", author_name="",
                        reset_draft=False):
    """Append-only rollback: make the target version's frozen config the new LIVE
    (atomic per subdir -- the same swap the interface-publish path uses, with the
    version snapshot as the source instead of the draft), then stamp a NEW version
    capturing the now-restored live. Newer versions are NEVER deleted -- you can
    always roll forward again. If reset_draft, the DRAFT is reset to the restored
    content too (owner continues editing from there). Returns the new version
    entry, or None if the target id is unknown."""
    vid = (version_id or "").strip()
    if not vid:
        return None
    src_root = _version_dir(tenant_id, vid)
    if not src_root or not os.path.isdir(src_root):
        return None

    src_title = _version_title(tenant_id, vid)

    # Reuse the interface-publish atomic swap (single source of the swap logic).
    # Imported lazily -- symmetric with router_interface_publish's lazy import of
    # record_publish_version -- so there is no module-load cycle between the two.
    from .router_interface_publish import _atomic_swap_dir

    # Promote the frozen snapshot -> LIVE (and optionally DRAFT). A complete
    # snapshot holds every NAMESPACED_SUBDIR (even empty ones), so the swap makes
    # live an exact mirror of the version -- files added after it are dropped too.
    for sub in NAMESPACED_SUBDIRS:
        src_sub = os.path.join(src_root, sub)
        if not os.path.isdir(src_sub):
            continue   # absent in an old/partial snapshot -> leave that subdir as-is
        # T1517: keep the DESTINATION's bin across the swap. Two reasons, and the
        # second is why this is not optional: a new snapshot no longer carries
        # .history at all, so without `preserve` a rollback would swap in a dir
        # that lacks it and delete the live/draft undo outright (KL-662); and an
        # OLD snapshot still carries one, which would otherwise overwrite today's
        # bin with a frozen copy from up to 20 publishes ago.
        _atomic_swap_dir(src_sub, interface_dir(tenant_id, sub, NS_LIVE),
                         preserve=('.history',))
        if reset_draft:
            _atomic_swap_dir(src_sub, interface_dir(tenant_id, sub, NS_DRAFT),
                             preserve=('.history',))

    # Append a new version capturing the restored live -> forward-recoverable.
    new_title = (f'Rolled back to: {src_title}' if src_title
                 else f'Rolled back to version {vid}')
    return record_publish_version(
        tenant_id,
        author_email=author_email,
        author_name=author_name,
        title=new_title[:120],
        comment=f'Restored interface from version {vid}.',
    )


# ---------------------------------------------------------------------------
# "What changed" per version -- which pages / sidebar / layouts / forms / cards
# differ from the PREVIOUS version. Computed at READ time with a byte-level diff
# over the frozen snapshots (the same rule the publish dir-compare uses), so it
# works retroactively for existing history with NO snapshot schema change. Cheap:
# history is capped at MAX_VERSIONS and the configs are small JSON.
# ---------------------------------------------------------------------------

# Friendly names for the built-in pages that are NOT sidebar nav entries (their
# page-config filename has no matching nav id). T1084 S4: the list moved to
# tenant_paths so dependencies.sidebar_page_map reads the SAME one -- there it
# decides whether a page counts as reachable, and a second copy would rot.
_BUILTIN_PAGE_LABELS = BUILTIN_PAGE_LABELS


def _read_json(path):
    """Parse a JSON file; None on any error (missing / unreadable / malformed)."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def _walk_nav_labels(nodes, out):
    """Recursively collect {nav-id: label} from a sidebar full_config sections/subs
    tree. The page-config filename == the leaf nav entry id, so this doubles as the
    pageId -> display-name map. Inline `label` is authoritative -- mirrors the live
    sidebar full_config render path (router_menu)."""
    if not isinstance(nodes, list):
        return
    for n in nodes:
        if not isinstance(n, dict):
            continue
        nid = n.get("id")
        lbl = n.get("label")
        if nid and isinstance(lbl, str) and lbl.strip():
            out.setdefault(nid, lbl.strip())
        for key in ("subs", "subsections", "children", "items"):
            if isinstance(n.get(key), list):
                _walk_nav_labels(n[key], out)


def _page_label_map_from_sdir(sdir):
    """{pageId -> human label} from a sidebar_config directory: full_config inline
    labels first (authoritative, mirrors router_menu live render path), then
    labels.json overrides for any ids not already named."""
    out = {}
    full = _read_json(os.path.join(sdir, "full_config.json"))
    if isinstance(full, dict):
        _walk_nav_labels(full.get("sections"), out)
    labels = _read_json(os.path.join(sdir, "labels.json"))
    if isinstance(labels, dict):
        for k, v in labels.items():
            if k not in out and isinstance(v, str) and v.strip():
                out[k] = v.strip()
    return out


def _page_label_map(version_dir):
    """{pageId -> human label} for a frozen version snapshot (convenience wrapper
    over _page_label_map_from_sdir)."""
    return _page_label_map_from_sdir(os.path.join(version_dir, "sidebar_config"))


def _dir_sha_manifest(dir_path):
    """sha1 per published file (.json and the logos) in a single (flat) directory. Used for comparing a
    live namespace subdir against its draft counterpart without walking version
    snapshots."""
    man = {}
    if not os.path.isdir(dir_path):
        return man
    for fn in sorted(os.listdir(dir_path)):
        if not published_file(fn):
            continue
        try:
            with open(os.path.join(dir_path, fn), "rb") as f:
                man[fn] = hashlib.sha1(f.read()).hexdigest()
        except Exception:
            continue
    return man


def diff_draft_vs_live(tenant_id):
    """What would change if the current draft were published now:
    {pages:[label...], sidebar:bool, layouts:[id...], forms:[id...], cards:[id...]}.
    Page ids are resolved to sidebar names using the DRAFT sidebar (the state that
    will become live). Best-effort: any error returns empty lists so the status
    endpoint is never disrupted. The caller can derive `dirty` from the presence of
    any non-empty field."""
    try:
        draft_sdir = interface_dir(tenant_id, "sidebar_config", NS_DRAFT)
        live_sdir  = interface_dir(tenant_id, "sidebar_config", NS_LIVE)
        draft_labels = _page_label_map_from_sdir(draft_sdir)
        live_labels  = _page_label_map_from_sdir(live_sdir)

        from .gone_tables import held_back, unpublished_tables
        skipped = unpublished_tables(tenant_id)   # T2550/T2564: not part of a Publish
        pages, layouts, forms, cards, seen_pages = [], [], [], [], set()
        sidebar = False

        for sub in NAMESPACED_SUBDIRS:
            draft_man = _dir_sha_manifest(interface_dir(tenant_id, sub, NS_DRAFT))
            live_man  = _dir_sha_manifest(interface_dir(tenant_id, sub, NS_LIVE))
            changed   = [k for k in (set(draft_man) | set(live_man))
                         if draft_man.get(k) != live_man.get(k) and k not in held_back(skipped, sub)]
            for fn in changed:
                stem = fn[:-5] if fn.endswith(".json") else fn
                if sub == "page_configs":
                    label = (draft_labels.get(stem) or live_labels.get(stem)
                             or _BUILTIN_PAGE_LABELS.get(stem) or "Untitled page")
                    if label not in seen_pages:
                        seen_pages.add(label)
                        pages.append(label)
                elif sub == "sidebar_config":
                    sidebar = True
                elif sub == "record_layouts":
                    layouts.append(stem)
                elif sub == "record_forms":
                    forms.append(stem)
                elif sub == "record_miniatures":
                    cards.append(stem)

        pages.sort(key=str.lower)   # noqa: collation -- page ids (file stems), not display names
        layouts.sort(); forms.sort(); cards.sort()
        return {"pages": pages, "sidebar": sidebar,
                "layouts": layouts, "forms": forms, "cards": cards}
    except (OSError, ValueError):
        # T1300: an unreadable directory or a corrupt JSON label map. The empty
        # diff is the most plausible substitute in the codebase -- the publish
        # dialog would say "nothing to publish" -- so it is counted, and a code
        # defect (TypeError, KeyError) now surfaces instead of hiding behind it.
        swallow("interface_versions.diff_draft_vs_live", tenant=tenant_id)
        return {"pages": [], "sidebar": False, "layouts": [], "forms": [], "cards": []}


def _label_fn(new_labels, old_labels):
    """page id -> display name, newer sidebar first (mirrors the summary rule)."""
    def label_of(stem):
        return (new_labels.get(stem) or old_labels.get(stem)
                or _BUILTIN_PAGE_LABELS.get(stem) or "Untitled page")
    return label_of


def detail_draft_vs_live(tenant_id, locale=None):
    """T2165: WHAT would change if the draft were published now -- the item list
    of interface_diff.describe_changes (widgets, sections, navigation, and the
    pages showing a changed table). Read-only and best-effort: an unreadable tree
    yields [] and the dialog falls back to the file-level summary."""
    from .interface_diff import describe_changes
    from .gone_tables import unpublished_tables
    try:
        items = describe_changes(
            lambda sub: interface_dir(tenant_id, sub, NS_LIVE),
            lambda sub: interface_dir(tenant_id, sub, NS_DRAFT),
            _label_fn(_page_label_map_from_sdir(interface_dir(tenant_id, "sidebar_config", NS_DRAFT)),
                      _page_label_map_from_sdir(interface_dir(tenant_id, "sidebar_config", NS_LIVE))),
            locale)
        skipped = unpublished_tables(tenant_id)
        return [it for it in items if it["kind"] not in ("layout", "form", "card") or it["id"] not in skipped]   # T2550
    except (OSError, ValueError):
        swallow("interface_versions.detail_draft_vs_live", tenant=tenant_id)
        return []


def sourceless_in_draft(tenant_id, locale=None):
    """T2179: draft pages carrying widgets with no data source -- what publish
    would show users as "Select a data source". Best-effort like the details."""
    from .interface_diff import sourceless_widgets
    try:
        return sourceless_widgets(
            interface_dir(tenant_id, "page_configs", NS_DRAFT),
            _label_fn(_page_label_map_from_sdir(interface_dir(tenant_id, "sidebar_config", NS_DRAFT)), {}),
            locale)
    except (OSError, ValueError):
        swallow("interface_versions.sourceless_in_draft", tenant=tenant_id)
        return []


def detail_version_changes(tenant_id, version_id, locale=None):
    """T2165: the same item list for one published version against the version
    before it. None if the id is unknown; [] for the oldest retained version
    (nothing to compare with)."""
    vid = (version_id or "").strip()
    versions = [v for v in _read_index(tenant_id) if isinstance(v, dict)]
    pos = next((i for i, v in enumerate(versions) if v.get("version_id") == vid), None)
    if not vid or pos is None:
        return None
    if pos + 1 >= len(versions):
        return []
    from .interface_diff import describe_changes
    cur_dir = _version_dir(tenant_id, vid)
    prev_dir = _version_dir(tenant_id, versions[pos + 1].get("version_id"))
    if not cur_dir or not prev_dir:
        return []
    try:
        return describe_changes(
            lambda sub: os.path.join(prev_dir, sub),
            lambda sub: os.path.join(cur_dir, sub),
            _label_fn(_page_label_map(cur_dir), _page_label_map(prev_dir)),
            locale)
    except (OSError, ValueError):
        swallow("interface_versions.detail_version_changes", tenant=tenant_id)
        return []


def table_ids_in_details(details):
    """A `changes`-shaped dict naming the table ids of a detail list, so
    table_names_for can name them without a second code path."""
    out = {"layouts": [], "forms": [], "cards": []}
    key = {"layout": "layouts", "form": "forms", "card": "cards"}
    for it in details or ():
        if isinstance(it, dict) and it.get("kind") in key:
            out[key[it["kind"]]].append(it.get("id"))
    return out


def _version_manifest(version_dir):
    """{'subdir/filename.json': sha1(bytes)} for every frozen JSON file and logo in a
    version dir. Byte-level: a file counts as changed iff its bytes differ.
    Missing dir -> {}."""
    man = {}
    if not os.path.isdir(version_dir):
        return man
    for sub in NAMESPACED_SUBDIRS:
        sdir = os.path.join(version_dir, sub)
        if not os.path.isdir(sdir):
            continue
        for fn in sorted(os.listdir(sdir)):
            if not published_file(fn):
                continue
            try:
                with open(os.path.join(sdir, fn), "rb") as f:
                    man[f"{sub}/{fn}"] = hashlib.sha1(f.read()).hexdigest()
            except Exception:
                continue
    return man


def _summarize_changes(tenant_id, cur_vid, prev_vid):
    """What changed between version `cur_vid` and its predecessor `prev_vid`:
    {pages:[label...], sidebar:bool, layouts:[id...], forms:[id...], cards:[id...],
     initial:bool}. Pages are named from the NEWER snapshot's sidebar (so the name
     reflects how the entry read right after this publish); a page present only in
     the OLDER snapshot (i.e. removed) is named from there. Caller guarantees
     prev_vid is set; the empty guard is defensive only."""
    if not prev_vid:
        return {"pages": [], "sidebar": False, "layouts": [], "forms": [],
                "cards": [], "initial": True}

    cur_dir  = _version_dir(tenant_id, cur_vid)
    prev_dir = _version_dir(tenant_id, prev_vid)
    if not cur_dir or not prev_dir:
        return {"pages": [], "sidebar": False, "layouts": [], "forms": [],
                "cards": [], "initial": False}

    cur_man  = _version_manifest(cur_dir)
    prev_man = _version_manifest(prev_dir)
    changed  = [k for k in (set(cur_man) | set(prev_man))
                if cur_man.get(k) != prev_man.get(k)]

    cur_labels  = _page_label_map(cur_dir)
    prev_labels = _page_label_map(prev_dir)

    pages, layouts, forms, cards = [], [], [], []
    seen_pages = set()
    sidebar = False
    for key in changed:
        sub, _, fn = key.partition("/")
        stem = fn[:-5] if fn.endswith(".json") else fn
        if sub == "page_configs":
            # The page-config filename == the nav-entry id, so the sidebar gives
            # the name. A page not linked in this version's nav has none anywhere
            # (the v3 page envelope carries no human title) -> "Untitled page".
            label = (cur_labels.get(stem) or prev_labels.get(stem)
                     or _BUILTIN_PAGE_LABELS.get(stem) or "Untitled page")
            if label not in seen_pages:
                seen_pages.add(label)
                pages.append(label)
        elif sub == "sidebar_config":
            sidebar = True
        elif sub == "record_layouts":
            layouts.append(stem)
        elif sub == "record_forms":
            forms.append(stem)
        elif sub == "record_miniatures":
            cards.append(stem)

    pages.sort(key=str.lower)   # noqa: collation -- page ids (file stems), not display names
    layouts.sort(); forms.sort(); cards.sort()
    return {"pages": pages, "sidebar": sidebar, "layouts": layouts,
            "forms": forms, "cards": cards, "initial": False}


def table_names_for(tenant_id, change_dicts):
    """T2041: {table_id (str) -> table name} for every record layout / form /
    card id named in the given `changes` dicts. Those config files are keyed by
    the table id, so without this the publish dialog reads "Record layout: 859".
    Scoped to the tenant's own bases: a stem that is not a table of this tenant
    gets no name and the UI falls back to the id. Best-effort -- a failed lookup
    returns {} and the dialog shows ids as it did before."""
    ids = set()
    for ch in change_dicts or ():
        if not isinstance(ch, dict):
            continue
        for key in ("layouts", "forms", "cards"):
            for stem in ch.get(key) or ():
                if isinstance(stem, str) and stem.isdigit():
                    ids.add(int(stem))
    if not ids:
        return {}
    from .tenant_manager import tenant_app_ids
    from .pg import pg_connect, PgError
    app_ids = tenant_app_ids(tenant_id)
    if not app_ids:
        return {}
    try:
        conn = pg_connect()
        try:
            cur = conn.cursor()
            cur.execute("SELECT id, name FROM database_table "
                        "WHERE id = ANY(%s) AND database_id = ANY(%s)",
                        (sorted(ids), list(app_ids)))
            return {str(r[0]): r[1] for r in cur.fetchall() if r[1]}
        finally:
            conn.close()
    except PgError:   # names are cosmetic: the dialog falls back to ids, counted not silent
        swallow("interface_versions.table_names_for", tenant=tenant_id)
        return {}


def list_versions_with_changes(tenant_id):
    """Newest-first version metadata, each augmented with a `changes` summary vs
    the PREVIOUS (next-older) version -- the read-side feed for the history list.
    The oldest retained row has no predecessor to diff: it is flagged `initial`
    only when no pruning could have dropped an earlier snapshot (history below the
    retention cap); at the cap it gets `no_predecessor` instead, since an earlier
    version may have existed. Per-entry best-effort: a failure leaves changes=None,
    never breaking the list."""
    versions = _read_index(tenant_id)
    n = len(versions)
    pruned_possible = n >= MAX_VERSIONS
    out = []
    for i, entry in enumerate(versions):
        if not isinstance(entry, dict):
            out.append(entry)
            continue
        e = dict(entry)
        prev_vid = (versions[i + 1].get("version_id")
                    if (i + 1 < n and isinstance(versions[i + 1], dict)) else None)
        try:
            if prev_vid:
                e["changes"] = _summarize_changes(tenant_id, entry.get("version_id"), prev_vid)
            else:
                e["changes"] = {"pages": [], "sidebar": False, "layouts": [],
                                "forms": [], "cards": [],
                                "initial": (not pruned_possible),
                                "no_predecessor": pruned_possible}
        except Exception:
            e["changes"] = None
        out.append(e)
    return out
