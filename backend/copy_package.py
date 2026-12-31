# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2436 -- one snapshot of a company as one ZIP, written to a stream.

    manifest.json   what is inside: rows per table, sha256 of every file, what is missing
    README.txt      the same for a person
    schema.json     tables, fields with every parameter, select options, links
    data/           each table twice: .csv for Excel, .jsonl with nothing lost (row ids,
                    option ids, link ids); comments.json
    interfaces/     pages, record layouts, forms, menu (live and draft), field settings
    settings/       roles, access rules, users (no passwords), notification rules
    automations/    every automation: trigger, steps, branches, loops, formulas (T2632,
                    copy_automations.py), without the keys, tokens, passwords and trigger
                    addresses that can be recognised (copy_secrets.py).
    files/          the attachments, under the name the data uses; index.csv has the names
                    people gave them

The stream is the encryption (age_crypt.AgeWriter), so nothing readable is ever on the
disk. Everything comes from the snapshot's frozen schema, so all of it is one moment.

ISOLATION. A snapshot taken before T2429 holds the table and field names of EVERY
company on the server. So nothing here trusts the schema's contents: tables come from
the company's own databases minus the hidden ones, and fields, options and links only
from those tables (scripts/test_copy_package.py plants a second company to prove it).
"""
from __future__ import annotations

import csv
import datetime
import hashlib
import io
import json
import re
import zipfile

from psycopg2 import sql

from . import sql_ident as _sid
from .copy_freeze import FILES_TABLE, has_files, read_files

FORMAT = 1
_BATCH = 1000
_SAFE_FILE = re.compile(r"[^/\\\x00-\x1f]{1,255}")
_WORD = re.compile(r"[^\s\"']+")
_HTTP = re.compile(r"https?://", re.I)
_HOOK = re.compile(r"/webhook(?:-test)?/", re.I)

NOT_INCLUDED = (
    "Passwords, two-factor sign-in, API tokens and keys: set them again after a restore.",
    "Values of password fields.",
    "Addresses of webhooks in buttons: each one works like a password. The manifest lists the buttons. "
    "An address written in a record or in a formula stays in the tables.",
    "Public links and public forms that were already sent out.",
    "Keys, tokens, passwords and secret addresses recognised inside automations: fill them in again. The manifest lists each one.",
    "The change history of records, the run history of automations, and conversations with the AI assistant.",
)


class CopyError(RuntimeError):
    """The copy cannot be made; the message is for the person who asked."""


NOT_OURS = "This file is not a copy made by edablo, or it is damaged."


def check_packing(infos):
    """T2734: only the two kinds a copy is written with; others are unpacked in blocks of any size."""
    if any(i.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED) for i in infos):
        raise CopyError(NOT_OURS)


def check_numbers(tables):
    """T2734: one number is one table, or one field."""
    for ids in ([t["id"] for t in tables], [f["id"] for t in tables for f in t["fields"]]):
        if len(set(ids)) != len(ids):
            raise CopyError(NOT_OURS)
    return tables


# ── the zip ──────────────────────────────────────────────────────────────────

class Zip:
    """zipfile on a write-only stream, keeping sha256 and size of every entry."""

    def __init__(self, out):
        self.z = zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, allowZip64=True)
        self.entries = {}

    def open(self, name, stored=False):
        return _Entry(self, name, stored)

    def put(self, name, data):
        with self.open(name) as e:
            e.write(data if isinstance(data, bytes) else data.encode("utf-8"))


class _Entry:
    def __init__(self, owner, name, stored):
        if name in owner.entries:
            raise CopyError("two parts of the copy have the same name: " + name)
        info = zipfile.ZipInfo(name, datetime.datetime.now().timetuple()[:6])
        info.compress_type = zipfile.ZIP_STORED if stored else zipfile.ZIP_DEFLATED
        info.external_attr = 0o600 << 16
        self.owner, self.name, self.sha, self.size = owner, name, hashlib.sha256(), 0
        self.f = owner.z.open(info, "w", force_zip64=True)

    def write(self, data):
        self.f.write(data)
        self.sha.update(data)
        self.size += len(data)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, *_):
        self.f.close()
        self.owner.entries[self.name] = {"sha256": self.sha.hexdigest(), "bytes": self.size}


# ── reading the frozen schema ────────────────────────────────────────────────

def _dicts(cur, query, params=()):
    cur.execute(query, params)
    names = [d[0] for d in cur.description]
    return [dict(zip(names, r)) for r in cur.fetchall()]


def _tables_in(cur, schema):
    cur.execute("SELECT table_name FROM information_schema.tables WHERE table_schema = %s", (schema,))
    return {r[0] for r in cur.fetchall()}


def load_schema(cur, schema, app_ids, hidden):
    """The company's tables with their fields, options and parameters."""
    present = _tables_in(cur, schema)
    S = sql.Identifier(schema)
    tables = [t for t in _dicts(cur, sql.SQL(
        "SELECT * FROM {}.database_table WHERE database_id = ANY(%s) AND NOT trashed "
        'ORDER BY database_id, "order", id').format(S), (list(app_ids),))
        if t["id"] not in hidden and _sid.tbl(t["id"]) in present]
    ids = [t["id"] for t in tables]
    fields = _dicts(cur, sql.SQL(
        "SELECT f.*, ct.model AS kind FROM {}.database_field f "
        "JOIN public.django_content_type ct ON ct.id = f.content_type_id "
        'WHERE f.table_id = ANY(%s) AND NOT f.trashed ORDER BY f."primary" DESC, f."order", f.id').format(S), (ids,))
    by_id = {f["id"]: f for f in fields}
    for f in fields:
        f["kind"] = f["kind"].removesuffix("field")
        f["params"], f["options"] = {}, []
    cur.execute("SELECT table_name, column_name FROM information_schema.columns WHERE table_schema = %s "
                "AND column_name IN ('field_ptr_id', 'formulafield_ptr_id')", (schema,))
    pointers = {}
    for table, col in cur.fetchall():
        pointers[table] = min(col, pointers.get(table, col))     # field_ptr_id first
    if not pointers:
        raise CopyError("This snapshot is too old to be downloaded: it does not hold the settings of the fields.")
    for table, col in sorted(pointers.items()):
        for row in _dicts(cur, sql.SQL("SELECT * FROM {}.{} WHERE {} = ANY(%s)").format(
                S, sql.Identifier(table), sql.Identifier(col)), (list(by_id),)):
            by_id[row.pop(col)]["params"].update(row)
    for o in _dicts(cur, sql.SQL("SELECT * FROM {}.database_selectoption WHERE field_id = ANY(%s) "
                                 'ORDER BY field_id, "order", id').format(S), (list(by_id),)):
        by_id[o["field_id"]]["options"].append({k: o[k] for k in ("id", "value", "color", "order")})
    for t in tables:
        t["fields"] = [f for f in fields if f["table_id"] == t["id"]]
    return tables


_FIELD_KEYS = ("id", "name", "kind", "primary", "order", "description", "read_only", "params", "options")


def schema_doc(tables):
    return {"tables": [{"id": t["id"], "database_id": t["database_id"], "name": t["name"], "order": t["order"],
                        "fields": [{k: f.get(k) for k in _FIELD_KEYS} for f in t["fields"]]} for t in tables]}


class Reader:
    """Rows of the frozen tables, raw (for .jsonl) and as text (for .csv)."""

    def __init__(self, conn, schema, tables):
        self.conn, self.schema, self.tables = conn, schema, {t["id"]: t for t in tables}
        self.warnings, self._names, self._many = [], {}, {}
        with conn.cursor() as cur:
            self.present = _tables_in(cur, schema)
            cur.execute("SELECT table_name, column_name FROM information_schema.columns "
                        "WHERE table_schema = %s AND table_name LIKE 'database\\_table\\_%%'", (schema,))
            self.columns = {}
            for table, col in cur.fetchall():
                self.columns.setdefault(table, set()).add(col)

    def _junction(self, f):
        """(table, row column, value column, linked table or None) or None."""
        if f["kind"] == "linkrow":
            p = f["params"]
            if not p.get("link_row_relation_id") or not p.get("link_row_table_id"):
                return None
            src, dst = _sid.link_relation_cols(f["table_id"], p["link_row_table_id"], f["id"],
                                               p.get("link_row_related_field_id"))
            return _sid.rel(p["link_row_relation_id"]), src, dst, p["link_row_table_id"]
        if f["kind"] == "multipleselect":
            return (_sid.mselect(f["id"]), *_sid.mselect_cols(f["id"], f["table_id"]), None)
        if f["kind"] == "multiplecollaborators":
            return (_sid.mcollab(f["id"]), *_sid.mcollab_cols(f["id"], f["table_id"]), None)
        return None

    def many(self, f):
        """{row id: [ids]} of a link, multiple select or collaborator field; None when
        the field is an ordinary column."""
        if f["id"] in self._many:
            return self._many[f["id"]]
        out, j = None, self._junction(f)
        if j:
            table, src, dst, linked = j
            out = {}
            if table not in self.present:
                self.warnings.append("The values of the field %d (table %d) are not in this snapshot."
                                     % (f["id"], f["table_id"]))
            else:
                live = sql.SQL("")
                if linked in self.tables:      # a link to a deleted row shows as no link
                    live = sql.SQL(" JOIN {}.{} t ON t.id = j.{} AND NOT t.trashed").format(
                        *map(sql.Identifier, (self.schema, _sid.tbl(linked), dst)))
                with self.conn.cursor() as cur:
                    cur.execute(sql.SQL("SELECT j.{}, j.{} FROM {}.{} j{} ORDER BY j.id").format(
                        *map(sql.Identifier, (src, dst, self.schema, table)), live))
                    for row, value in cur.fetchall():
                        out.setdefault(row, []).append(value)
        self._many[f["id"]] = out
        return out

    def rows(self, t):
        """Yield (row, {field id: raw value}) of every row that is not deleted."""
        have = self.columns.get(_sid.tbl(t["id"]), set())
        meta = [c for c in ("id", "order", "created_on", "updated_on", "created_by_id",
                            "last_modified_by_id") if c in have]
        plain = [f for f in t["fields"] if f["kind"] != "password" and _sid.col(f["id"]) in have]
        many = [(f, self.many(f)) for f in t["fields"]]
        many = [(f, m) for f, m in many if m is not None]
        with self.conn.cursor(name="copy_rows") as cur:
            cur.itersize = _BATCH
            cur.execute(sql.SQL('SELECT {} FROM {}.{} WHERE NOT trashed ORDER BY "order", id').format(
                sql.SQL(", ").join(sql.Identifier(c) for c in meta + [_sid.col(f["id"]) for f in plain]),
                sql.Identifier(self.schema), sql.Identifier(_sid.tbl(t["id"]))))
            for r in cur:
                row = dict(zip(meta, r))
                values = {f["id"]: v for f, v in zip(plain, r[len(meta):])}
                for f, m in many:
                    values[f["id"]] = m.get(row["id"], [])
                yield row, values

    def names(self, table_id):
        """{row id: text of the primary field} of a linked table."""
        if table_id not in self._names:
            t, out = self.tables.get(table_id), {}
            self._names[table_id] = out       # before the loop: two tables may link to each other
            if t and t["fields"]:
                first = t["fields"][0]
                have = _sid.col(first["id"]) in self.columns.get(_sid.tbl(table_id), set())
                if have and first["kind"] != "password":
                    with self.conn.cursor() as cur:
                        cur.execute(sql.SQL("SELECT id, {} FROM {}.{} WHERE NOT trashed").format(
                            *map(sql.Identifier, (_sid.col(first["id"]), self.schema, _sid.tbl(table_id)))))
                        for rid, v in cur.fetchall():
                            out[rid] = self.text(first, v)
        return self._names[table_id]

    def text(self, f, v):
        """One value the way a person reads it."""
        if v is None:
            return ""
        if f["kind"] == "linkrow":
            names = self.names(f["params"].get("link_row_table_id"))
            return ", ".join(str(names.get(i) or "#%s" % i) for i in v)
        if f["kind"] in ("singleselect", "multipleselect"):
            names = {o["id"]: o["value"] for o in f["options"]}
            return ", ".join(str(names.get(i, i)) for i in (v if isinstance(v, list) else [v]))
        return _plain(v)


def _plain(v):
    if v is None:
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, list):
        return ", ".join(_plain(x) for x in v)
    if isinstance(v, dict):
        return _plain(next((v[k] for k in ("visible_name", "value", "name", "url") if v.get(k) is not None),
                           v.get("id")))
    if isinstance(v, (datetime.datetime, datetime.date)):
        return v.isoformat(*(() if not isinstance(v, datetime.datetime) else (" ", "seconds")))
    return str(v)


def _raw(v):
    """json.dumps default: exact, as text (a float would round a price)."""
    if isinstance(v, (datetime.datetime, datetime.date)):
        return v.isoformat()
    if isinstance(v, datetime.timedelta):
        return v.total_seconds()
    return str(v)


# ── the parts ────────────────────────────────────────────────────────────────

def _slug(name):
    import unicodedata
    plain = unicodedata.normalize("NFKD", (name or "").replace("ł", "l").replace("Ł", "L"))
    return re.sub(r"[^A-Za-z0-9]+", "-", plain.encode("ascii", "ignore").decode()).strip("-")[:60] or "table"


def _as_files(v):
    if isinstance(v, str):
        try:
            v = json.loads(v)
        except ValueError:
            return []
    return [x for x in v if isinstance(x, dict) and x.get("name")] if isinstance(v, list) else []


def write_table(z, reader, t, files):
    """Both forms of one table. Collects attachments into `files`. -> number of rows."""
    from .router_export import _csv_safe      # T2411: a cell Excel would run as a formula
    base = "data/%d-%s" % (t["id"], _slug(t["name"]))
    n = 0
    with z.open(base + ".jsonl") as out:
        for row, values in reader.rows(t):
            for f in t["fields"]:
                if f["kind"] == "file":
                    for x in _as_files(values.get(f["id"])):
                        files.setdefault(x["name"], []).append(
                            (t["id"], row["id"], f["id"], x.get("visible_name") or x["name"], x.get("size") or 0))
            row["fields"] = {_sid.col(k): v for k, v in values.items()}
            out.write((json.dumps(row, ensure_ascii=False, default=_raw) + "\n").encode("utf-8"))
            n += 1
    shown = [f for f in t["fields"] if f["kind"] != "password"]
    with z.open(base + ".csv") as out:
        def line(cells):
            buf = io.StringIO()
            csv.writer(buf).writerow([_csv_safe(c) for c in cells])
            out.write(buf.getvalue().encode("utf-8"))
        out.write(b"\xef\xbb\xbf")            # Excel reads UTF-8 only with this mark
        line(["id"] + [f["name"] for f in shown])
        for row, values in reader.rows(t):
            line([str(row["id"])] + [reader.text(f, _as_files(values.get(f["id"])) if f["kind"] == "file"
                                                 else values.get(f["id"])) for f in shown])
    return {"id": t["id"], "name": t["name"], "rows": n, "file": base}


def _has_webhook(text):
    """An address with /webhook/ or /webhook-test/ in its path. T2734: word by word, so the
    time grows with the length of the text and not with its square."""
    for w in _WORD.finditer(text):
        start = _HTTP.search(text, w.start(), w.end())
        if start and _HOOK.search(text, start.end(), w.end()):
            return True
    return False


def without_webhooks(doc, where=""):
    """(the document without webhook addresses, [where they were])."""
    if isinstance(doc, dict):
        out, gone = {}, []
        for k, v in doc.items():
            out[k], g = without_webhooks(v, f"{where}/{k}")
            gone += g
        return out, gone
    if isinstance(doc, list):
        done = [without_webhooks(v, f"{where}/{i}") for i, v in enumerate(doc)]
        return [d for d, _ in done], [g for _, gs in done for g in gs]
    if isinstance(doc, str) and _has_webhook(doc):
        return "", [where]
    return doc, []


def write_panel_files(z, cur, schema):
    """Pages, layouts, settings, comments, automations. -> (how many, webhooks taken out,
    names of the pictures the pages show, what the manifest says about the automations)."""
    from .file_tokens import config_file_names
    from . import copy_automations as autos
    n, gone, pictures, flows = 0, [], set(), {}
    for path, content in read_files(cur, schema):
        if path.startswith("automations/"):
            content = flows[path] = autos.again(path, content)
        if path.startswith("interfaces/") and path.endswith(".json") and b"webhook" in content.lower():
            try:
                doc, g = without_webhooks(json.loads(content))
            except ValueError as e:
                raise CopyError("a page file cannot be read: " + path) from e
            if g:
                content = json.dumps(doc, ensure_ascii=False, indent=2).encode("utf-8")
                gone += [{"file": path, "at": w} for w in g]
        if path.startswith("interfaces/") and path.endswith(".json") and b'"fileName"' in content:
            config_file_names(json.loads(content), pictures)
        z.put(path, content)
        n += 1
    index = json.loads(flows["automations/index.json"]) if "automations/index.json" in flows else None
    return n, gone, pictures, autos.manifest_part(index, flows)


def write_index(z, files):
    """Which record each attachment belongs to, and the name people gave it."""
    with z.open("files/index.csv") as out:
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["file", "name", "table_id", "row_id", "field_id"])
        from .router_export import _csv_safe
        for name, uses in sorted(files.items()):
            for tid, rid, fid, visible, _size in uses:
                w.writerow([_csv_safe(name), _csv_safe(visible), tid, rid, fid])
        out.write(b"\xef\xbb\xbf" + buf.getvalue().encode("utf-8"))


def write_attachments(z, files, fetch, progress):
    """`fetch(name)` yields the bytes of one attachment, or returns None when the file
    no longer exists. -> names that are missing."""
    missing = []
    for i, name in enumerate(sorted(files)):
        progress("files", i, len(files))
        chunks = fetch(name) if _SAFE_FILE.fullmatch(name) and name not in (".", "..") else None
        if chunks is None:
            missing.append(name)
            continue
        with z.open("files/" + name, stored=True) as e:
            for c in chunks:
                e.write(c)
    progress("files", len(files), len(files))
    return missing


def people(cur, app_ids):
    """Names behind the user ids in created_by, last_modified_by and collaborator
    fields: the members of the company's own workspace, nobody else."""
    cur.execute("SELECT DISTINCT u.id, u.first_name, u.email FROM public.auth_user u "
                "JOIN public.core_workspaceuser w ON w.user_id = u.id "
                "JOIN public.core_application a ON a.workspace_id = w.workspace_id "
                "WHERE a.id = ANY(%s) ORDER BY u.id", (list(app_ids),))
    return [{"id": i, "name": n, "email": e} for i, n, e in cur.fetchall()]


def readme(m):
    flows = m.get("automations") or {"included": False, "left_out": []}
    lines = ["COPY OF YOUR EDABLO", "",
             "Company: %s" % m["tenant"], "State of: %s" % m["snapshot_at"],
             "Tables: %d, rows: %d, attachments: %d" % (len(m["tables"]), sum(t["rows"] for t in m["tables"]),
                                                        m["attachments"]["count"]), "",
             "data/        your tables. Open the .csv files in Excel. The .jsonl files hold the same rows with",
             "             every id, for putting the data back.",
             "files/       attachments. index.csv says which record each one belongs to and its original name.",
             "interfaces/  pages, record layouts, forms and the menu.",
             "settings/    roles, access rules, users, notification rules.",
             *(["automations/ your automations: trigger, steps, conditions, formulas. Put back, they are switched off."]
               if flows["included"] else []),
             "schema.json  tables and fields with their settings and formulas.",
             "manifest.json  the list of everything, with a checksum of each file.", "", "NOT in this copy:"]
    lines += ["- " + x for x in NOT_INCLUDED]
    if flows["included"]:           # T2636: say what the cleaning cannot do
        lines += ["  A secret that looks like ordinary text (a short code, a password inside a sentence) cannot be recognised",
                  "  and is still in the files of the folder automations/. Look through them before you give the copy to anyone."]
    if not m["interfaces_included"]:
        lines += ["- Pages, layouts and settings: this snapshot holds rows and fields only."]
    if not flows["included"]:
        lines = [x for x in lines if not x.startswith("- Keys, tokens, passwords and secret addresses recognised inside automations")]
        lines += ["- Automations: this snapshot was made before automations were saved with it, or they could not be",
                  "  read at that moment, so it holds none.",
                  "  The automations of today are not put into a copy of an earlier day."]
    elif flows["left_out"]:
        lines += ["", "LEFT OUT OF THE AUTOMATIONS (fill these in again; manifest.json has the same list):"]
        lines += ["- %s, step %s: %s" % (x.get("automation"), x.get("step"), x.get("setting")) for x in flows["left_out"][:200]]
    if not m["attachments"]["included"]:
        lines += ["- Attachments: they are separate files, in the folder `files` next to this copy."]
    if m["warnings"] or m["attachments"]["missing"]:
        lines += ["", "PLEASE NOTE:"] + ["- " + w for w in m["warnings"]]
        if m["attachments"]["missing"]:
            lines += ["- %d attachment(s) no longer exist on the server; manifest.json names them."
                      % len(m["attachments"]["missing"])]
    return "\r\n".join(lines) + "\r\n"


def build(conn, out, *, schema, tenant_id, app_ids, hidden, snapshot_at, fetch, with_files=True,
          progress=lambda stage, done, total: None, check_space=lambda need: None, on_files=lambda sizes: None,
          version="", owned=lambda names: set()):
    """Write the whole package to `out`. -> the manifest. Any failure raises: a copy is
    complete or it does not exist. `owned(names)`: which page pictures belong to this
    company -- a name typed into a page file proves nothing (T2434)."""
    with conn.cursor() as cur:
        tables = load_schema(cur, schema, app_ids, set(hidden))
        if not tables:
            raise CopyError("There are no tables to copy.")
        with_panel = has_files(cur, schema)
        members = people(cur, app_ids)
    reader, files, z = Reader(conn, schema, tables), {}, Zip(out)
    z.put("schema.json", json.dumps(schema_doc(tables), ensure_ascii=False, default=_raw, indent=1))
    z.put("data/people.json", json.dumps(members, ensure_ascii=False, indent=1))
    done = []
    for i, t in enumerate(tables):
        progress("tables", i, len(tables))
        done.append(write_table(z, reader, t, files))
    panel, hooks, pictures = 0, [], []
    from .copy_automations import manifest_part
    flows = manifest_part(None)
    if with_panel:
        with conn.cursor() as cur:
            panel, hooks, shown, flows = write_panel_files(z, cur, schema)
        pictures = sorted(owned(shown)) if shown else []       # noqa: collation -- media ids
        for name in pictures:
            files.setdefault(name, []).append(("", "", "", name, 0))
    sizes = {name: max(u[4] for u in uses) for name, uses in files.items()}
    total = sum(sizes.values())
    write_index(z, files)
    on_files(sizes)
    missing = []
    if with_files:
        check_space(total)
        missing = write_attachments(z, files, fetch, progress)
    manifest = {
        "format": FORMAT, "edablo_version": version, "tenant": tenant_id, "snapshot_at": snapshot_at,
        "created_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
        "databases": list(app_ids), "tables": done, "interfaces_included": with_panel, "panel_files": panel,
        "attachments": {"included": with_files, "count": len(files), "bytes": total, "missing": missing,
                        "pictures": pictures},
        "password_fields": [f["id"] for t in tables for f in t["fields"] if f["kind"] == "password"],
        "webhooks_removed": hooks, "automations": flows, "warnings": reader.warnings, "not_included": list(NOT_INCLUDED),
    }
    z.put("README.txt", readme(manifest))
    manifest["files"] = dict(z.entries)
    z.put("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=1))
    z.z.close()
    return manifest


__all__ = ["FORMAT", "FILES_TABLE", "CopyError", "build"]
