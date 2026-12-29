#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# T2451: the panel's own database role. The panel connects to Postgres as `edablo_panel`,
# a role that is NOT a superuser and holds rights only in this installation's database:
#
#   database baserow   CONNECT, TEMPORARY, CREATE (CREATE = its own schemas: panel and
#                      the snapshot schemas snap_*, which it owns)
#   schema public      USAGE; read and write the rows of Baserow's tables, and move their
#                      id sequences; also of every table Baserow creates later
#                      (ALTER DEFAULT PRIVILEGES). No CREATE, so no DDL on Baserow's tables.
#
# So a hole in the panel reaches the records, not the server: no COPY ... PROGRAM, no
# files of the database server, no other roles, no other databases' contents.
#
# Run by the one-shot service `db-setup` of docker-compose.yml (image: postgres) on EVERY
# `docker compose up`, as the superuser baserow, before Baserow and the panel start. It
# changes only what is missing, so the same run makes a new installation, updates an
# existing one (the panel's schemas, created by baserow before, are handed over to
# edablo_panel), and puts the rights back after restore.sh replaced the database.
#
# The password is made here, once, into the volume db_secret (/secret/panel-password)
# and read by the panel from there (PG_PASS_FILE). It is not in .env and not in a backup:
# a new server makes a new one, and every run sets the role's password to the file's.
#
# Environment: PGHOST, PGUSER, PGDATABASE, PGPASSWORD (the superuser's, PG_PASS).
set -eu
secret=/secret/panel-password
owner=1000                     # the user the edablo image runs as (Dockerfile: USER edablo)

umask 077
if [ ! -s "$secret" ]; then
  # 48 hex characters from the kernel. Never printed.
  od -An -N24 -tx1 /dev/urandom | tr -d ' \n' > "$secret.new"
  [ "$(wc -c < "$secret.new")" -eq 48 ] || { echo "[db-setup] could not make a password"; exit 1; }
  mv "$secret.new" "$secret"
  echo "[db-setup] made the password of the panel's database role"
fi
chown "$owner:$owner" "$secret"
chmod 0400 "$secret"

# T2642: Recovery in the panel (EDABLO_RECOVERY in .env, off by default). Only when it is
# switched on is there a second role, edablo_recovery, for the service `recovery`:
#
#   not a superuser; member of pg_read_all_data (it copies the database every night) and of
#   edablo_panel (what it writes -- the sandbox schema of an opened night, its own two
#   tables in `panel` -- belongs to the panel). No DDL on Baserow's tables, no other database.
#
# Switched off again, the role stays but cannot log in.
#
# Level "minute" (the record of every change) gives this role three things more, and the
# other levels take them away again, all without a restart of the database:
#   REPLICATION                  it follows the changes like a standby (pg_receivewal) and
#                                takes base copies (pg_basebackup). No replication slot is
#                                made, so Postgres never keeps anything for it.
#   EXECUTE on pg_switch_wal()   it closes the current change file before a minute is opened.
#   one line in pg_hba.conf      the image lets a replication connection in from inside the
#                                database container only; the line lets THIS role in from the
#                                internal network, with its password. Written by the server
#                                itself (COPY ... TO PROGRAM as the superuser), then reloaded.
# And one setting of the server, also without a restart: wal_keep_size = 1024MB. Postgres
# then keeps the last 1 GB of its changes on its own disk, a FIXED amount whoever reads it
# or not, so the recorder may fall behind by that much (a large import, its own restart)
# without a hole. Set only when nobody set it; taken back only when it is still this value.
recovery=$(printf '%s' "${EDABLO_RECOVERY:-off}" | tr 'A-Z' 'a-z')
rsecret=/secret/recovery-password
rowner=999                     # the user `postgres` of the postgres image
minute=false
[ "$recovery" = minute ] && minute=true
if [ "$recovery" = nightly ] || [ "$recovery" = minute ]; then
  if [ ! -s "$rsecret" ]; then
    od -An -N24 -tx1 /dev/urandom | tr -d ' \n' > "$rsecret.new"
    [ "$(wc -c < "$rsecret.new")" -eq 48 ] || { echo "[db-setup] could not make a password"; exit 1; }
    mv "$rsecret.new" "$rsecret"
    echo "[db-setup] made the password of the recovery service's database role"
  fi
  chown "$rowner:$rowner" "$rsecret"
  chmod 0400 "$rsecret"
fi

for i in $(seq 1 30); do
  pg_isready -q && break
  [ "$i" = 30 ] && { echo "[db-setup] Postgres does not answer"; exit 1; }
  sleep 2
done

# Every psql here, and every later session of the superuser (Baserow's too), looks for a
# table in public only. By default Postgres looks first in a schema named like the user,
# and the panel's role may create schemas.
export PGOPTIONS='-c search_path=pg_catalog,public'

# The password reaches psql through a file it reads itself (\set ... `cat`), never on a
# command line: every user of the server can read command lines (ps).
psql -X -q -v ON_ERROR_STOP=1 <<'SQL'
\set pw `cat /secret/panel-password`
SELECT current_database() AS db \gset
SELECT NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'edablo_panel') AS missing \gset
\if :missing
  CREATE ROLE edablo_panel;
  \echo [db-setup] created the role edablo_panel
\endif
ALTER ROLE edablo_panel WITH LOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE
  NOREPLICATION NOBYPASSRLS CONNECTION LIMIT -1 PASSWORD :'pw';
\unset pw
ALTER ROLE CURRENT_USER SET search_path = public;

-- No way up: membership in another role (a grant made by hand) would let it SET ROLE.
DO $$
DECLARE r record;
BEGIN
  FOR r IN SELECT m.roleid::regrole AS parent FROM pg_auth_members m
            WHERE m.member = 'edablo_panel'::regrole LOOP
    EXECUTE format('REVOKE %s FROM edablo_panel', r.parent);
    RAISE NOTICE 'revoked membership of edablo_panel in %', r.parent;
  END LOOP;
END $$;

GRANT CONNECT, TEMPORARY, CREATE ON DATABASE :"db" TO edablo_panel;

-- Baserow's tables: rows only.
GRANT USAGE ON SCHEMA public TO edablo_panel;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO edablo_panel;
GRANT USAGE, SELECT, UPDATE ON ALL SEQUENCES IN SCHEMA public TO edablo_panel;
ALTER DEFAULT PRIVILEGES FOR ROLE baserow IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO edablo_panel;
ALTER DEFAULT PRIVILEGES FOR ROLE baserow IN SCHEMA public
  GRANT USAGE, SELECT, UPDATE ON SEQUENCES TO edablo_panel;

-- Everything outside public is the panel's (Baserow keeps all of its own in public). An
-- installation from before this role made those schemas as baserow: hand them over,
-- with what is in them.
DO $$
DECLARE r record; n int := 0;
BEGIN
  FOR r IN SELECT nspname FROM pg_namespace
            WHERE nspname <> 'public' AND nspname <> 'information_schema'
              AND nspname NOT LIKE 'pg\_%' AND nspowner <> 'edablo_panel'::regrole LOOP
    EXECUTE format('ALTER SCHEMA %I OWNER TO edablo_panel', r.nspname);
    n := n + 1;
  END LOOP;
  -- tables, views, materialized views (an id sequence follows its table)
  FOR r IN SELECT c.oid::regclass AS obj FROM pg_class c JOIN pg_namespace s ON s.oid = c.relnamespace
            WHERE s.nspowner = 'edablo_panel'::regrole AND c.relowner <> 'edablo_panel'::regrole
              AND c.relkind IN ('r', 'p', 'v', 'm', 'f') LOOP
    EXECUTE format('ALTER TABLE %s OWNER TO edablo_panel', r.obj);
    n := n + 1;
  END LOOP;
  -- sequences of no table
  FOR r IN SELECT c.oid::regclass AS obj FROM pg_class c JOIN pg_namespace s ON s.oid = c.relnamespace
            WHERE s.nspowner = 'edablo_panel'::regrole AND c.relowner <> 'edablo_panel'::regrole
              AND c.relkind = 'S' LOOP
    EXECUTE format('ALTER SEQUENCE %s OWNER TO edablo_panel', r.obj);
    n := n + 1;
  END LOOP;
  FOR r IN SELECT p.oid::regprocedure AS obj FROM pg_proc p JOIN pg_namespace s ON s.oid = p.pronamespace
            WHERE s.nspowner = 'edablo_panel'::regrole AND p.proowner <> 'edablo_panel'::regrole LOOP
    EXECUTE format('ALTER ROUTINE %s OWNER TO edablo_panel', r.obj);
    n := n + 1;
  END LOOP;
  FOR r IN SELECT t.oid::regtype AS obj FROM pg_type t JOIN pg_namespace s ON s.oid = t.typnamespace
            WHERE s.nspowner = 'edablo_panel'::regrole AND t.typowner <> 'edablo_panel'::regrole
              AND t.typtype IN ('e', 'd', 'r', 'm') LOOP
    EXECUTE format('ALTER TYPE %s OWNER TO edablo_panel', r.obj);
    n := n + 1;
  END LOOP;
  IF n > 0 THEN RAISE NOTICE 'handed % objects of the panel over to edablo_panel', n; END IF;
END $$;

-- The check the whole service exists for. A failure stops the start of the panel.
DO $$
DECLARE r pg_roles%ROWTYPE;
BEGIN
  SELECT * INTO r FROM pg_roles WHERE rolname = 'edablo_panel';
  IF r.rolsuper OR r.rolcreaterole OR r.rolcreatedb OR r.rolreplication OR r.rolbypassrls THEN
    RAISE EXCEPTION 'edablo_panel has a server-wide right it must not have';
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles s WHERE s.rolname <> 'edablo_panel'
              AND pg_has_role('edablo_panel', s.oid, 'MEMBER')) THEN
    RAISE EXCEPTION 'edablo_panel is a member of another role';
  END IF;
END $$;
SQL
echo "[db-setup] the panel's database role is ready (edablo_panel, not a superuser)"

# The line of level "minute" in pg_hba.conf: put in or taken out, only when that changes it.
hba_line() {   # hba_line add|remove
  psql -X -q -v ON_ERROR_STOP=1 -v want="$1" <<'SQL'
SELECT current_setting('hba_file') AS hba \gset
SELECT CASE :'want' WHEN 'add' THEN
  format('grep -q edablo_recovery %1$L || printf ''\n# edablo (T2642): the service recovery follows the record of changes\nhost replication edablo_recovery all scram-sha-256\n'' >> %1$L', :'hba')
ELSE
  format('! grep -q edablo_recovery %1$L || sed -i -e ''/edablo_recovery/d'' -e ''/edablo (T2642)/d'' %1$L', :'hba')
END AS cmd \gset
COPY (SELECT 1) TO PROGRAM :'cmd';
SELECT COALESCE((SELECT setting FROM pg_file_settings WHERE name = 'wal_keep_size'
                  AND sourcefile LIKE '%postgresql.auto.conf' ORDER BY seqno DESC LIMIT 1), '') AS kept \gset
SELECT (:'want' = 'add' AND :'kept' = '') AS set_it, (:'want' <> 'add' AND :'kept' = '1024MB') AS reset_it \gset
\if :set_it
  ALTER SYSTEM SET wal_keep_size = '1024MB';
\endif
\if :reset_it
  ALTER SYSTEM RESET wal_keep_size;
\endif
SELECT pg_reload_conf() \gset
SQL
}

if [ "$recovery" = nightly ] || [ "$recovery" = minute ]; then
  psql -X -q -v ON_ERROR_STOP=1 -v minute="$minute" <<'SQL'
\set pw `cat /secret/recovery-password`
SELECT NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'edablo_recovery') AS missing \gset
\if :missing
  CREATE ROLE edablo_recovery;
  \echo [db-setup] created the role edablo_recovery
\endif
ALTER ROLE edablo_recovery WITH LOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE
  NOREPLICATION NOBYPASSRLS CONNECTION LIMIT 8 PASSWORD :'pw';
\unset pw
\if :minute
  ALTER ROLE edablo_recovery WITH REPLICATION;
  GRANT EXECUTE ON FUNCTION pg_switch_wal() TO edablo_recovery;
\else
  REVOKE EXECUTE ON FUNCTION pg_switch_wal() FROM edablo_recovery;
\endif
-- Exactly two memberships, whatever was granted by hand before.
DO $$
DECLARE r record;
BEGIN
  FOR r IN SELECT m.roleid::regrole AS parent FROM pg_auth_members m
            WHERE m.member = 'edablo_recovery'::regrole
              AND m.roleid NOT IN ('pg_read_all_data'::regrole, 'edablo_panel'::regrole) LOOP
    EXECUTE format('REVOKE %s FROM edablo_recovery', r.parent);
    RAISE NOTICE 'revoked membership of edablo_recovery in %', r.parent;
  END LOOP;
END $$;
GRANT pg_read_all_data, edablo_panel TO edablo_recovery;
SELECT current_database() AS db \gset
GRANT CONNECT ON DATABASE :"db" TO edablo_recovery;
SELECT set_config('edablo.minute', :'minute', false) \gset
DO $$
DECLARE r pg_roles%ROWTYPE;
BEGIN
  SELECT * INTO r FROM pg_roles WHERE rolname = 'edablo_recovery';
  IF r.rolsuper OR r.rolcreaterole OR r.rolcreatedb OR r.rolbypassrls
     OR (r.rolreplication AND current_setting('edablo.minute') <> 'true') THEN
    RAISE EXCEPTION 'edablo_recovery has a server-wide right it must not have';
  END IF;
  -- The panel must not gain anything through this role: membership goes one way only.
  IF pg_has_role('edablo_panel', 'edablo_recovery', 'MEMBER') THEN
    RAISE EXCEPTION 'edablo_panel is a member of edablo_recovery';
  END IF;
END $$;
SQL
  if [ "$minute" = true ]; then
    hba_line add
    echo "[db-setup] the recovery service's database role is ready (edablo_recovery, not a superuser; it may follow the record of changes)"
  else
    hba_line remove
    echo "[db-setup] the recovery service's database role is ready (edablo_recovery, not a superuser)"
  fi
else
  psql -X -q -v ON_ERROR_STOP=1 <<'SQL'
SELECT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'edablo_recovery') AS there \gset
\if :there
  SELECT rolcanlogin AS open FROM pg_roles WHERE rolname = 'edablo_recovery' \gset
  ALTER ROLE edablo_recovery WITH NOLOGIN NOREPLICATION;
  REVOKE EXECUTE ON FUNCTION pg_switch_wal() FROM edablo_recovery;
  \if :open
    \echo [db-setup] Recovery is off: the role edablo_recovery can no longer log in
  \endif
\endif
SQL
  hba_line remove
fi
