#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# Puts a backup made by backup.sh back. EVERYTHING the installation holds now is
# replaced by the backup, including .env.
#
#   ./restore.sh backups/20270101-030000          asks before it starts
#   ./restore.sh --yes backups/20270101-030000    does not ask
#   ./restore.sh --key FILE backups/2027...       an encrypted backup, with its key file
#   ./restore.sh --undo                           goes back to what the last restore replaced
#   ./restore.sh --forget                         deletes what the last restore replaced
#
# When your user may not use Docker, it asks for your sudo password and goes on as root.
#
# Works on the same server and on a new one (install Docker, get the
# installation files, copy the backup folder, run this: README.md, section 7).
#
# Nothing is deleted until the new data is in place:
#   1. the backup is checked: every file, its checksum, the database copy (pg_restore
#      --list) and its Postgres version against this server's, and the names inside the file
#      archives (nothing may land outside its volume). A bad backup changes nothing.
#   2. the backup is unpacked NEXT to the data in use: the database into a second database,
#      the files into a folder inside each volume. If that fails (a damaged copy, a full
#      disk), the second copy is removed and the installation starts again unchanged.
#   3. only then the two are swapped: database, files, .env, the database password. If a
#      swap fails, the swaps already made are turned back and the old installation starts.
#   4. the replaced data stays, out of the way, until  ./restore.sh --forget  (it takes
#      disk space).  ./restore.sh --undo  puts it back.
set -eu
. "$(dirname "$0")/env-read.sh"
with_docker sh "$0" "$@"
yes=0 mode=restore keyfile=
while [ $# -gt 0 ]; do
  case $1 in
    --yes) yes=1; shift ;;
    --key) [ $# -ge 2 ] || { echo "--key needs the key file"; exit 1; }
           [ -f "$2" ] || { echo "$2 does not exist."; exit 1; }
           keyfile=$(cd "$(dirname "$2")" && pwd)/$(basename "$2"); shift 2 ;;
    --undo) mode=undo; shift ;;
    --forget) mode=forget; shift ;;
    *) break ;;
  esac
done
if [ "$mode" = restore ]; then
  [ $# -eq 1 ] || { echo "Usage: ./restore.sh [--yes] [--key FILE] <backup folder> | --undo | --forget"; exit 1; }
  src=$(cd "$1" && pwd)
else
  [ $# -eq 0 ] || { echo "Usage: ./restore.sh --undo | --forget"; exit 1; }
fi
cd "$(dirname "$0")"
one_at_a_time

NEW_DB=baserow_restore_new      # the backup, while it is being loaded
OLD_DB=baserow_before_restore   # what the restore replaced
umask 077

# What root in a one-time container needs to put files back with their owners and modes; the
# services themselves run without these rights (docker-compose.yml).
CAPS="--cap-add CHOWN --cap-add DAC_OVERRIDE --cap-add FOWNER --cap-add FSETID"

say() { printf '%s\n' "$*"; }
# A shell in a data volume, as root: vol <service> <folder> <script> [args]. Inside the
# script $1 is the folder and $2 a name to leave alone (panel_data keeps backups/).
vol() {
  _svc=$1 _dir=$2 _scr=$3; shift 3
  docker compose run --rm --no-deps -T --user 0 $CAPS --entrypoint sh "$_svc" -c "set -eu; $_scr" sh "$_dir" "$@"
}
vol_baserow() { vol baserow /baserow/data "$1" ""; }
vol_panel()   { vol panel /data "$1" backups; }
pg()       { docker compose exec -T postgres "$@"; }
psql_sys() { pg psql -X -q -At -v ON_ERROR_STOP=1 -U baserow -d postgres "$@"; }
# Every docker call that needs no input gets </dev/null: `exec -T` and `run -T` read stdin,
# and would eat the answer typed (or piped) for the question that follows.
db_exists() { [ "$(psql_sys -c "SELECT 1 FROM pg_database WHERE datname = '$1'" </dev/null)" = 1 ]; }
# The password goes in through stdin, never on a command line: every user of the server can
# read command lines (ps). Inside '...' SQL knows one special character, the quote itself.
set_password() {
  _q=$(printf '%s' "$1" | sed "s/'/''/g")
  printf "SET standard_conforming_strings = on;\nALTER USER baserow PASSWORD '%s';\n" "$_q" | psql_sys
}
pg_pass() {   # pg_pass <file>: PG_PASS as docker compose reads it, or stop
  _rc=0; _pw=$(env_get PG_PASS "$1") || _rc=$?
  [ "$_rc" = 0 ] || { say "PG_PASS cannot be read from $1 (see above)." >&2; exit 1; }
  [ -n "$_pw" ] || { say "PG_PASS is empty in $1." >&2; exit 1; }
  printf '%s' "$_pw"
}
# one_setting_per_line <file>: every line is empty, a comment or one whole NAME=value, so that
# the names checked below are the names Compose reads. A quoted value ends on its own line
# (at the first quote with no \ before it, as Compose ends it), with nothing after it.
one_setting_per_line() {
  awk -v sq="'" '
    { sub(/\r$/, ""); if (NR == 1) sub(/^\357\273\277/, "") }
    index($0, "\r") { bad(); next }
    /^[ \t]*(#.*)?$/ { next }
    !/^[ \t]*(export[ \t]+)?[A-Za-z_][A-Za-z0-9_]*[ \t]*=/ { bad(); next }
    {
      v = substr($0, index($0, "=") + 1); sub(/^[ \t]+/, "", v)
      c = substr(v, 1, 1)
      if (c != sq && c != "\"") next
      for (p = 2; p <= length(v); p++) if (substr(v, p, 1) == c && substr(v, p - 1, 1) != "\\") break
      if (p > length(v) || substr(v, p + 1) !~ /^[ \t]*(#.*)?$/) bad()
    }
    function bad() { printf "Line %d of the settings in the backup (env) is not one NAME=value.\n", NR; failed = 1 }
    END { exit failed }' "$1"
}
# The names in a .env that choose which programs run, or how Compose and Docker are run.
CODE_NAMES='[A-Za-z0-9_]+_IMAGE|EDABLO_VERSION|COMPOSE_[A-Za-z0-9_]+|DOCKER_[A-Za-z0-9_]+'
code_names() {   # code_names <file>...: each such name once
  cat "$@" | sed -n -E "s/^[[:space:]]*(export[[:space:]]+)?($CODE_NAMES)[[:space:]]*[=:].*/\2/p" | sort -u
}
line_of() { grep -E "^[[:space:]]*(export[[:space:]]+)?$1[[:space:]]*[=:]" "$2" | tail -n 1 || true; }
drop_line() {   # drop_line NAME <file>
  { grep -v -E "^[[:space:]]*(export[[:space:]]+)?$1[[:space:]]*[=:]" "$2" || true; } > "$2.k"
  chmod 600 "$2.k"; mv "$2.k" "$2"
}
# keep_code <current .env> <new .env>: the programs this installation runs now stay (every
# image and the edablo version), and so does how Compose is run, whatever the backup's .env
# says. The files of this folder (compose, db-setup) belong to the version in use, and an
# older image does not run with them (T2451: an older panel cannot read the database password
# db-setup makes). The database of an older backup is brought up to date by the migrations at
# start. COMPOSE_PROFILES (which parts are switched on) comes from the backup like any other
# setting. A line the two files share unchanged is left where it is.
keep_code() {
  for _k in $(code_names "$1" "$2" | grep -v -x COMPOSE_PROFILES); do
    _now=$(line_of "$_k" "$1")
    _was=$(line_of "$_k" "$2")
    [ "$_now" != "$_was" ] || continue
    [ -n "$_now" ] || [ "$_k" != EDABLO_IMAGE ] || continue
    drop_line "$_k" "$2"
    if [ -n "$_now" ]; then
      printf '%s\n' "$_now" >> "$2"
      say "Kept from this installation: $_now (the backup had: ${_was:-nothing})"
    else
      say "Not taken from the backup, this installation does not set it: $_was"
    fi
  done
}
# new_server <new .env>: with no installation to keep them from, the programs the backup names
# run. Compose's own settings do not, apart from the parts switched on and the project's name.
new_server() {
  for _k in $(code_names "$1" | grep -E '^(COMPOSE|DOCKER)_' | grep -v -x -E 'COMPOSE_PROFILES|COMPOSE_PROJECT_NAME'); do
    say "Not taken from the backup: $(line_of "$_k" "$1")"
    drop_line "$_k" "$1"
  done
}
# other_programs <new .env> <edablo image already shown>: the images it names that are not the
# ones the files of this folder name themselves.
other_programs() {
  _e=$(env_get EDABLO_IMAGE "$1") || _e=
  _v=$(env_get EDABLO_VERSION "$1") || _v=
  [ -z "$_e" ] || [ "$_e:${_v:-stable}" = "$2" ] || say "  EDABLO_IMAGE=$_e:${_v:-stable}"
  for _k in $(code_names "$1" | grep '_IMAGE$' | grep -v -x EDABLO_IMAGE); do
    _is=$(env_get "$_k" "$1") || _is="(cannot be read)"
    _def=$(sed -n "s/.*[\$]{$_k:-\([^}\$]*\)}.*/\1/p" docker-compose.yml 2>/dev/null | head -n 1)
    [ -z "$_is" ] || [ "$_is" = "$_def" ] || say "  $_k=$_is"
  done
}
stop_all_but_postgres() {
  _s=$(docker compose ps --services --status running | grep -vx postgres || true)
  [ -z "$_s" ] || docker compose stop $_s
  docker compose up -d --wait postgres
}

# The files of one volume. stage: the backup into .restore-new. swap: what is in use moves
# to .restore-old (a mark says when all of it has), then .restore-new moves in. back: the
# reverse of a swap, from any point of it, also halfway. Moving inside one volume is a
# rename: no copy, no second size on disk.
# SCAN reads an archive to its end before anything is unpacked as root: it may hold files,
# folders and links that stay inside the volume, nothing else.
SCAN='
import gzip, posixpath, sys, tarfile
root = sys.argv[1]
def no(why, name=""):
    print("  " + why + (": " + ascii(name)[:200] if name else ""))
    sys.exit(1)
links = set()
try:
    raw = gzip.GzipFile(fileobj=sys.stdin.buffer)
    with tarfile.open(fileobj=raw, mode="r|") as t:
        for m in t:
            parts = [x for x in m.name.split("/") if x not in ("", ".")]
            if m.name.startswith("/") or ".." in parts:
                no("a name that leaves the folder", m.name)
            if any("/".join(parts[:i]) in links for i in range(1, len(parts))):
                no("a file placed through a link", m.name)
            if m.issym():
                to = posixpath.normpath(posixpath.join(root, *parts[:-1], m.linkname))
                if to != root and not to.startswith(root + "/"):
                    no("a link that leaves the folder", m.name)
                links.add("/".join(parts))
            elif m.islnk():
                if m.linkname.startswith("/") or ".." in m.linkname.split("/"):
                    no("a link that leaves the folder", m.name)
            elif not (m.isreg() or m.isdir()):
                no("a device or another special file", m.name)
            if m.isreg() and m.mode & 0o6000:
                no("a program with special rights (setuid)", m.name)
    while raw.read(1 << 20):
        pass
except (tarfile.TarError, EOFError, OSError, ValueError) as e:
    no("not a complete archive (" + type(e).__name__ + ")")
'
scan() {   # scan <service folder>: reads the archive from stdin
  docker compose run --rm --no-deps -T --entrypoint python3 panel -c "$SCAN" "$1"
}
STAGE='d=$1; rm -rf "$d/.restore-new"; mkdir "$d/.restore-new"; tar -C "$d/.restore-new" -xzf -'
SWAP='d=$1 k=$2; cd "$d"; [ ! -e .restore-old ]; mkdir .restore-old
  find . -mindepth 1 -maxdepth 1 ! -name .restore-old ! -name .restore-new ! -name "$k" -exec mv -t .restore-old {} +
  touch .restore-old/.all-moved
  find .restore-new -mindepth 1 -maxdepth 1 ! -name "$k" -exec mv -t . {} +
  if [ -n "$k" ] && [ -d ".restore-new/$k" ]; then
    # Not mv -n: since coreutils 9.2 it fails when it skips a file.
    mkdir -p "$k"
    for f in ".restore-new/$k"/* ".restore-new/$k"/.[!.]*; do
      [ -e "$f" ] || continue; [ -e "$k/${f##*/}" ] || mv "$f" "$k/"
    done
  fi
  rm -rf .restore-new'
BACK='d=$1 k=$2; cd "$d"; [ -d .restore-old ] || exit 0
  if [ -e .restore-old/.all-moved ]; then
    mkdir -p .restore-new
    find . -mindepth 1 -maxdepth 1 ! -name .restore-old ! -name .restore-new ! -name "$k" -exec mv -t .restore-new {} +
    rm .restore-old/.all-moved
  fi
  find .restore-old -mindepth 1 -maxdepth 1 -exec mv -t . {} +
  rmdir .restore-old; rm -rf .restore-new'
UNSTAGE='rm -rf "$1/.restore-new"'
FORGET='rm -rf "$1/.restore-old"'
HAS_OLD='[ -d "$1/.restore-old" ] && echo yes || true'

db_swap() {
  psql_sys <<SQL
SELECT pg_terminate_backend(pid) FROM pg_stat_activity
 WHERE datname IN ('baserow', '$NEW_DB') AND pid <> pg_backend_pid();
BEGIN;
ALTER DATABASE baserow RENAME TO $OLD_DB;
ALTER DATABASE $NEW_DB RENAME TO baserow;
COMMIT;
SQL
}
db_back() {
  db_exists "$OLD_DB" || return 0
  psql_sys <<SQL
SELECT pg_terminate_backend(pid) FROM pg_stat_activity
 WHERE datname IN ('baserow', '$OLD_DB') AND pid <> pg_backend_pid();
BEGIN;
ALTER DATABASE baserow RENAME TO $NEW_DB;
ALTER DATABASE $OLD_DB RENAME TO baserow;
COMMIT;
DROP DATABASE $NEW_DB;
SQL
}

# Turns back what the swap did, newest first. Every part says if it failed, and the
# message then names what is still where.
did_db=0 did_files_b=0 did_files_p=0 did_env=0 did_pw=0 env_created=0
turn_back() {
  _ok=0
  rm -f .env.new .env.new.k
  if [ "$did_env" = 1 ]; then mv .env.before-restore .env || _ok=1; fi
  if [ "$did_pw" = 1 ] && [ -f .env ]; then
    _pw=$(env_get PG_PASS .env) && set_password "$_pw" || _ok=1
  fi
  [ "$did_files_p" = 0 ] || vol_panel "$BACK" || _ok=1
  [ "$did_files_b" = 0 ] || vol_baserow "$BACK" || _ok=1
  [ "$did_db" = 0 ] || db_back || _ok=1
  return $_ok
}
leftovers() {   # what a restore set aside and is still here; empty = nothing
  db_exists "$OLD_DB" && say "  database   $OLD_DB  (in the postgres volume)"
  [ "$(vol_baserow "$HAS_OLD" </dev/null)" != yes ] || say "  files      .restore-old  in the volume baserow_data"
  [ "$(vol_panel "$HAS_OLD" </dev/null)" != yes ] || say "  files      .restore-old  in the volume panel_data"
  [ ! -f .env.before-restore ] || say "  settings   .env.before-restore"
  return 0
}

# feed <part> <command>: one part of the backup into the command, opened on the way when it
# is encrypted: the opened data never lies on the disk (.env alone does, in $work, 0700).
# A pipe reports only its last command, so an opening that fails leaves a mark.
work= ext=
open_part() {
  if [ -z "$ext" ]; then cat "$src/$1"; return; fi
  { sed -n '/^AGE-SECRET-KEY-1/{s/[^0-9A-Z-]//g;p;q;}' "$keyfile"; cat "$src/$1.age"; } \
    | docker run --rm -i --network none --entrypoint python3 "$image" -m backend.age_crypt open
}
feed() {
  _p=$1; shift
  # "|| return 1": in `feed ... || ...` the shell does not stop at a failed command by itself.
  { open_part "$_p" || : > "$work/failed"; } | "$@" || return 1
  [ ! -e "$work/failed" ] || { say "$_p of the backup could not be opened to its end."; return 1; }
}

phase=check
on_exit() {
  rc=$?
  trap - EXIT INT TERM
  trap '' HUP          # the clean-up below runs to its end
  set +e
  [ -z "$work" ] || rm -rf "$work"
  [ "$rc" = 0 ] && [ "$phase" = done ] && return 0
  case $phase in
    check)
      [ "$env_created" = 0 ] || rm -f .env
      say "Nothing changed." ;;
    prepare)
      say "The restore failed while unpacking the backup (code $rc). Removing the unpacked copy ..."
      psql_sys -c "DROP DATABASE IF EXISTS $NEW_DB" >/dev/null
      vol_baserow "$UNSTAGE"; vol_panel "$UNSTAGE"
      [ "$env_created" = 0 ] || rm -f .env
      if [ -f .env ]; then docker compose up -d; fi
      say "Nothing changed: the installation runs again with its old data."
      say "The lines above say why. A full disk is a common cause: df -h, $D system df." ;;
    swap)
      say "The restore failed while switching to the backup (code $rc). Turning back ..."
      turn_back
      # Judge by what is on disk, not by which command complained: a step that failed
      # may have had nothing to do.
      left=$(leftovers)
      if [ -z "$left" ]; then
        psql_sys -c "DROP DATABASE IF EXISTS $NEW_DB" </dev/null >/dev/null
        vol_baserow "$UNSTAGE" </dev/null; vol_panel "$UNSTAGE" </dev/null
        if [ "$env_created" = 1 ]; then rm -f .env
        else docker compose up -d </dev/null; fi
        say "Turned back: the installation runs again with its old data."
      else
        say "Turning back did not finish. Nothing has been deleted; this is still set aside:"
        say "$left"
        say "The services stay stopped. Run ./restore.sh --undo to put it back,"
        say "then $D compose up -d if it does not start them."
      fi ;;
    started)
      say "The backup is in place, but the installation did not start (code $rc)."
      say "Look at: $D compose logs panel. To go back to the data before: ./restore.sh --undo" ;;
    undo)
      say "--undo did not finish (code $rc). Nothing has been deleted; run it again." ;;
    forget)
      say "--forget did not finish (code $rc); run it again." ;;
  esac
  exit 1
}
trap on_exit EXIT
# HUP: the SSH connection was lost. Without it the script died here and left the panel
# stopped (T2344, measured on a clean server).
trap 'exit 130' INT TERM HUP

# ── --forget / --undo ─────────────────────────────────────────────────────────
if [ "$mode" = forget ]; then
  [ -f .env ] || { say "No .env here: run this inside the installation folder."; exit 1; }
  phase=forget
  docker compose up -d --wait postgres
  psql_sys -c "DROP DATABASE IF EXISTS $OLD_DB"
  vol_baserow "$FORGET"; vol_panel "$FORGET"
  rm -f .env.before-restore
  phase=done
  say "Deleted what the last restore replaced. ./restore.sh --undo is no longer possible."
  exit 0
fi
if [ "$mode" = undo ]; then
  [ -f .env ] || { say "No .env here: run this inside the installation folder."; exit 1; }
  docker compose up -d --wait postgres </dev/null
  db_exists "$OLD_DB" || { say "There is nothing to undo: no earlier restore left its data here."; exit 1; }
  printf 'This puts back the data from before the last restore; what was done since is lost. Type "undo": '
  read -r answer
  [ "$answer" = undo ] || exit 1
  phase=undo
  stop_all_but_postgres
  did_db=1 did_pw=1
  [ "$(vol_baserow "$HAS_OLD" </dev/null)" != yes ] || did_files_b=1
  [ "$(vol_panel "$HAS_OLD" </dev/null)" != yes ] || did_files_p=1
  [ ! -f .env.before-restore ] || did_env=1
  turn_back
  docker compose up -d
  phase=done
  say "Back to the data from before the restore. The panel is starting: $D compose logs -f panel"
  exit 0
fi

# ── 1. check the backup; nothing changes here ─────────────────────────────────
[ ! -f "$src/db.dump.age" ] || ext=.age
for f in "db.dump$ext" "baserow_data.tar.gz$ext" "panel_data.tar.gz$ext" "env$ext" SHA256SUMS; do
  [ -f "$src/$f" ] || { say "$src/$f is missing."; exit 1; }
done
# No --quiet: busybox (Alpine) does not know it.
( cd "$src" && sha256sum -c SHA256SUMS >/dev/null ) || { say "The backup is damaged (checksums)."; exit 1; }
work=$(mktemp -d)
if [ -n "$ext" ]; then
  [ -n "$keyfile" ] || { say "This backup is encrypted: ./restore.sh --key <key file> $src"; exit 1; }
fi
# T2514: which image opens an encrypted backup. The one installed here; a name that came with
# the backup runs only on a server without an installation, and only after it was shown.
image= asked=$yes      # --yes asks nothing, at this point or later
if [ -f .env ]; then
  image=$(env_get EDABLO_IMAGE .env) || image=
  _v=$(env_get EDABLO_VERSION .env) || _v=
  [ -n "$image" ] || [ -z "$ext" ] || { say "EDABLO_IMAGE is not in .env (see .env.example)."; exit 1; }
  image="$image:${_v:-stable}"
else
  image=$(head -n 1 "$src/image" 2>/dev/null) || image=
  case $image in
    '') [ -z "$ext" ] || { say "$src/image is missing."; exit 1; } ;;
    -*|*[!A-Za-z0-9._:/@-]*) say "$src/image does not hold the name of an image."; exit 1 ;;
  esac
  say "There is no installation here: the backup brings its own settings and program versions."
  say "The edablo image it names, which will run on this server: ${image:-(see EDABLO_IMAGE in $src/env)}"
  if [ "$yes" = 0 ]; then
    printf 'Type "restore" to run it and put the backup %s here: ' "$src"
    read -r answer
    [ "$answer" = restore ] || exit 1
    yes=1
  fi
fi
open_part env > "$work/env" || { say "The backup cannot be opened: the key is for another backup, or Docker cannot run $image."; exit 1; }
one_setting_per_line "$work/env" || { say "backup.sh copies .env as it is: put each setting on one line there and make a new backup."; exit 1; }
new_pw=$(pg_pass "$work/env")
[ ! -f .env ] || pg_pass .env >/dev/null
if [ -z "$ext" ] && command -v gzip >/dev/null; then
  for f in baserow_data.tar.gz panel_data.tar.gz; do
    gzip -t "$src/$f" 2>/dev/null || { say "$src/$f is damaged (not a complete archive)."; exit 1; }
  done
fi
if [ ! -f .env ]; then
  # A new server: there is no installation to protect yet, and compose needs a .env.
  new_server "$work/env"
  other=$(other_programs "$work/env" "$image")
  if [ -n "$other" ]; then
    say "The backup also names these programs, which will run on this server:"
    say "$other"
    if [ "$asked" = 0 ]; then
      printf 'Type "restore" to run them: '
      read -r answer
      [ "$answer" = restore ] || exit 1
    fi
  fi
  cp "$work/env" .env; chmod 600 .env; own .env; env_created=1
fi
docker compose up -d --wait postgres </dev/null
list=$(open_part db.dump 2>/dev/null | pg pg_restore --list 2>&1) \
  || { say "The database copy cannot be read:"; say "$list" | tail -n 3; exit 1; }
dump_major=$(say "$list" | sed -n 's/^;[[:space:]]*Dumped from database version: \([0-9]*\).*/\1/p')
server_major=$(psql_sys -c "SHOW server_version_num" </dev/null | cut -c1-2)
[ -n "$dump_major" ] || { say "The database copy does not say which Postgres made it."; exit 1; }
[ "$dump_major" -le "$server_major" ] || {
  say "The database copy comes from Postgres $dump_major; this server runs $server_major."
  say "Use a Postgres image of version $dump_major or newer (POSTGRES_IMAGE in .env)."; exit 1; }
if db_exists "$OLD_DB" || [ "$(vol_baserow "$HAS_OLD" </dev/null)" = yes ] \
   || [ "$(vol_panel "$HAS_OLD" </dev/null)" = yes ]; then
  say "An earlier restore left the data it replaced here. First run either"
  say "  ./restore.sh --forget   (delete it), or  ./restore.sh --undo   (put it back)"
  exit 1
fi

for f in baserow_data:/baserow/data panel_data:/data; do
  feed "${f%%:*}.tar.gz" scan "${f#*:}" </dev/null \
    || { say "${f%%:*}.tar.gz is not an archive made by backup.sh, or it is damaged."; exit 1; }
done

if [ "$yes" = 0 ]; then
  printf 'This REPLACES all data of this installation with %s. Type "restore": ' "$src"
  read -r answer
  [ "$answer" = restore ] || exit 1
fi

# ── 2. unpack next to the data in use ─────────────────────────────────────────
phase=prepare
# A backup names the panel's own role (edablo_panel) as owner of its tables: the role has
# to exist in this server before the database is loaded. db-setup makes it (a no-op when
# it is there); after the switch `docker compose up -d` runs it again for the rights.
stop_all_but_postgres
say "the panel's database role ..."
docker compose run --rm --no-deps -T db-setup </dev/null >/dev/null
say "database ..."
psql_sys -c "DROP DATABASE IF EXISTS $NEW_DB"
pg createdb -U baserow -O baserow "$NEW_DB"
feed db.dump pg pg_restore -U baserow -d "$NEW_DB" --exit-on-error
say "uploaded files (baserow_data) ..."
feed baserow_data.tar.gz vol_baserow "$STAGE"
say "pages and settings (panel_data) ..."
# /data/backups (the database copies the panel takes itself) is kept: they may be newer
# than this backup, and nothing else holds them. Copies in the backup are added to it.
feed panel_data.tar.gz vol_panel "$STAGE"

# ── 3. swap ───────────────────────────────────────────────────────────────────
phase=swap
say "switching to the backup ..."
did_db=1;      db_swap >/dev/null
did_files_b=1; vol_baserow "$SWAP"
did_files_p=1; vol_panel "$SWAP"
if [ "$env_created" = 0 ]; then
  did_env=1
  cp -p .env .env.before-restore; chmod 600 .env.before-restore
  cp "$work/env" .env.new; chmod 600 .env.new
  keep_code .env .env.new
  own .env.new
  mv .env.new .env
fi
# The password of the database volume may differ from the restored .env.
did_pw=1; set_password "$new_pw"

phase=started
docker compose up -d
phase=done
say "Restored. The panel is starting: $D compose logs -f panel  until \"installation ready\"."
say "The data it replaced is kept: ./restore.sh --undo puts it back,"
say "./restore.sh --forget deletes it (it takes as much space as before)."
