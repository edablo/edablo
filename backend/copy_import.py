# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2436 stage 3 -- put a copy (copy_package) back: into an empty company or next to
what a company already has.

IT ONLY ADDS. Tables and automations are always new ones (automations come in switched off, T2632), a page that already exists is not written over,
and the menu, the draft and the access rules get entries for the new things only. So undo
means "remove what this upload made" and nothing a person did meanwhile is touched.

Every number in a page (table 1532, field_98123, an option) is a number of the OLD
installation. The engine keeps a map old -> new of everything it creates and rewrites the
files with it. What the map does not know is LISTED in the report, never left to point at a
stranger's table.

The journal (ids only, saved before and after every step) makes undo possible after a crash
as well. All talking to Baserow goes through `ops`, so the engine is tested with a fake.
"""
from __future__ import annotations

import json
import os
import re
import zipfile

from .filter_ops import canonical_op
from .copy_automations import _FILE as AUTOMATION_FILE
from .conditional_rollup import normalize as normalize_rollups
from .copy_package import FORMAT, CopyError

MAX_ENTRY = 64 * 1024 * 1024            # one settings or page file
MAX_LISTED = 200                        # problems shown one by one
# T2680: what a copy may hold once unpacked. Attachments lie in it uncompressed and the data
# packs some 10-40 times, so a real copy stays far below; a small one may always reach the floor.
UNPACKED_FLOOR = 2 * 1024 * 1024 * 1024
UNPACKED_TIMES = 100
FILES_TIMES = 10        # T2704: attachments lie uncompressed; zipped again they gain little
_FIELD = re.compile(r"\bfield_(\d+)\b")
_TABLE_KEY = re.compile(r"(?:^t|T)able_?Ids?$", re.A)
_LINK_NAME_OPS = frozenset(("link_row_contains", "link_row_not_contains",
                            "like", "unlike", "like_word", "unlike_word"))
_FIELD_KEY = re.compile(r"(?:^f|F)ield_?Ids?$", re.A)
_PAGE_KEY = re.compile(r"(?:^p|P)age_?Ids?$", re.A)
_PAGE_FILE = re.compile(r"interfaces/(live|draft)/page_configs/([A-Za-z0-9_-]{1,120})\.json")
_BY_TABLE = re.compile(r"interfaces/(?:(live|draft)/(record_layouts|record_forms|record_miniatures|manual_orders)"
                       r"|(raw_views|field_meta|conditional_rollups|import_presets))/(\d+)([A-Za-z0-9_-]*)\.json")

# kind in the copy -> type of Baserow's API, and the settings it takes
_NUM = {"number_decimal_places": 0, "number_negative": True, "number_prefix": "", "number_suffix": "",
        "number_separator": "", "number_default": None}
SIMPLE = {
    "text": ("text", {"text_default": ""}),
    "longtext": ("long_text", {"long_text_enable_rich_text": False}),
    "url": ("url", {}), "email": ("email", {}), "phonenumber": ("phone_number", {}),
    "number": ("number", _NUM),
    "boolean": ("boolean", {"boolean_default": False}),
    "rating": ("rating", {"max_value": 5, "color": "dark-orange", "style": "star"}),
    "date": ("date", {"date_format": "ISO", "date_include_time": False, "date_time_format": "24",
                      "date_force_timezone": None, "date_show_tzinfo": False, "date_default_now": False}),
    "duration": ("duration", {"duration_format": "h:mm"}),
    "file": ("file", {}),
    "singleselect": ("single_select", {}), "multipleselect": ("multiple_select", {}),
    "multiplecollaborators": ("multiple_collaborators", {"notify_user_when_added": False}),
    "createdon": ("created_on", {"date_format": "ISO", "date_include_time": False, "date_time_format": "24",
                                 "date_force_timezone": None}),
    "lastmodified": ("last_modified", {"date_format": "ISO", "date_include_time": False, "date_time_format": "24",
                                       "date_force_timezone": None}),
    "createdby": ("created_by", {}), "lastmodifiedby": ("last_modified_by", {}),
    "uuid": ("uuid", {}),
}
COMPUTED = {"formula", "lookup", "rollup", "count"}
NO_VALUE = COMPUTED | {"createdon", "lastmodified", "createdby", "lastmodifiedby", "uuid", "password"}
SELECTS = {"singleselect", "multipleselect"}


# ── the file ─────────────────────────────────────────────────────────────────

class Package:
    """A copy as a .zip. Nothing in it is trusted: names are matched against patterns and
    never become a path, sizes are checked before reading."""

    def __init__(self, path):
        try:
            self.z = zipfile.ZipFile(path)
            self.entries = {i.filename: i for i in self.z.infolist()}
            # zipfile never reads past the size an entry states, so the stated ones are enough
            packed = self.z.fp.seek(0, 2)
            files = sum(i.file_size for n, i in self.entries.items() if n.startswith("files/"))
            if (sum(i.file_size for i in self.entries.values()) > max(UNPACKED_FLOOR, UNPACKED_TIMES * packed)
                    or files > max(UNPACKED_FLOOR, FILES_TIMES * packed)):
                raise CopyError("The copy unpacks to far more than a copy of edablo can hold.")
            self.manifest = self.json("manifest.json")
            self.tables = self.json("schema.json")["tables"]
            self.listed = {int(t["id"]): t for t in self.manifest["tables"]}
            if self.manifest["format"] > FORMAT:
                raise CopyError("This copy was made by a newer edablo. Update this one first.")
            if [t["id"] for t in self.tables if t["id"] not in self.listed]:
                raise CopyError("The copy is not complete.")
        except (zipfile.BadZipFile, KeyError, TypeError, ValueError, EOFError) as e:
            if isinstance(e, CopyError):
                raise
            raise CopyError("This file is not a copy made by edablo, or it is damaged.") from e

    def json(self, name):
        info = self.entries[name]
        if info.file_size > MAX_ENTRY:
            raise CopyError("A file in the copy is too large: %s" % name[:120])
        return json.loads(self.z.read(info))

    def optional(self, name, default):
        return self.json(name) if name in self.entries else default

    def verify(self, progress=lambda done, total: None):
        """Every entry against its checksum in the manifest."""
        import hashlib
        sums = self.manifest.get("files") or {}
        names = [n for n in self.entries if n != "manifest.json"]
        if set(names) != set(sums):
            raise CopyError("The copy is not complete.")
        for i, n in enumerate(names):
            h = hashlib.sha256()
            with self.z.open(n) as f:
                for chunk in iter(lambda: f.read(1 << 20), b""):
                    h.update(chunk)
            if h.hexdigest() != sums[n]["sha256"]:
                raise CopyError("The copy is damaged: %s" % n[:120])
            progress(i + 1, len(names))

    def rows(self, table_id):
        with self.z.open(self.listed[table_id]["file"] + ".jsonl") as f:
            for line in iter(lambda: f.readline(MAX_ENTRY + 1), b""):
                if len(line) > MAX_ENTRY:
                    raise CopyError("A record in the copy is too large.")
                if line.strip():
                    yield json.loads(line)

    def pages(self):
        """{page id: file}: the draft, and from live only what the draft does not have."""
        found = {}
        for ns in ("live", "draft"):
            for n in self.entries:
                m = _PAGE_FILE.fullmatch(n)
                if m and m.group(1) == ns:
                    found[m.group(2)] = n
        return found

    def attachments(self):
        """Names of the attachments the rows refer to."""
        a = self.manifest.get("attachments") or {}
        gone = set(a.get("missing") or [])
        names = {n for n in a.get("pictures") or [] if isinstance(n, str)}
        for t in self.tables:
            files = ["field_%d" % f["id"] for f in t["fields"] if f["kind"] == "file"]
            if files:
                for row in self.rows(t["id"]):
                    for k in files:
                        names.update(x["name"] for x in row["fields"].get(k) or [] if isinstance(x, dict) and x.get("name"))
        return names - gone

    def preview(self):
        m = self.manifest
        need = self.attachments()
        flows = self.optional("automations/index.json", None)
        flows = flows.get("automations") if isinstance(flows, dict) and flows.get("included") else None
        return {"company": m.get("tenant"), "made_at": m.get("snapshot_at"), "tables": len(self.tables),
                # None: the copy holds none. Counted the way the upload reads them, so a
                # made-up entry in the index is not promised.
                "automations": len({a["file"] for a in flows if isinstance(a, dict) and isinstance(a.get("file"), str)
                                    and AUTOMATION_FILE.fullmatch(a["file"]) and a["file"] in self.entries})
                if isinstance(flows, list) else None,
                "rows": sum(t["rows"] for t in self.listed.values()), "pages": len(self.pages()),
                "interfaces": bool(m.get("interfaces_included")), "attachments": len(need),
                "attachments_missing": sorted(n for n in need if "files/" + n not in self.entries)}


# ── old numbers to new ones ──────────────────────────────────────────────────

class Ids:
    def __init__(self):
        self.tables, self.fields, self.options, self.rows = {}, {}, {}, {}
        self.files, self.people, self.pages = {}, {}, {}
        self.selects = {}           # old field id -> {old option id: new}
        self.links = {}             # old link field id -> old id of the linked table
        self._named = None
        self.by_table = {}          # old table id -> {name of a link field: old id of the linked table}

    def rewrite(self, doc, lost, named=None):
        """The same document with new numbers; `lost` collects ("table"|"field"|"record", old
        id). `named`: {name: linked table} of the link fields a condition may call by name."""
        self._named = named          # None: the table of a condition is not known yet
        return self._walk(doc, "", lost, {})

    def _text(self, s, lost):
        def field(m):
            new = self.fields.get(int(m.group(1)))
            if new is None:
                lost.add(("field", int(m.group(1))))
                return m.group(0)
            return "field_%d" % new
        s = _FIELD.sub(field, s)
        if self._renamed is not None:
            s = self._renamed.sub(lambda m: self.pages[m.group(0)], s)
        return s

    @property
    def _renamed(self):
        names = [p for p, new in self.pages.items() if p != new]
        if not names:
            return None
        if getattr(self, "_rx_for", None) != names:
            self._rx_for = names
            # An id the panel made (x_...) is itself anywhere. One somebody typed may be a
            # common word ("default", "home"): there it is a page only as the first part of an
            # address, or under a key that says so (_walk).
            made, typed = ([re.escape(n) for n in names if n.startswith("x_") is b] for b in (True, False))
            either = [r"(?<![A-Za-z0-9_-])(?:%s)(?![A-Za-z0-9_-])" % "|".join(made)] if made else []
            if typed:
                either += [r"(?:(?<=/panel/)|(?<=^/))(?:%s)(?=$|[/?#])" % "|".join(typed)]
            self._rx = re.compile("|".join(either))
        return self._rx

    def _number(self, v, known, what, lost):
        """A bare id under a key that says what it is. An unknown one becomes 0: kept, it
        could be the number of somebody else's table here."""
        if isinstance(v, bool) or not re.fullmatch(r"\d+", str(v)) or int(v) == 0:
            return v if not isinstance(v, str) else self._text(v, lost)
        new = known.get(int(v), 0)
        if not new:
            lost.add((what, int(v)))
        return str(new) if isinstance(v, str) else new

    def _walk(self, o, key, lost, options):
        if isinstance(o, dict):
            # T2697: what stands under a table speaks of the link fields of that table
            tid = next((str(o[k]) for k in ("tableId", "brTableId", "table_id") if k in o), "")
            names = self.by_table.get(int(tid)) if tid.isascii() and tid.isdigit() else None
            if names is not None and names is not self._named:
                outer, self._named = self._named, names
                try:
                    return self._walk(o, key, lost, options)
                finally:
                    self._named = outer
            # {field: field_12, value: 34}: 34 is an option when field 12 is a select
            for v in o.values():
                m = _FIELD.fullmatch(v) if isinstance(v, str) else None
                if m and int(m.group(1)) in self.selects:
                    options = self.selects[int(m.group(1))]
                    break
            linked, out = self._linked(o), {}
            for k, v in o.items():
                if k == "value" and linked is not None:
                    out[k] = self._records(v, self.rows.get(linked, {}), lost)
                    continue
                if k.isdigit() and key == "tables":
                    new = self.tables.get(int(k))
                    if new is None:
                        lost.add(("table", int(k)))
                        continue
                    nk = str(new)
                else:
                    nk = self._text(k, lost)
                    m = _FIELD.fullmatch(k)
                    if m and int(m.group(1)) in self.selects:
                        out[nk] = self._walk(v, k, lost, self.selects[int(m.group(1))])
                        continue
                out[nk] = self._walk(v, k, lost, options)
            return out
        if isinstance(o, list):
            return [self._walk(x, key, lost, options) for x in o]
        if key == "fileName" and isinstance(o, str):          # a picture on a page
            return self.files.get(o, o)
        if isinstance(o, (int, str)) and not isinstance(o, bool):
            if _TABLE_KEY.search(key):
                return self._number(o, self.tables, "table", lost)
            if _FIELD_KEY.search(key):
                return self._number(o, self.fields, "field", lost)
            if key in ("value", "values", "optionId", "optionIds") and options and str(o).isdigit() and int(o) in options:
                new = options[int(o)]
                return str(new) if isinstance(o, str) else new
            if isinstance(o, str):
                return self.pages[o] if _PAGE_KEY.search(key) and o in self.pages else self._text(o, lost)
        return o

    def _linked(self, o):
        """T2694: the table whose records a condition on a link field picks, else None.
        An operator that compares the name of the record keeps its text."""
        name = o.get("field")
        if not isinstance(name, str) or canonical_op(str(o.get("operator") or o.get("type"))) in _LINK_NAME_OPS:
            return None
        m = _FIELD.fullmatch(name)
        if m:
            return self.links.get(int(m.group(1)))
        if self._named is not None:
            return self._named.get(name)
        # No table says which field is meant. One target: that one. Several: no record can
        # be chosen, so it reads as unknown (0, and named in the report).
        targets = {names[name] for names in self.by_table.values() if name in names}
        return targets.pop() if len(targets) == 1 else (-1 if targets else None)

    def _records(self, v, known, lost):
        """Picked records under their new numbers, in the shape they came in: [{"id": 34}],
        the same as JSON text, or bare numbers. An unknown one becomes 0 and is collected.
        Anything else ("{{...}}", a name, a reference) stays."""
        if isinstance(v, str) and v.lstrip().startswith(("[", "{")) and "{{" not in v:
            try:
                parsed = json.loads(v)
            except ValueError:
                return self._text(v, lost)
            return json.dumps(self._records(parsed, known, lost), ensure_ascii=False)
        if isinstance(v, list):
            return [self._records(x, known, lost) for x in v]
        if isinstance(v, dict) and "id" in v:
            return {**v, "id": self._number(v["id"], known, "record", lost)}
        if isinstance(v, (int, str)) and re.fullmatch(r"[0-9]+", str(v)):
            return self._number(v, known, "record", lost)
        return self._walk(v, "", lost, {})


# ── the upload ───────────────────────────────────────────────────────────────

def field_body(f):
    """The API body of a field that needs no other field, or None."""
    if f["kind"] not in SIMPLE:
        return None
    kind, settings = SIMPLE[f["kind"]]
    params = f.get("params") or {}
    body = {"name": f["name"], "type": kind}
    for k, default in settings.items():
        body[k] = params[k] if params.get(k) is not None else default
    if f["kind"] in SELECTS:
        body["select_options"] = [{"value": o["value"], "color": o["color"]} for o in f.get("options") or []]
    if f.get("description"):
        body["description"] = f["description"]
    return body


class Importer:
    def __init__(self, pkg, ops, root, journal, *, save, label, me=None, progress=lambda stage, done, total: None,
                 attachment=lambda name: None):
        """root: the company's data folder. save(journal): must be on disk when it returns.
        label: what distinguishes the new things, e.g. the date of the copy.
        attachment(name): an open file for one that travelled apart from the .zip, or None."""
        self.pkg, self.ops, self.root, self.j, self._save = pkg, ops, root, journal, save
        self.label, self.me, self.progress, self.attachment = label, me, progress, attachment
        self.ids, self.notes = Ids(), []
        self.done = {"tables": 0, "rows": 0, "pages": 0, "attachments": 0}
        self.late, self.strangers = [], 0

    def note(self, what, where=""):
        self.notes.append({"what": what, "where": where})

    def run(self):
        for k in ("tables", "files", "sections", "look", "automations"):
            self.j.setdefault(k, [])
        self.ids.links = {f["id"]: f["params"].get("link_row_table_id")
                          for t in self.pkg.tables for f in t["fields"] if f["kind"] == "linkrow"}
        self.ids.by_table = {t["id"]: {f["name"]: self.ids.links[f["id"]]   # T2697
                                       for f in t["fields"] if f["id"] in self.ids.links}
                             for t in self.pkg.tables}
        self._tables()
        self._links()
        self._formulas()
        self._attachments()
        self._rows()
        self._row_links()
        if self.pkg.manifest.get("interfaces_included"):
            self._pages()
            self._by_table()
            self._menu()
            self._settings()
            self.note("settings_kept")
        self._comments()
        self._people()
        flows = self._automations()
        return {**self.done, "automations": flows, "notes": self.notes[:MAX_LISTED],
                "more": max(0, len(self.notes) - MAX_LISTED)}

    def _automations(self):
        """T2632, last: every table, field and option has its new number by now. They come in
        switched off and unpublished (copy_automations_import)."""
        from .copy_automations_import import Installer
        return Installer(self.pkg, self.ops, self.ids, self.j, save=self._save, label=self.label, note=self.note,
                         progress=self.progress).run()

    # tables and fields ----------------------------------------------------
    def _tables(self):
        taken = self.ops.table_names()
        for i, t in enumerate(self.pkg.tables):
            self.progress("tables", i, len(self.pkg.tables))
            name, n = t["name"], 1
            while name.strip().casefold() in taken:
                name = "%s (%s%s)" % (t["name"][:200], self.label, "" if n == 1 else " %d" % n)
                n += 1
            taken.add(name.strip().casefold())
            fields = t["fields"]
            primary = next((f for f in fields if f["primary"]), None)
            if primary is None:
                raise CopyError("A table in the copy has no first field: %s" % t["name"][:120])
            self.j["pendingTable"] = {"name": name, "floor": self.ops.max_table_id()}
            self._save(self.j)
            try:
                tid, fid = self.ops.create_table(name, primary["name"])
            except Exception as half:  # noqa: BLE001 -- raised again; only the id is taken from it
                if getattr(half, "table_id", None):
                    self._own_table(int(half.table_id))
                raise
            self._own_table(tid)
            self.ops.restrict_table(tid)          # nobody but owners, until the access rules say more
            self.ids.tables[t["id"]], self.ids.fields[primary["id"]] = tid, fid
            body = field_body(primary)
            if body and body["type"] != "text":
                self._options(primary, self.ops.update_field(tid, fid, body))
            elif not body:
                self.late.append((t, primary))
            for f in fields:
                if f is primary or f["kind"] == "linkrow":
                    continue
                body = field_body(f)
                if body:
                    self._made(f, self.ops.create_field(tid, body))
                else:
                    self._special(t, f, tid)
            self.done["tables"] += 1
        self.progress("tables", len(self.pkg.tables), len(self.pkg.tables))

    def _own_table(self, tid):
        self.j["tables"].append(int(tid))
        self.j["pendingTable"] = None
        self._save(self.j)

    def _made(self, f, made):
        self.ids.fields[f["id"]] = int(made["id"])
        self._options(f, made)

    def _options(self, f, made):
        if f["kind"] not in SELECTS:
            return
        new = [o["id"] for o in made.get("select_options") or []]      # Baserow keeps the order sent
        if len(new) != len(f["options"]):
            raise CopyError("The options of a field were not created: %s" % f["name"][:120])
        self.ids.selects[f["id"]] = {o["id"]: n for o, n in zip(f["options"], new)}

    def _special(self, t, f, tid):
        where = "%s / %s" % (t["name"], f["name"])
        if f["kind"] in COMPUTED:
            self.late.append((t, f))
        elif f["kind"] == "autonumber":
            # The numbers are on labels and invoices: they stay. Baserow would count anew.
            self._made(f, self.ops.create_field(tid, {"name": f["name"], "type": "number"}))
            self.note("autonumber_now_number", where)
        elif f["kind"] == "password":
            self._made(f, self.ops.create_field(tid, {"name": f["name"], "type": "password"}))
            self.note("password_empty", where)
        else:
            self._made(f, self.ops.create_field(tid, {"name": f["name"], "type": "long_text"}))
            self.note("field_now_text", where)

    def _links(self):
        done = set()
        for t in self.pkg.tables:
            for f in t["fields"]:
                if f["kind"] != "linkrow" or f["id"] in done:
                    continue
                p = f["params"]
                where = "%s / %s" % (t["name"], f["name"])
                target = self.ids.tables.get(p.get("link_row_table_id"))
                if target is None:
                    self.note("link_outside", where)
                    continue
                back = self._field(p.get("link_row_related_field_id"))
                tid = self.ids.tables[t["id"]]
                made = self.ops.create_field(tid, {
                    "name": f["name"], "type": "link_row", "link_row_table_id": target,
                    "link_row_multiple_relationships": p.get("link_row_multiple_relationships") is not False,
                    **({"has_related_field": back is not None} if target != tid else {})})
                self._made(f, made)
                done.add(f["id"])
                if p.get("link_row_limit_selection_view_id"):
                    self.note("link_view_filter", where)
                related = made.get("link_row_related_field_id")
                if back is not None and back["id"] != f["id"] and related:
                    self.ops.update_field(target, related, {
                        "name": back["name"],
                        **({"link_row_multiple_relationships": False}
                           if back["params"].get("link_row_multiple_relationships") is False else {})})
                    self.ids.fields[back["id"]] = int(related)
                    done.add(back["id"])

    def _field(self, fid):
        if not hasattr(self, "_all"):
            self._all = {f["id"]: f for t in self.pkg.tables for f in t["fields"]}
        return self._all.get(fid)

    def _formulas(self):
        """Formulas, lookups, rollups and counts. One may need another, so what is refused
        is tried again as long as anything else got made."""
        waiting, why = self.late, {}
        while waiting:
            left = []
            for t, f in waiting:
                body = self._computed(f)
                if body is None:
                    left.append((t, f))
                    continue
                tid = self.ids.tables[t["id"]]
                try:
                    if f["primary"]:
                        self.ops.update_field(tid, self.ids.fields[f["id"]], body)
                    else:
                        self._made(f, self.ops.create_field(tid, body))
                except self.ops.Refused as e:
                    why[f["id"]] = str(e)
                    left.append((t, f))
            if len(left) == len(waiting):
                for t, f in left:
                    self.note("formula_failed", "%s / %s" % (t["name"], f["name"]))
                return
            waiting = left

    def _computed(self, f):
        p = f["params"]
        if f["kind"] == "formula":
            body = {"type": "formula", "formula": p.get("formula") or ""}
            for k in ("number_decimal_places", "number_prefix", "number_suffix", "number_separator", "date_format",
                      "date_include_time", "date_time_format", "date_show_tzinfo", "date_force_timezone", "duration_format"):
                if p.get(k) is not None:
                    body[k] = p[k]
        else:
            through = self.ids.fields.get(p.get("through_field_id"))
            if through is None:
                return None
            body = {"type": f["kind"], "through_field_id": through}
            if f["kind"] != "count":
                body["target_field_id"] = self.ids.fields.get(p.get("target_field_id"))
                if body["target_field_id"] is None:
                    return None
            if f["kind"] == "rollup":
                body["rollup_function"] = p.get("rollup_function") or "sum"
        return {"name": f["name"], **body}

    # rows -----------------------------------------------------------------
    def _attachments(self):
        names = sorted(self.pkg.attachments())
        for i, n in enumerate(names):
            self.progress("files", i, len(names))
            info = self.pkg.entries.get("files/" + n)
            f = self.pkg.z.open(info) if info else self.attachment(n)
            if f is None:
                self.note("attachment_missing", n)
                continue
            with f:
                self.ids.files[n] = self.ops.upload(n, f)
            self.done["attachments"] += 1

    def _value(self, f, v):
        if v is None:
            return None
        k = f["kind"]
        if k == "singleselect":
            return self.ids.selects[f["id"]].get(v)
        if k == "multipleselect":
            return [self.ids.selects[f["id"]][x] for x in v if x in self.ids.selects[f["id"]]]
        if k == "file":
            return [{"name": self.ids.files[x["name"]], "visible_name": x.get("visible_name") or x["name"]}
                    for x in v if isinstance(x, dict) and x.get("name") in self.ids.files]
        if k == "multiplecollaborators":
            self.strangers += sum(x not in self.ids.people for x in v)
            return [{"id": self.ids.people[x]} for x in v if x in self.ids.people]
        if k in SIMPLE or k == "autonumber":
            return v
        return v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)

    def _rows(self):
        self._match_people()
        total, done = sum(t["rows"] for t in self.pkg.listed.values()), 0
        for t in self.pkg.tables:
            tid, known = self.ids.tables[t["id"]], self.ids.rows.setdefault(t["id"], {})
            fields = [f for f in t["fields"] if f["kind"] not in NO_VALUE | {"linkrow"} and f["id"] in self.ids.fields]
            old, items = [], []

            def flush():
                for o, n in zip(old, self._create(t, tid, old, items), strict=True):
                    known[o] = n
                self.done["rows"] += len(old)
                old.clear()
                items.clear()
            for row in self.pkg.rows(t["id"]):
                body = {}
                for f in fields:
                    v = self._value(f, row["fields"].get("field_%d" % f["id"]))
                    if v is not None and v != []:
                        body["field_%d" % self.ids.fields[f["id"]]] = v
                old.append(row["id"])
                items.append(body)
                if len(items) == self.ops.BATCH:
                    flush()
                    done += self.ops.BATCH
                    self.progress("rows", done, total)
            if items:
                done += len(items)
                flush()
                self.progress("rows", done, total)

    def _create(self, t, tid, old, items):
        """A batch; when Baserow refuses it, row by row, leaving out the one value it does
        not take (an old value a later rule forbids) and saying which."""
        if not items:
            return []
        try:
            return self.ops.create_rows(tid, items)
        except self.ops.Refused:
            ids = []
            for o, body in zip(old, items):
                try:
                    ids += self.ops.create_rows(tid, [body])
                    continue
                except self.ops.Refused:
                    pass                          # find the value below
                new = self.ops.create_rows(tid, [{}])[0]
                for k, v in body.items():
                    try:
                        self.ops.update_rows(tid, [{"id": new, k: v}])
                    except self.ops.Refused:
                        name = next(f["name"] for f in t["fields"] if "field_%s" % self.ids.fields.get(f["id"]) == k)
                        self.note("value_refused", "%s / %s / #%s" % (t["name"], name, o))
                ids.append(new)
            return ids

    def _row_links(self):
        seen = set()
        todo = [(t, f) for t in self.pkg.tables for f in t["fields"] if f["kind"] == "linkrow" and f["id"] in self.ids.fields]
        for i, (t, f) in enumerate(todo):
            self.progress("links", i, len(todo))
            if f["id"] in seen:
                continue
            seen.update((f["id"], f["params"].get("link_row_related_field_id")))
            col, new = "field_%d" % f["id"], "field_%d" % self.ids.fields[f["id"]]
            rows, far = self.ids.rows[t["id"]], self.ids.rows[f["params"]["link_row_table_id"]]
            items = []
            for row in self.pkg.rows(t["id"]):
                to = [far[x] for x in row["fields"].get(col) or [] if x in far]
                if to:
                    items.append({"id": rows[row["id"]], new: to})
                if len(items) == self.ops.BATCH:
                    self.ops.update_rows(self.ids.tables[t["id"]], items)
                    items = []
            if items:
                self.ops.update_rows(self.ids.tables[t["id"]], items)

    def _match_people(self):
        """Collaborators by e-mail: the same person has another number here."""
        here = {e.lower(): i for i, e in self.ops.people()}
        for p in self.pkg.optional("data/people.json", []):
            new = here.get((p.get("email") or "").lower())
            if new:
                self.ids.people[p["id"]] = new

    # pages and settings ---------------------------------------------------
    def _path(self, *parts):
        return os.path.join(self.root, *parts)

    def _lost(self, lost, where):
        for what, old in sorted(lost):
            self.note("unknown_" + what, "%s: %d" % (where, old))

    def _write(self, path, doc):
        """A NEW file only, in the journal before it exists."""
        from .atomic_json import write_json_atomic
        if os.path.exists(path):
            raise CopyError("A file of this company would be written over. Nothing was changed.")
        self.j["files"].append(os.path.relpath(path, self.root))
        self._save(self.j)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        write_json_atomic(path, doc, ensure_ascii=False, indent=2)

    def _labels(self):
        out = {}
        for s in self._sections():
            for x in s.get("subs") or []:
                if isinstance(x, dict) and x.get("id"):
                    out[x["id"]] = x.get("label") or x["id"]
        return out

    def _sections(self):
        for ns in ("draft", "live"):
            doc = self.pkg.optional("interfaces/%s/sidebar_config/full_config.json" % ns, None)
            if isinstance(doc, dict) and doc.get("sections"):
                return [s for s in doc["sections"] if isinstance(s, dict)]
        return []

    def _pages(self):
        from .pageconfig_schema import validate_page_config
        pages, labels = self.pkg.pages(), self._labels()
        for p in pages:
            new = p
            while any(os.path.exists(self._path(ns, "page_configs", new + ".json")) for ns in ("live", "draft")):
                new = self.ops.new_page_id()
            self.ids.pages[p] = new
        for i, (p, name) in enumerate(sorted(pages.items())):
            self.progress("pages", i, len(pages))
            lost = set()
            cfg = self.ids.rewrite(self.pkg.json(name), lost)
            where = labels.get(p, p)
            if not isinstance(cfg, dict):
                self.note("page_invalid", where)
                continue
            cfg.pop("_rev", None)
            cfg["pageId"] = self.ids.pages[p]
            if validate_page_config(cfg):
                self.note("page_invalid", where)
                self.ids.pages.pop(p)
                continue
            self._write(self._path("draft", "page_configs", self.ids.pages[p] + ".json"), cfg)
            self._lost(lost, where)
            self.done["pages"] += 1

    def _by_table(self):
        """Record layouts, forms, saved views, field settings: one file per table."""
        chosen = {}
        for n in sorted(self.pkg.entries, key=lambda n: "/draft/" in n):       # the draft wins
            m = _BY_TABLE.fullmatch(n)
            if m:
                kind = m.group(2) or m.group(3)
                chosen[(kind, int(m.group(4)), m.group(5))] = (n, "draft" if m.group(2) else "")
        names = {t["id"]: t["name"] for t in self.pkg.tables}
        for (kind, table, rest), (n, ns) in sorted(chosen.items()):
            if table not in self.ids.tables:
                continue                          # the table was deleted before the copy was made
            lost = set()
            doc = self.pkg.json(n)
            if kind == "conditional_rollups":
                doc = self._known_rollups(doc, lost)
            doc = self.ids.rewrite(doc, lost, self.ids.by_table.get(table))
            if isinstance(doc, dict):
                doc.pop("_rev", None)
            self._write(self._path(*([ns] if ns else []), kind, "%d%s.json" % (self.ids.tables[table], rest)), doc)
            if kind == "field_meta" and isinstance(doc, dict):   # T2256: roles arriving with a copy
                from .access_audit import field_roles_changed
                field_roles_changed(getattr(self.ops, "tenant", None), self.ids.tables[table], {},
                                    doc.get("fields"), getattr(self.ops, "login", None))
            self._lost(lost, "%s (%s)" % (names[table], kind.replace("_", " ")))

    def _known_rollups(self, doc, lost):
        """T2675: the entries of a rollup file whose fields all came with the copy. The
        others are left out and their fields are in the report."""
        doc = normalize_rollups(doc)
        kept = []
        for r in doc["rollups"]:
            if r["kind"] == "count":
                r["targetFieldId"] = None          # a count shows no field
            keys = [r["fieldId"], r["linkFieldId"], r["targetFieldId"], *(k.get("fieldId") for k in r.get("sort") or [])]
            todo = [r["filter"]]
            while todo:
                for c in todo.pop()["conditions"]:
                    if c.get("type") == "group":
                        todo.append(c)
                    else:
                        keys.append(c["field"])
            gone = {int(k[6:]) for k in keys if k} - set(self.ids.fields)
            if gone:
                lost.update(("field", f) for f in gone)
            else:
                kept.append(r)
        return {**doc, "rollups": kept}

    def _menu(self):
        sections = []
        for s in self._sections():
            if s.get("system"):
                continue
            s = self.ids.rewrite(s, set())
            s["id"] = self.ops.new_page_id()
            for x in s.get("subs") or []:
                if isinstance(x, dict):
                    x["id"] = self.ids.pages.get(x.get("id"), x.get("id"))
            s["subs"] = [x for x in s.get("subs") or [] if isinstance(x, dict)
                         and (x.get("url") or x.get("id") in self.ids.pages.values())]
            if s["subs"]:
                sections.append(s)
        if sections:
            self.j["sections"] = [s["id"] for s in sections]
            self._save(self.j)
            look = self.pkg.optional("interfaces/draft/sidebar_config/full_config.json", {}) or {}
            self.j["look"] = self.ops.add_sections(self.root, sections, look)
            self._save(self.j)

    def _settings(self):
        """Who sees the new tables. The role names of the copy are taken only by a company
        that has not set its own; otherwise "role1" may be somebody else here."""
        theirs = (self.pkg.optional("settings/settings.json", {}) or {}).get("roles") or {}
        if not self.ops.adopt_roles(theirs, self.j, self._save):
            self.note("roles_differ")
            return
        access = (self.pkg.optional("settings/table_access.json", {}) or {}).get("tables") or {}
        rules = self.pkg.optional("settings/row_scope.json", {}) or {}
        scope, people = rules.get("tables") or {}, self.ids.rewrite(rules.get("identity") or {}, set())
        if people.get("tableId") in self.ids.tables.values() and people.get("emailField"):
            self.ops.adopt_people_table(people["tableId"], people["emailField"], self.j, self._save)
        lost = set()
        for t in self.pkg.tables:
            old, new = t["id"], self.ids.tables.get(t["id"])
            if new is None:
                continue
            named = {f["name"]: self.ids.links[f["id"]] for f in t["fields"] if f["id"] in self.ids.links}
            complete = True
            # the row rules first: a table must not open before its rules are in place
            for role, tree in (scope.get(str(old)) or {}).items():
                gone = set()
                tree = self.ids.rewrite(tree, gone, named)
                if any(what == "record" for what, _ in gone):
                    # T2694: not the rule somebody set. The table stays for owners.
                    self.note("rule_record_missing", "%s / %s" % (t["name"], role))
                    complete = False
                    continue
                lost |= gone
                self.ops.set_row_rule(new, role, tree)
            if complete:
                self.ops.set_table_roles(new, access.get(str(old)) or [])
        self._lost(lost, "row rules")
        # T2680: the switch "What a role sees", when the copy had it on
        boundary = self.pkg.optional("settings/widget_boundary.json", {})
        if isinstance(boundary, dict) and boundary.get("panel") is True:
            self.note("boundary_on" if self.ops.adopt_boundary(self.j, self._save) else "boundary_off")

    def _comments(self):
        rows = []
        for c in self.pkg.optional("data/comments.json", []):
            table, row = self.ids.tables.get(c["table_id"]), self.ids.rows.get(c["table_id"], {}).get(c["row_id"])
            if table and row:
                rows.append({**c, "table_id": table, "row_id": row})
        if rows:
            self.ops.add_comments(rows)
        rules = []
        for r in self.pkg.optional("settings/notification_rules.json", []):
            table, field = self.ids.tables.get(r["table_id"]), self.ids.fields.get(r["date_field_id"])
            if table and field:
                rules.append({**r, "table_id": table, "date_field_id": field, "active": False,
                              "recipient": self._text_id(r.get("recipient"))})
        if rules:
            self.ops.add_rules(rules)
            self.note("rules_off", str(len(rules)))

    def _text_id(self, v):
        return self.ids.rewrite(v, set()) if isinstance(v, str) else v

    def _people(self):
        if self.strangers:
            self.note("people_unknown", str(self.strangers))
        here = {e.lower() for e in self.ops.logins()}
        for u in self.pkg.optional("settings/users.json", []):
            if u.get("active") and (u.get("email") or "").lower() not in here:
                self.note("invite", u["email"])
        for w in self.pkg.manifest.get("webhooks_removed") or []:
            self.note("webhook", w.get("file", "").rsplit("/", 1)[-1].removesuffix(".json"))


# ── undo ─────────────────────────────────────────────────────────────────────

def undo(journal, ops, root):
    """Remove exactly what the journal names. -> what could not be removed."""
    left = []

    def attempt(what, fn):
        try:
            fn()
        except Exception as e:  # noqa: BLE001 -- named in the result; the rest is still attempted
            left.append("%s (%s)" % (what, type(e).__name__))
    from .copy_automations_import import undo as undo_automations
    left += undo_automations(journal, ops)          # first: they point at the tables below
    if journal.get("sections"):
        attempt("menu", lambda: ops.remove_sections(root, journal["sections"], journal.get("look") or []))
    for rel in journal.get("files") or []:
        attempt(rel, lambda rel=rel: _remove(root, rel))
        if rel.startswith("draft" + os.sep):       # published meanwhile: the same new name in live
            attempt(rel, lambda rel=rel: _remove(root, "live" + rel[5:]))
    if journal.get("peopleSet"):
        attempt("people", lambda: ops.forget_people_table(journal["peopleSet"]))
    tables = list(journal.get("tables") or [])
    pending = journal.get("pendingTable")
    if pending:                       # an answer that never came: the table may exist
        attempt("table " + pending["name"], lambda: tables.extend(
            t["id"] for t in ops.list_tables() if t["id"] > pending["floor"] and t["name"] == pending["name"]
            and t["id"] not in tables))
    attempt("comments", lambda: ops.remove_rows_of(tables))
    for t in reversed(tables):
        attempt("table %d" % t, lambda t=t: ops.delete_table(t))
    if journal.get("boundarySet"):
        attempt("what a role sees", ops.forget_boundary)
    if journal.get("rolesBefore") is not None:
        attempt("roles", lambda: ops.restore_roles(journal["rolesBefore"]))
    return left


def _remove(root, rel):
    path = os.path.realpath(os.path.join(root, rel))
    if not path.startswith(os.path.realpath(root) + os.sep):
        raise ValueError("outside the company's folder")
    if os.path.exists(path):
        os.remove(path)
