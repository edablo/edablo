#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2436 -- the encrypted copy of a whole company.

  A. age: what is written opens with the key; a wrong key, a changed byte, a file cut at
     a chunk boundary and a bad public key are refused.
  B. interface files: the allowlist (no .bak, .history, ai.json, symlinks).
  C. webhook addresses leave the page files and are listed.
  D. the routes: owner only (designer 403), not reachable with any token.
     A `backup` token reaches four reads of the whole application.
  E. (real Postgres, EDABLO_TEST_PG_DSN) a whole package from a snapshot: rows as in the
     manifest, checksums, links / selects / collaborators / files in both forms, trashed
     and hidden tables out, password values out, and NOTHING of a second company, also
     from an old snapshot that holds the metadata of everybody. Then the key, the job
     the list of copies, and the daily copy:
     made once, quiet hours, its attachments kept apart by company, one reminder.
     The mail about a copy made by hand (T2563): ready, failed, after a restart, once each.

E needs a THROWAWAY database (it drops schemas public, panel and snap_*):
  docker run -d --rm --name t2436pg -e POSTGRES_PASSWORD=x -p 127.0.0.1:55436:5432 postgres:17
  EDABLO_TEST_PG_DSN="host=127.0.0.1 port=55436 user=postgres password=x dbname=postgres" \\
    python3 backend/scripts/test_copy_package.py
"""
import csv
import hashlib
import io
import json
import os
import sys
import tempfile
import types
import zipfile

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from backend import age_crypt as age  # noqa: E402
from backend import copy_freeze as fz  # noqa: E402
from backend import copy_mail  # noqa: E402
from backend import copy_package as cp  # noqa: E402
from backend import personal_tokens as pt  # noqa: E402
from backend import router_copies as rc  # noqa: E402

FAILS = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else " -- %s" % (detail,)))
    if not cond:
        FAILS.append(name)


def refused(fn, exc):
    try:
        fn()
    except exc:
        return True
    return False


# ── A ────────────────────────────────────────────────────────────────────────
SECRET, PUBLIC = age.new_identity()


def seal(data, step=70_001):
    buf = io.BytesIO()
    w = age.AgeWriter(buf, PUBLIC)
    for i in range(0, len(data), step):
        w.write(data[i:i + step])
    w.close()
    return buf.getvalue()


def unseal(blob, secret=SECRET):
    return b"".join(age.decrypt(io.BytesIO(blob), secret))


for size in (0, 1, age.CHUNK - 1, age.CHUNK, age.CHUNK + 1, 3 * age.CHUNK, 200_003):
    data = os.urandom(size)
    check("age round trip, %d bytes" % size, unseal(seal(data)) == data)
blob = seal(b"x" * (3 * age.CHUNK))
check("age: another key is refused", refused(lambda: unseal(blob, age.new_identity()[0]), age.AgeError))
check("age: a changed byte is refused", refused(
    lambda: unseal(blob[:-5] + bytes([blob[-5] ^ 1]) + blob[-4:]), age.AgeError))
check("age: cut at a chunk boundary is refused", refused(lambda: unseal(blob[:-(age.CHUNK + 16)]), age.AgeError))
check("age: plaintext is not in the file", b"x" * 64 not in blob)
for bad in ("", "age1", PUBLIC[:-1] + ("q" if PUBLIC[-1] != "q" else "p"), SECRET, age._bech32_encode("age", bytes(32))):
    check("age: bad public key refused (%s...)" % bad[:8], refused(lambda b=bad: age.check_recipient(b), age.AgeError))

# ── B ────────────────────────────────────────────────────────────────────────
TMP = tempfile.mkdtemp(prefix="t2436-")


def touch(rel, text="{}"):
    p = os.path.join(TMP, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w") as f:
        f.write(text)


HOOK = "https://n8n.example.com/webhook/s3cr3t-id"
for rel in ("live/page_configs/home.json", "draft/page_configs/home.json", "live/record_layouts/11.json",
            "live/sidebar_config/full_config.json", "live/sidebar_config/logo.png", "field_meta/11.json",
            "raw_views/11.json", "tenant_settings/settings.json", "tenant_settings/row_scope.json", "avatars/ann.jpg"):
    touch(rel)
touch("live/page_configs/btn.json", json.dumps([{"action": {"kind": "webhook", "url": HOOK}, "label": "Go"}]))
touch("live/page_configs/pic.json", json.dumps({"image": {"fileName": "pic_33.png"}, "tabs": [{"fileName": "foreign_44.png"}]}))
OUT = ("live/page_configs/home.json.bak-1", "live/page_configs/.history/home/1.json", "versions/1/page_configs/a.json",
       "_backup_x/live/page_configs/a.json", "tenant_settings/ai.json", "tenant_settings/keys.json",
       "tenant_settings/settings.json.bak", "live/other/a.json", "live/page_configs/.hidden.json")
for rel in OUT:
    touch(rel, '"OUTSIDE"')
os.symlink("/etc/hostname", os.path.join(TMP, "live/page_configs/link.json"))
got = {a for a, _ in fz.interface_files(TMP)}
check("interfaces: what belongs is in", {"interfaces/live/page_configs/home.json", "interfaces/draft/page_configs/home.json",
      "interfaces/live/sidebar_config/logo.png", "interfaces/field_meta/11.json", "settings/row_scope.json",
      "interfaces/avatars/ann.jpg"} <= got, got)
check("interfaces: exactly the twelve files, nothing else", len(got) == 12, sorted(got))

# ── C ────────────────────────────────────────────────────────────────────────
doc, gone = cp.without_webhooks([{"action": {"url": HOOK, "label": "Go"}}, {"url": "https://example.com/page"}])
check("webhooks: the address is gone and its place is listed", gone == ["/0/action/url"] and HOOK not in json.dumps(doc), gone)
check("webhooks: an ordinary address stays", doc[1]["url"] == "https://example.com/page")

# ── D ────────────────────────────────────────────────────────────────────────
from fastapi import HTTPException  # noqa: E402


def who(role, designer=False):
    return {"tenant_id": "acme", "session": {"login": "a@b.c"}, "user": {"role": role, "roles": [role], "designer": designer}}


def status(fn):
    try:
        fn()
    except HTTPException as e:
        return e.status_code
    return 200


calls = {
    "overview": lambda c: rc.overview(current=c),
    "begin_key": lambda c: rc.begin_key(rc.KeyRequest(recipient=PUBLIC, password="x"), current=c),
    "confirm_key": lambda c: rc.confirm_key(rc.ConfirmRequest(answer="x"), current=c),
    "make_copy": lambda c: rc.make_copy(rc.CopyRequest(), current=c),
    "download": lambda c: rc.download(1, None, current=c),
    "delete_copy": lambda c: rc.delete_copy(1, current=c),
    "save_daily": lambda c: rc.save_daily(rc.DailyRequest(enabled=True, hour=20, tz="Europe/Warsaw"), current=c),
    "make_token": lambda c: rc.make_token(rc.ComputerRequest(), current=c),
    "ready": lambda c: rc.ready(current=c),
    "attachments": lambda c: rc.attachments(1, current=c),
    "attachment": lambda c: rc.attachment(1, "a.pdf", current=c),
}
_proof, _made = rc.prove_identity, []
rc._owner, _own = lambda c: ("acme", "a@b.c"), rc._owner
_mint, pt.mint = pt.mint, lambda *a, **k: _made.append(a) or (1, "t")
_info, rc.store.key_info = rc.store.key_info, lambda t: {"recipient": PUBLIC}


def _refuse(current, password, code):
    if password != "mine":
        raise HTTPException(403, "no")


rc.prove_identity = _refuse
check("T2713: a new computer for the daily copies asks for the password",
      status(lambda: rc.make_token(rc.ComputerRequest(), current=who("owner"))) == 403 and not _made)
check("...and gets its token with it",
      status(lambda: rc.make_token(rc.ComputerRequest(own_password="mine"), current=who("owner"))) == 200 and len(_made) == 1)
rc.prove_identity, rc._owner, pt.mint, rc.store.key_info = _proof, _own, _mint, _info
check("every route is in this test", {r.endpoint.__name__ for r in rc.router.routes} == set(calls))
for name, fn in calls.items():
    check("%s: a designer gets 403" % name, status(lambda: fn(who("role1", True))) == 403)
for method, path in (("GET", "/api/copies"), ("POST", "/api/copies"), ("POST", "/api/copies/key"),
                     ("PUT", "/api/copies/daily"), ("POST", "/api/copies/daily/token"), ("DELETE", "/api/copies/1")):
    check("tokens: %s %s is refused in every scope" % (method, path),
          not any(pt.path_allowed(method, path, s) for s in pt.SCOPES))
MINE = ["/api/copies/ready", "/api/copies/1/file", "/api/copies/1/attachments", "/api/copies/1/attachments/a_1.pdf"]
for path in MINE:
    check("tokens: GET %s only with the scope backup" % path,
          [s for s in pt.SCOPES if pt.path_allowed("GET", path, s)] == ["backup"])
from backend.main import app  # noqa: E402
reach = sorted({(m, r.path) for r in app.routes for m in getattr(r, "methods", None) or ()
                if pt.path_allowed(m, r.path.replace("{copy_id}", "1").replace("{name}", "a.pdf"), "backup")})
check("tokens: in the whole application a backup token reaches four reads", reach == [
    ("GET", "/api/copies/ready"), ("GET", "/api/copies/{copy_id}/attachments"),
    ("GET", "/api/copies/{copy_id}/attachments/{name}"), ("GET", "/api/copies/{copy_id}/file")], reach)

# ── the hour of the daily copy ───────────────────────────────────────────────
import datetime  # noqa: E402
from backend import copy_daily as daily  # noqa: E402


def utc(text):
    return datetime.datetime.fromisoformat(text).replace(tzinfo=datetime.timezone.utc)


check("due: after the hour it is today's, before it yesterday's",
      (daily.due_since(utc("2026-12-20T19:30"), 20, "Europe/Warsaw"), daily.due_since(utc("2026-12-20T18:30"), 20, "Europe/Warsaw"))
      == (utc("2026-12-20T19:00"), utc("2026-12-19T19:00")))
check("due: the clock change does not move the hour", daily.due_since(utc("2027-03-28T18:30"), 20, "Europe/Warsaw") == utc("2027-03-28T18:00")
      and daily.due_since(utc("2027-03-28T10:00"), 20, "Europe/Warsaw") == utc("2027-03-27T19:00"))
check("quiet hours of the server", [daily.quiet(utc(t)) for t in ("2026-12-20T00:59", "2026-12-20T01:00", "2026-12-20T03:44", "2026-12-20T03:45")]
      == [False, True, True, False])
check("encrypted_size is the size", all(len(seal(b"x" * n)) == age.encrypted_size(n) for n in (0, 1, age.CHUNK, age.CHUNK + 1, 200_000)))
check("encrypt_stream opens", unseal(b"".join(age.encrypt_stream(iter([b"ab", b"", b"c" * 200_000]), PUBLIC))) == b"ab" + b"c" * 200_000)

# ── E ────────────────────────────────────────────────────────────────────────
DSN = os.environ.get("EDABLO_TEST_PG_DSN")


def seed(cur):
    cur.execute("SELECT nspname FROM pg_namespace WHERE nspname LIKE 'snap\\_%'")
    for (s,) in cur.fetchall():
        cur.execute('DROP SCHEMA "%s" CASCADE' % s)
    cur.execute("DROP SCHEMA IF EXISTS panel CASCADE; DROP SCHEMA public CASCADE; CREATE SCHEMA public; CREATE SCHEMA panel")
    cur.execute("""
      CREATE TABLE django_content_type (id int, app_label text, model text);
      CREATE TABLE core_application (id int, workspace_id int);
      CREATE TABLE core_workspaceuser (user_id int, workspace_id int);
      CREATE TABLE auth_user (id int, first_name text, email text);
      INSERT INTO core_application VALUES (1, 10), (2, 20);
      INSERT INTO auth_user VALUES (5, 'Ann', 'ann@acme.test'), (6, 'OTHERUSER', 'x@other.test');
      INSERT INTO core_workspaceuser VALUES (5, 10), (6, 20);
      CREATE TABLE database_table (id int, database_id int, name text, "order" int, trashed bool DEFAULT false);
      INSERT INTO database_table VALUES (11,1,'Zamówienia',1,false), (12,1,'Klienci',2,false), (13,1,'Users',3,false), (14,1,'DELETEDTABLE',4,true), (21,2,'OTHERTABLE',1,false);
      CREATE TABLE database_field (id int, table_id int, name text, "primary" bool, "order" int, description text, read_only bool, content_type_id int, trashed bool DEFAULT false);
      CREATE TABLE database_selectoption (id int, field_id int, value text, color text, "order" int);
    """)
    kinds = ["text", "linkrow", "singleselect", "multipleselect", "file", "password", "number", "multiplecollaborators", "formula"]
    for i, k in enumerate(kinds, 1):
        cur.execute("INSERT INTO django_content_type VALUES (%s,'database',%s)", (i, k + "field"))
        extra = {"linkrow": ", link_row_table_id int, link_row_related_field_id int, link_row_relation_id int",
                 "number": ", number_decimal_places int", "formula": ", formula text"}.get(k, "")
        cur.execute("CREATE TABLE database_%sfield (field_ptr_id int%s)" % (k, extra))
    k = {n: i for i, n in enumerate(kinds, 1)}
    F = [(101, 11, "Nr", True, "text"), (102, 11, "Klient", False, "linkrow"), (103, 11, "Status", False, "singleselect"),
         (104, 11, "Tagi", False, "multipleselect"), (105, 11, "Pliki", False, "file"), (106, 11, "Haslo", False, "password"),
         (107, 11, "Cena", False, "number"), (108, 11, "Osoby", False, "multiplecollaborators"), (109, 11, "Suma", False, "formula"),
         (121, 12, "Nazwa", True, "text"), (131, 13, "Mail", True, "text"), (211, 21, "OTHERFIELD", True, "text"),
         (212, 21, "OTHERSEL", False, "singleselect")]
    for i, (fid, tid, name, prim, kind) in enumerate(F):
        cur.execute("INSERT INTO database_field VALUES (%s,%s,%s,%s,%s,'',false,%s)", (fid, tid, name, prim, i, k[kind]))
        if kind == "linkrow":
            cur.execute("INSERT INTO database_linkrowfield VALUES (%s,12,NULL,77)", (fid,))
        elif kind == "number":
            cur.execute("INSERT INTO database_numberfield VALUES (%s,2)", (fid,))
        elif kind == "formula":
            cur.execute("INSERT INTO database_formulafield VALUES (%s,'field(''Cena'') * 2')", (fid,))
        else:
            cur.execute("INSERT INTO database_%sfield VALUES (%%s)" % kind, (fid,))
    cur.execute("INSERT INTO database_field VALUES (110,11,'DELETEDFIELD',false,99,'',false,1,true)")
    cur.execute("INSERT INTO database_selectoption VALUES (1,103,'Nowe','blue',0),(2,104,'A','red',0),(3,104,'B','red',1),(9,212,'OTHEROPTION','red',0)")
    cur.execute("""
      CREATE TABLE database_table_11 (id int, "order" numeric, trashed bool, created_on timestamptz, updated_on timestamptz,
        created_by_id int, last_modified_by_id int, field_101 text, field_103 int, field_105 jsonb, field_106 text, field_107 numeric, field_109 numeric);
      CREATE TABLE database_table_12 (id int, "order" numeric, trashed bool, field_121 text);
      CREATE TABLE database_table_13 (id int, "order" numeric, trashed bool, field_131 text);
      CREATE TABLE database_table_21 (id int, "order" numeric, trashed bool, field_211 text, field_212 int);
      CREATE TABLE database_relation_77 (id int, table11model_id int, table12model_id int);
      CREATE TABLE database_multipleselect_104 (id int, table11model_id int, multipleselectfield104selectoption_id int);
      CREATE TABLE database_multiplecollaborators_108 (id int, table11model_id int, multiplecollaboratorsfield108user_id int);
      INSERT INTO database_table_12 VALUES (1,1,false,'Łódź "Żagiel", sp. z o.o.'),(2,2,true,'DELETEDCLIENT'),(3,3,false,'Bis');
      INSERT INTO database_table_13 VALUES (1,1,false,'IDENTITYROW');
      INSERT INTO database_table_21 VALUES (1,1,false,'OTHERROW',9);
      INSERT INTO database_relation_77 VALUES (2,1,1),(1,1,3),(3,1,2);
      INSERT INTO database_multipleselect_104 VALUES (1,1,3),(2,1,2);
      INSERT INTO database_multiplecollaborators_108 VALUES (1,1,5);
      CREATE TABLE panel.comments (id int, tenant_id text, table_id int, row_id int, author text, body text, parent_comment_id int, created_at timestamptz, edited_at timestamptz, resolved bool);
      INSERT INTO panel.comments VALUES (1,'acme',11,1,'ann@acme.test','Zadzwonić',NULL,now(),NULL,false),(2,'other',21,1,'x@other.test','OTHERCOMMENT',NULL,now(),NULL,false);
    """)
    # The statement the product itself runs, not a copy of it: a column this table does not
    # have stopped every snapshot of every company.
    from backend.scripts.notification_scan import ensure_tables
    ensure_tables(cur)
    cur.execute("INSERT INTO panel.notif_rules (tenant_id, table_id, date_field_id, recipient) "
                "VALUES ('acme',11,101,'role1'), ('other',21,211,'OTHERRULE')")
    files = json.dumps([{"name": "aa_11.txt", "visible_name": "oferta.txt", "size": 5}, {"name": "gone_22.pdf", "visible_name": "x.pdf", "size": 7}])
    cur.execute("INSERT INTO database_table_11 VALUES (1,1,false,now(),now(),5,5,'=1+1',1,%s,'PASSWORDHASH',1234567890123.45,2469135780246.90),"
                "(2,2,true,now(),now(),5,5,'DELETEDROW',1,NULL,NULL,1,2),(3,3,false,now(),now(),5,5,NULL,NULL,NULL,NULL,NULL,NULL)", (files,))


def package(conn, schema):
    buf = io.BytesIO()
    w = age.AgeWriter(buf, PUBLIC)
    m = cp.build(conn, w, schema=schema, tenant_id="acme", app_ids=[1], hidden={13}, snapshot_at="2026-12-20T12:00:00+01:00",
                 fetch=lambda n: iter([b"he", b"llo"]) if n in ("aa_11.txt", "pic_33.png", "foreign_44.png") else None,
                 owned=lambda names: names & {"pic_33.png"})
    w.close()
    return m, zipfile.ZipFile(io.BytesIO(unseal(buf.getvalue())))


def refused_fetch(_name):
    raise cp.CopyError("The attachments could not be read")


if not DSN:
    print("SKIP E: EDABLO_TEST_PG_DSN is not set")
else:
    import psycopg2
    from backend import platform_tables, snapshot_manager as sm, tenant_manager, tenant_users
    conn = psycopg2.connect(DSN)
    with conn, conn.cursor() as cur:
        seed(cur)
    sm.pg_connect = lambda **_k: psycopg2.connect(DSN)
    tenant_manager.tenant_app_ids = lambda t: [1]
    platform_tables.hidden_table_ids = lambda t: {13}
    from backend import file_tokens
    file_tokens.owned_names = lambda t, names: names & {"pic_33.png"}
    tenant_users.list_tenant_users = lambda t: [{"email": "ann@acme.test", "name": "Ann", "role": "owner", "active": True,
                                                 "row_id": 1, "password_hash": "PASSWORDHASH", "last_ip": "SECRETIP"}]
    from backend import copy_automations as ca   # T2632: no Baserow here; test_copy_automations.py reads real shapes
    fz.automation_files = lambda tenant: ca.collect(None, None)
    snap = sm.create_snapshot("acme", "", "test", kind="copy", data_root=TMP)
    check("a copy's snapshot is not listed", sm.list_snapshots("acme") == [])
    check("a copy's snapshot cannot be browsed", not sm.valid_snapshot_schema(snap["schema_name"], "acme"))
    man, z = package(conn, snap["schema_name"])
    names = set(z.namelist())
    check("zip: no damaged entry", z.testzip() is None)
    check("zip: every entry has its checksum in the manifest", all(
        hashlib.sha256(z.read(n)).hexdigest() == man["files"][n]["sha256"] for n in names - {"manifest.json"}))
    check("manifest in the file = manifest returned", json.loads(z.read("manifest.json")) == json.loads(json.dumps(man)))
    check("tables: own and not hidden, not deleted", [(t["id"], t["rows"]) for t in man["tables"]] == [(11, 2), (12, 2)], man["tables"])
    check("a page's picture is in, a name of somebody else's is not", "files/pic_33.png" in names
          and "files/foreign_44.png" not in names and man["attachments"]["pictures"] == ["pic_33.png"], man["attachments"])
    rows = [json.loads(line) for line in z.read("data/11-Zamowienia.jsonl").splitlines()]
    f = rows[0]["fields"]
    check("jsonl: links by row id, in order, without the deleted row", f["field_102"] == [3, 1], f)
    check("jsonl: select and multiple select by option id", (f["field_103"], f["field_104"]) == (1, [3, 2]), f)
    check("jsonl: collaborators", f["field_108"] == [5], f)
    check("jsonl: a number keeps every digit", f["field_107"] == "1234567890123.45", f)
    check("jsonl: an empty row stays", rows[1]["fields"]["field_101"] is None and rows[1]["fields"]["field_102"] == [])
    table = list(csv.reader(io.StringIO(z.read("data/11-Zamowienia.csv").decode("utf-8-sig"))))
    line = dict(zip(table[0], table[1]))
    check("csv: names instead of ids", (line["Klient"], line["Status"], line["Tagi"], line["Pliki"]) ==
          ('Bis, Łódź "Żagiel", sp. z o.o.', "Nowe", "B, A", "oferta.txt, x.pdf"), line)
    check("csv: a cell Excel would run is text", line["Nr"] == "'=1+1", line)
    check("csv: no password column", "Haslo" not in line)
    check("attachments: the file, and the missing one by name", z.read("files/aa_11.txt") == b"hello"
          and man["attachments"]["missing"] == ["gone_22.pdf"], man["attachments"])
    sch = json.loads(z.read("schema.json"))
    fields = {x["id"]: x for t in sch["tables"] for x in t["fields"]}
    check("schema: formula, decimals, link target, options", fields[109]["params"]["formula"] == "field('Cena') * 2"
          and fields[107]["params"]["number_decimal_places"] == 2 and fields[102]["params"]["link_row_table_id"] == 12
          and [o["value"] for o in fields[104]["options"]] == ["A", "B"])
    check("pages are in, webhook address is out and listed", "interfaces/live/page_configs/btn.json" in names
          and man["webhooks_removed"] == [{"file": "interfaces/live/page_configs/btn.json", "at": "/0/action/url"}])
    rules = json.loads(z.read("settings/notification_rules.json"))
    check("notification rules: the company's own", [(r["table_id"], r["date_field_id"], r["offsets"], r["recipient"], r["active"])
          for r in rules] == [(11, 101, [3, 0], "role1", True)], rules)
    from backend import copy_import_ops as cio
    cio.pg_connect = lambda **_k: psycopg2.connect(DSN)
    cio.ImportOps.add_rules(types.SimpleNamespace(tenant="put-back"), rules)
    with conn, conn.cursor() as cur:
        cur.execute("SELECT table_id, offsets, recipient, active FROM panel.notif_rules WHERE tenant_id = 'put-back'")
        check("a rule is put back, switched off", cur.fetchall() == [(11, [3, 0], "role1", False)])
    everything = b"\n".join(z.read(n) for n in names) + "\n".join(names).encode()
    BAD = (b"OTHER", b"IDENTITYROW", b"PASSWORDHASH", b"SECRETIP", b"DELETED", b"OUTSIDE", b"s3cr3t", b"other.test")
    check("nothing of another company, no secret, nothing deleted", not [b for b in BAD if b in everything],
          [b for b in BAD if b in everything])

    # An old snapshot: metadata of everybody, no interface files.
    with conn, conn.cursor() as cur:
        S = snap["schema_name"]
        cur.execute(f'DROP TABLE "{S}".edablo_files, "{S}".database_multiplecollaborators_108')
        for t in ("database_table", "database_field", "database_selectoption", "database_singleselectfield", "database_textfield"):
            cur.execute(f'DROP TABLE "{S}".{t}; CREATE TABLE "{S}".{t} AS TABLE public.{t}')
        cur.execute(f'CREATE TABLE "{S}".database_table_21 AS TABLE public.database_table_21')
    man, z = package(conn, S)
    everything = b"\n".join(z.read(n) for n in z.namelist())
    check("old snapshot: nothing of another company", not [b for b in BAD if b in everything], [b for b in BAD if b in everything])
    check("old snapshot: says that pages are not in it", not man["interfaces_included"]
          and b"holds rows and fields only" in z.read("README.txt"))
    check("old snapshot: a missing junction is a warning, not an empty field", len(man["warnings"]) == 1, man["warnings"])
    conn.rollback()
    check("deleting the snapshot removes everything", sm.delete_snapshot("acme", snap["id"]))

    # The key, the job and the list.
    import base64
    from backend import copy_job, copy_store as store
    os.environ["EDABLO_COPIES_DIR"] = os.path.join(TMP, "copies")
    store.pg_connect = lambda **_k: psycopg2.connect(DSN)
    store.SPARE_BYTES, store._spawn = 0, lambda i: None
    copy_job.fetcher = lambda: lambda n: iter([b"hello"]) if n == "aa_11.txt" else None

    # The copy made before a copy is put back: the platform's own hidden table (13) is in no
    # snapshot and must not look like a missing one; a table of the company's that is not there must.
    from backend import copy_import_job as put
    try:
        saved = put.backup_now("acme", "ann", TMP)
    except put.CopyError as e:
        saved = str(e)
    check("the copy before an upload is complete with a hidden table about", isinstance(saved, int), saved)
    real_create = sm.create_snapshot

    def holed(*a, **k):
        made = real_create(*a, **k)
        with conn, conn.cursor() as c2:
            c2.execute('DROP TABLE "%s".database_table_12 CASCADE' % made["schema_name"])
        return made
    sm.create_snapshot = holed
    check("a copy before an upload without one of the tables is refused",
          refused(lambda: put.backup_now("acme", "ann", TMP), put.CopyError))
    sm.create_snapshot = real_create
    check("and is not left in the list", [x["id"] for x in sm.list_snapshots("acme")] == [saved])
    sm.delete_snapshot("acme", saved)

    # Pages and settings that cannot be read: an ordinary snapshot protects the rows and must
    # be made all the same; what promises to hold everything must not.
    from backend.observability.swallow import swallow_counts
    good_records = fz.panel_records

    def unreadable(cur, tenant_id):
        yield "settings/users.json", b"[]"
        cur.execute("SELECT no_such_column FROM panel.comments")
    fz.panel_records = unreadable
    try:
        plain = sm.create_snapshot("acme", "Auto", "scheduler", auto=True, data_root=TMP)
    except Exception as e:  # noqa: BLE001 -- the test says what came
        plain = {"error": repr(e)}
    check("pages unreadable: the ordinary snapshot is made", plain.get("status") == "ready" and plain.get("table_count") == 2, plain)
    if "schema_name" in plain:
        with conn, conn.cursor() as cur:
            check("and does not pretend to hold pages", not fz.has_files(cur, plain["schema_name"]))
            cur.execute('SELECT count(*) FROM "%s".database_table_11' % plain["schema_name"])
            check("its rows are there", cur.fetchone()[0] == 3)
        sm.delete_snapshot("acme", plain["id"])
    check("and it is reported", sum(n for w, n in swallow_counts().items() if "copy_freeze" in w) == 1, swallow_counts())
    check("pages unreadable: no copy to download", refused(
        lambda: sm.create_snapshot("acme", "", "copy", kind="copy", data_root=TMP), cp.CopyError))
    check("pages unreadable: no upload without its backup", refused(lambda: put.backup_now("acme", "ann", TMP), put.CopyError)
          and sm.list_snapshots("acme") == [])
    fz.panel_records = good_records
    check("no key, no copy", refused(lambda: store.start("acme", "ann", TMP), ValueError))
    sample = base64.b64decode(store.begin_key("acme", PUBLIC, "ann"))
    check("a key waits until it is proved", store.key_info("acme") is None)
    check("a wrong answer drops the waiting key", not store.confirm_key("acme", "x", "ann")
          and not store.confirm_key("acme", unseal(sample).decode(), "ann"))
    sample = base64.b64decode(store.begin_key("acme", PUBLIC, "ann"))
    check("another owner cannot finish it", not store.confirm_key("acme", unseal(sample).decode(), "bob"))
    sample = base64.b64decode(store.begin_key("acme", PUBLIC, "ann"))
    check("the opened sample puts the key in use", store.confirm_key("acme", unseal(sample).decode(), "ann")
          and store.key_info("acme")["recipient"] == PUBLIC)

    def make(**kw):
        row = store.start("acme", "ann", TMP, **kw)
        copy_job.run(row["id"])
        return row["id"]
    row = store.start("acme", "ann", TMP)
    check("one at a time for a company", refused(lambda: store.start("acme", "ann", TMP), store.CopyBusy))
    copy_job.run(row["id"])
    first = store.list_copies("acme")[0]
    check("the copy is ready", first["status"] == "ready" and first["summary"]["rows"] == 4, first)
    fz.panel_records = unreadable
    make()
    top = store.list_copies("acme")[0]
    check("pages unreadable: the copy fails and the row says why", top["status"] == "failed"
          and "pages and settings could not be read" in top["error"], top)
    fz.panel_records = good_records
    path, _at, sha = store.file_of("acme", first["id"])
    blob = open(path, "rb").read()
    check("the file on the disk is encrypted, private and has its checksum", blob.startswith(b"age-encryption.org/v1")
          and hashlib.sha256(blob).hexdigest() == sha and os.stat(path).st_mode & 0o777 == 0o600)
    check("it opens with the key", zipfile.ZipFile(io.BytesIO(unseal(blob))).testzip() is None)
    check("another company cannot reach it", store.file_of("other", first["id"]) is None
          and store.delete("other", first["id"]) is False)
    with conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM pg_namespace WHERE nspname LIKE 'snap\\_%'")
        check("its snapshot is gone", cur.fetchone()[0] == 0)
    conn.rollback()
    check("a finished copy says when", first["finished_at"] and top["finished_at"], first)
    second = make()
    check("a newer copy replaces the file of the older one", not os.path.exists(path)
          and [c["status"] for c in store.list_copies("acme")] == ["ready", "failed", "expired"])
    copy_job.fetcher = lambda: refused_fetch
    third = make()
    top = store.list_copies("acme")[0]
    check("a copy that cannot be finished fails, says why and leaves no file", top["id"] == third
          and top["status"] == "failed" and "attachments" in top["error"]
          and len(os.listdir(store.copies_dir())) == 1, top)
    check("deleting removes the file", store.delete("acme", second) and os.listdir(store.copies_dir()) == [])

    # Every day.
    copy_job.fetcher = lambda: refused_fetch                 # a daily copy must not touch the attachments
    tenant_manager.get_tenant = lambda t: {"active": True}
    store._spawn = copy_job.run
    mails = []
    from backend import alert_recipients, mailer, public_demo, tenant_paths
    tenant_paths.tenant_data_root = lambda t: TMP
    alert_recipients.active_owner_emails = lambda t: ["ann@acme.test"]
    public_demo.mail_blocked = lambda t: False
    mailer.send_email = lambda to, subject, **k: mails.append(to)
    check("no key, no daily copy", refused(lambda: daily.save("other", True, 20, "Europe/Warsaw", "x"), ValueError))
    check("a bad hour or zone is refused", refused(lambda: daily.save("acme", True, 24, "Europe/Warsaw", "x"), ValueError)
          and refused(lambda: daily.save("acme", True, 20, "Nowhere/Else", "x"), ValueError))
    now = datetime.datetime.now(datetime.timezone.utc)
    hour = now.hour
    check("off by default, then on", not daily.settings("acme")["enabled"] and daily.save("acme", True, hour, "UTC", "ann")["enabled"])
    daily.quiet = lambda now: True
    check("nothing starts in the quiet hours", daily.sweep(now) == ([], []))
    daily.quiet = lambda now: False
    check("beta leaves the other companies alone", daily.sweep(now, {"sandbox"}) == ([], []))
    check("due: made once", daily.sweep(now) == (["acme"], []) and daily.sweep(now) == ([], []))
    top = daily.newest("acme")
    check("the daily copy is ready without its attachments", top and top["summary"]["rows"] == 4 and not top["with_files"], top)
    check("two processes make one", refused(lambda: store.start("acme", "x", TMP, with_files=False, once_since=daily.due_since(now, hour, "UTC")), store.CopyBusy))
    path, _at, _sha = store.file_of("acme", top["id"])
    z = zipfile.ZipFile(io.BytesIO(unseal(open(path, "rb").read())))
    check("it lists the attachments and says where they are", "files/index.csv" in z.namelist() and "files/aa_11.txt" not in z.namelist()
          and b"separate files" in z.read("README.txt"))
    check("the attachments the program may fetch", set(daily.attachment_names("acme", top["id"])) == {"aa_11.txt", "gone_22.pdf", "pic_33.png"})
    check("only of this copy and this company", daily.belongs("acme", top["id"], "aa_11.txt") == PUBLIC
          and daily.belongs("acme", top["id"], "other.txt") is None and daily.belongs("other", top["id"], "aa_11.txt") is None
          and daily.attachment_names("other", top["id"]) is None)
    later = now + datetime.timedelta(days=3, hours=1)
    daily._wanted = lambda *a: False
    check("nobody downloads for 3 days: one mail", daily.sweep(later)[1] == ["acme"] and daily.sweep(later)[1] == [] and mails == ["ann@acme.test"], mails)
    with conn, conn.cursor() as cur:
        cur.execute("UPDATE panel.copies SET downloaded_at = %s WHERE id = %s", (later + datetime.timedelta(minutes=1), top["id"]))
    check("after a download the three days start again", daily.sweep(later + datetime.timedelta(days=2))[1] == []
          and daily.sweep(later + datetime.timedelta(days=4))[1] == ["acme"])

    # KEEP_DAYS: a copy leaves the server, also one whose end was never written down.
    path, _at, _sha = store.file_of("acme", top["id"])
    for col in ("finished_at = now() - interval '6 days'", "finished_at = NULL, heartbeat_at = now() - interval '8 days'"):
        with conn, conn.cursor() as cur:
            cur.execute("UPDATE panel.copies SET %s WHERE id = %%s" % col, (top["id"],))
        store.sweep()
        check("7 days: " + col, os.path.exists(path) == ("6 days" in col))

    # T2563: the mail to the person who asked.
    import threading
    ME, sent = "ann@acme.test", []
    mailer.send_email = lambda to, subject, html="", text="": sent.append((to, subject, html, text)) or True
    mailer.configured = lambda: True
    mailer.panel_base_url = lambda t: "https://acme.test"
    public_demo.is_public = lambda t: False
    tenant_manager.get_tenant = lambda t: {"active": True, "name": "Acme <b>"}
    tenant_manager.get_tenant_user = lambda login, t: {"id": 1, "active": login == ME}
    store._spawn = lambda i: None
    copy_job.fetcher = lambda: lambda n: iter([b"hello"]) if n == "aa_11.txt" else None
    store.update(store.start("acme", "schedule", TMP, with_files=False)["id"], status="failed", error="x")
    row = store.start("acme", ME, TMP)
    see = {"tenant_id": "acme", "session": {"login": ME}, "user": {"role": "owner", "roles": ["owner"]}}
    from backend import twofa
    twofa.totp_enabled = lambda *a: False
    rc._computers = lambda t: []
    check("mail: the page says who gets it", rc.overview(current=see)["mail_to"] == ME)
    copy_job.run(row["id"])
    check("mail: ready, once, to the person who asked", [(m[0], m[1]) for m in sent] == [(ME, "edablo: your copy is ready")], sent)
    if sent:
        _to, _subject, html, text = sent[0]
        check("mail: links to the page, not to the file", "https://acme.test/panel/workspace/my-copy" in text
              and "/api/copies" not in html + text and "72 hours" not in html, html)
        check("mail: the company's name is text", "Acme &lt;b&gt;" in html and "<b>" not in html)
    check("mail: finishing again sends nothing", not store.finish(row["id"], error="again") and len(sent) == 1)
    check("mail: nothing promised when nothing is being made", rc.overview(current=see)["mail_to"] == "")
    copy_job.fetcher = lambda: refused_fetch
    del sent[:]
    copy_job.run(store.start("acme", ME, TMP)["id"])
    check("mail: failed, with the reason", len(sent) == 1 and "could not be made" in sent[0][1] and "attachments could not be read" in sent[0][3], sent)
    del sent[:]
    row = store.start("acme", ME, TMP)
    with conn, conn.cursor() as cur:
        cur.execute("UPDATE panel.copies SET heartbeat_at = now() - interval '1 hour' WHERE id = %s", (row["id"],))
    store.fail_dead({"sandbox"})
    check("mail: beta leaves the others alone", store.job_row(row["id"]) is not None)
    store.fail_dead()
    store.fail_dead()
    for th in threading.enumerate():
        if th is not threading.main_thread() and not th.daemon:
            th.join(10)
    check("mail: a restart in the middle is told once", len(sent) == 1 and "restarted" in sent[0][3], sent)
    del sent[:]
    copy_job.run(store.start("acme", "schedule", TMP, with_files=False)["id"])
    check("mail: the daily copy sends nothing", sent == [])
    copy_job.fetcher = lambda: lambda n: iter([b"hello"]) if n == "aa_11.txt" else None
    copy_job.run(store.start("acme", "gone@acme.test", TMP)["id"])
    check("mail: not to an account that is gone", sent == [] and store.list_copies("acme")[0]["status"] == "ready")

    def broken(*a, **k):
        raise RuntimeError("no mail today")
    mailer.send_email = broken
    copy_job.run(store.start("acme", ME, TMP)["id"])
    check("mail: a broken mail server does not fail the copy", store.list_copies("acme")[0]["status"] == "ready")
    mailer.configured = lambda: False
    check("mail: none promised without a mail server", copy_mail.address_for("acme", ME) == "")
    conn.close()

print("\n%s" % ("FAILED: " + ", ".join(FAILS) if FAILS else "ALL PASS"))
sys.exit(1 if FAILS else 0)
