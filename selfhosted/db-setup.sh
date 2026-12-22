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

for i in $(seq 1 30); do
  pg_isready -q && break
  [ "$i" = 30 ] && { echo "[db-setup] Postgres does not answer"; exit 1; }
  sleep 2
done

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
