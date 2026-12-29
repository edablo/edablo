#!/bin/bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# T2642: Recovery of a self-hosted installation, levels "nightly" and "minute". Run by the
# service `recovery` of docker-compose.yml (image: postgres), never by hand.
#
# What it does, in one loop:
#   1. every night (EDABLO_RECOVERY_AT) and once when it is first switched on: a copy of the
#      database, `pg_dump -Fc --schema=public`, into /recovery/points/<YYYYMMDD_HHMM>.dump.
#      Nothing is stopped for it. The EDABLO_RECOVERY_KEEP newest stay.
#   2. when the panel asks (a row in panel.recovery_jobs, phase 'queued'): loads that night
#      into a throwaway Postgres INSIDE THIS CONTAINER (/recovery/work, unix socket only),
#      and copies the company's tables -- nothing else -- into the sandbox schema of the live
#      database, where the panel compares them with today's rows. Then the throwaway goes.
#   3. every 30 s: what it holds and how much disk and memory there is, into
#      panel.recovery_worker and panel.recovery_points, for the Recovery screen.
#
# Level "minute" adds (and keeps everything above):
#   4. the record of changes: `pg_receivewal` follows the live database like a standby and
#      writes every change into /recovery/wal as it happens. NO replication slot: when this
#      container is down, slow or out of disk, Postgres does not wait for it and its disk
#      does not grow. The price is a hole when it was away too long; then the record starts
#      anew from a fresh base copy (the nights bridge it). Two things make a hole rare:
#      the stream is written as it comes and compressed afterwards (a recorder that
#      compresses while it receives fell behind a 1 GB write in the trial), and db-setup
#      asks Postgres to keep a FIXED 1 GB of its last changes (wal_keep_size), whoever reads.
#   5. a base copy every night (`pg_basebackup`, compressed) into /recovery/base/<id>;
#      EDABLO_RECOVERY_DAYS of them and of the changes stay.
#   6. opening a chosen second: the newest base copy before it is unpacked into
#      /recovery/work and a throwaway Postgres replays the changes up to that second. From
#      there on it is step 2.
#
# The panel has no docker socket and never sees a backup file; the database is the only
# thing the two share. This container reaches Postgres and nothing else (network `db`).
#
# Database role: edablo_recovery (db-setup.sh): not a superuser. It may READ everything
# (pg_read_all_data, for the copy) and acts as edablo_panel for what it writes, so the
# sandbox belongs to the panel like every snapshot. At level "minute" it may also open a
# replication connection and close the current change file (pg_switch_wal).
#
# When it is killed in the middle (restart of the server, out of memory): the next start
# removes /recovery/work, drops the half-made sandbox and marks the job failed. Live rows
# are never written here -- only the sandbox schema.
set -uo pipefail

BASE=/recovery
POINTS=$BASE/points
WORK=$BASE/work
BASES=$BASE/base
WAL=$BASE/wal
SECRET=/run/edablo-db/recovery-password

if [ "$(id -u)" = 0 ]; then
  # The volume is root's when it is new. Hand it to postgres and drop root for good.
  mkdir -p "$POINTS" "$WORK"
  chown postgres:postgres "$BASE" "$POINTS" "$WORK"
  exec gosu postgres bash "$0" "$@"
fi
chmod 700 "$BASE" "$POINTS" "$WORK"      # as their owner: the copies are the company's rows

say() { printf '[recovery] %s\n' "$*"; }

LEVEL=$(printf '%s' "${EDABLO_RECOVERY:-off}" | tr 'A-Z' 'a-z')
case $LEVEL in nightly|minute) ;; *)
  say "EDABLO_RECOVERY is \"$LEVEL\": nothing to do. Switch it on with ./recovery.sh nightly"
  while :; do sleep 3600; done ;;
esac

AT=${EDABLO_RECOVERY_AT:-02:30}
case $AT in [01][0-9]:[0-5][0-9]|2[0-3]:[0-5][0-9]) ;; *) say "EDABLO_RECOVERY_AT=\"$AT\" is not HH:MM; using 02:30"; AT=02:30 ;; esac
KEEP=${EDABLO_RECOVERY_KEEP:-7}
case $KEEP in ''|*[!0-9]*|0|????*) say "EDABLO_RECOVERY_KEEP=\"$KEEP\" is not a number from 1 to 999; using 7"; KEEP=7 ;; esac
DAYS=${EDABLO_RECOVERY_DAYS:-3}
case $DAYS in ''|*[!0-9]*|0|???*) say "EDABLO_RECOVERY_DAYS=\"$DAYS\" is not a number from 1 to 99; using 3"; DAYS=3 ;; esac
SUPER=${RECOVERY_SUPERUSER:-baserow}    # the superuser's NAME in a base copy (the throwaway asks no password)
case $SUPER in *[!a-zA-Z0-9_]*|'') SUPER=baserow ;; esac
MARGIN=$((1024 * 1024 * 1024))          # never eat the last GB of the disk
MIN_MEMORY=$((300 * 1024 * 1024))

export PGHOST=${PGHOST:-postgres} PGPORT=${PGPORT:-5432} PGDATABASE=${PGDATABASE:-baserow}
export PGUSER=edablo_recovery PGCONNECT_TIMEOUT=10
for _i in $(seq 1 60); do [ -s "$SECRET" ] && break; sleep 2; done
[ -s "$SECRET" ] || { say "No password for the role edablo_recovery ($SECRET). Run: sudo docker compose up -d"; sleep 60; exit 1; }
PGPASSWORD=$(cat "$SECRET"); export PGPASSWORD

# psql against the LIVE database. `live` reads as edablo_recovery; `panel` writes as edablo_panel.
# search_path: a schema named like the role this logs in as must never be read for a table.
PATH_OPT='-c search_path=pg_catalog,public'
live()  { PGOPTIONS="$PATH_OPT -c client_min_messages=warning" psql -X -q -v ON_ERROR_STOP=1 -tA -F '|' -c "$1"; }
panel() { PGOPTIONS='-c role=edablo_panel -c client_min_messages=warning' psql -X -q -v ON_ERROR_STOP=1 -tA -F '|' -c "$1"; }
# The throwaway inside this container: its own superuser, no password, no network.
SOCK=$WORK/sock
SUSER=scratch SDB=point                 # a night: a new empty cluster. A minute: the copy's own names.
throw() { env -u PGPASSWORD PGOPTIONS="$PATH_OPT" psql -X -q -h "$SOCK" -p 5432 -U "$SUSER" -d "$SDB" -v ON_ERROR_STOP=1 -tA -c "$1"; }

for _i in $(seq 1 60); do live "SELECT 1" >/dev/null 2>&1 && break; sleep 2; done
live "SELECT 1" >/dev/null || { say "Postgres does not let the role edablo_recovery in. Run: sudo docker compose up -d"; sleep 60; exit 1; }

# This worker's own two tables (it is the only writer). Owned by edablo_panel: the panel reads them.
panel "CREATE SCHEMA IF NOT EXISTS panel;
CREATE TABLE IF NOT EXISTS panel.recovery_worker (
  id integer PRIMARY KEY, level text NOT NULL DEFAULT '', beat_at timestamptz NOT NULL DEFAULT now(),
  free_bytes bigint, used_bytes bigint, db_bytes bigint, mem_avail_bytes bigint, mem_limit_bytes bigint,
  last_backup_at timestamptz, backup_error text, keep_nights integer, backup_at text);
CREATE TABLE IF NOT EXISTS panel.recovery_points (
  id text PRIMARY KEY, made_at timestamptz NOT NULL, bytes bigint NOT NULL DEFAULT 0, db_bytes bigint NOT NULL DEFAULT 0);
ALTER TABLE panel.recovery_worker ADD COLUMN IF NOT EXISTS history_from timestamptz,
  ADD COLUMN IF NOT EXISTS history_to timestamptz, ADD COLUMN IF NOT EXISTS history_bytes bigint,
  ADD COLUMN IF NOT EXISTS history_error text, ADD COLUMN IF NOT EXISTS keep_days integer,
  ADD COLUMN IF NOT EXISTS cluster_bytes bigint;" \
  || { say "Could not make the status tables."; sleep 60; exit 1; }

q() { printf "%s" "${1//\'/\'\'}"; }     # a text for a '...' literal

# ── the throwaway ───────────────────────────────────────────────────────────
scratch_stop() {
  [ -d "$WORK/pg" ] && pg_ctl -D "$WORK/pg" stop -m immediate >/dev/null 2>&1
  rm -rf "${WORK:?}/pg" "${WORK:?}/sock" "${WORK:?}/log"
}
scratch_start() {
  scratch_stop
  SUSER=scratch SDB=point
  mkdir -p "$SOCK" && chmod 700 "$SOCK" || return 1
  env -u PGPASSWORD initdb -D "$WORK/pg" -U scratch --auth=trust -E UTF8 >/dev/null || return 1
  # Small on purpose: it shares the server with the live database. No network at all.
  env -u PGPASSWORD pg_ctl -D "$WORK/pg" -w -t 120 -l "$WORK/log" start -o "-c listen_addresses='' \
    -c unix_socket_directories=$SOCK -c port=5432 -c fsync=off -c synchronous_commit=off \
    -c full_page_writes=off -c wal_level=minimal -c max_wal_senders=0 -c autovacuum=off \
    -c shared_buffers=32MB -c work_mem=8MB -c maintenance_work_mem=32MB -c max_connections=10 \
    -c max_parallel_workers_per_gather=0 -c max_wal_size=256MB" >/dev/null || return 1
  env -u PGPASSWORD createdb -h "$SOCK" -p 5432 -U scratch -T template0 point || return 1
  # The copy carries its own `public`.
  throw "DROP SCHEMA public CASCADE" >/dev/null
}

# ── what the panel shows ────────────────────────────────────────────────────
BACKUP_ERR=''        # why the last nightly copy was not made; '' = it was
LAST_BACKUP=''       # epoch of the last copy made by this run
free_bytes() { df -B1 --output=avail "$BASE" 2>/dev/null | tail -1 | tr -cd '0-9'; }
mem_avail()  { awk '/^MemAvailable:/ { printf "%d", $2 * 1024 }' /proc/meminfo 2>/dev/null; }
mem_limit()  { _m=$(cat /sys/fs/cgroup/memory.max 2>/dev/null || cat /sys/fs/cgroup/memory/memory.limit_in_bytes 2>/dev/null); case $_m in ''|max|*[!0-9]*) echo 0 ;; *) echo "$_m" ;; esac; }

report() {
  local free used db rows='' f id sz dbb ts
  local hfrom=NULL hto=NULL hbytes=0 herr=NULL cl=0
  free=$(free_bytes); used=$(du -sb "$POINTS" 2>/dev/null | cut -f1); db=$(live "SELECT pg_database_size(current_database())" 2>/dev/null)
  if [ "$LEVEL" = minute ]; then
    hbytes=$(du -sbc "$BASES" "$WAL" 2>/dev/null | tail -1 | cut -f1)
    cl=$(cluster_bytes)
    f=$(history_from); [ -z "$f" ] || hfrom="to_timestamp($f)"
    f=$(history_to);   [ -z "$f" ] || hto="to_timestamp($f)"
    f=${WAL_ERR:-$BASE_ERR}
    [ -z "$f" ] || herr="'$(q "$f")'"
  fi
  for f in "$POINTS"/*.dump; do
    [ -f "$f" ] || continue
    id=$(basename "$f" .dump)
    case $id in [0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]_[0-9][0-9][0-9][0-9]) ;; *) continue ;; esac
    sz=$(stat -c %s "$f"); ts=$(stat -c %Y "$f"); dbb=$(tr -cd '0-9' < "$POINTS/$id.meta" 2>/dev/null)
    rows="$rows${rows:+,}('$id', to_timestamp($ts), $sz, ${dbb:-0})"
  done
  panel "BEGIN;
INSERT INTO panel.recovery_worker (id) VALUES (1) ON CONFLICT (id) DO NOTHING;
UPDATE panel.recovery_worker SET level='$LEVEL', beat_at=now(), history_from=$hfrom, history_to=$hto,
  history_bytes=${hbytes:-0}, history_error=$herr, keep_days=$DAYS, cluster_bytes=${cl:-0}, free_bytes=${free:-0}, used_bytes=${used:-0},
  db_bytes=${db:-0}, mem_avail_bytes=$(mem_avail), mem_limit_bytes=$(mem_limit),
  backup_error=$( [ -n "$BACKUP_ERR" ] && printf "'%s'" "$(q "$BACKUP_ERR")" || echo NULL ),
  last_backup_at=COALESCE($( [ -n "$LAST_BACKUP" ] && echo "to_timestamp($LAST_BACKUP)" || echo NULL ), last_backup_at),
  keep_nights=$KEEP, backup_at='$AT' WHERE id=1;
DELETE FROM panel.recovery_points;
$( [ -n "$rows" ] && echo "INSERT INTO panel.recovery_points (id, made_at, bytes, db_bytes) VALUES $rows;" )
COMMIT;" >/dev/null 2>&1 || say "could not report (the database does not answer)"
  # A job that waits for its turn is alive: without this the panel would call it abandoned.
  panel "UPDATE panel.recovery_jobs SET phase_at=now() WHERE status='running' AND phase='queued' AND source IN ('nightly','pitr')" >/dev/null 2>&1 || true
}

# ── a long step still says it is alive ──────────────────────────────────────
# The heavy command runs in the background; meanwhile the phase of the job is touched,
# the record of changes is looked after and the status is reported, as in the main loop.
PHASE='' LAST_REPORT=0
tick() {
  [ -z "$JOB" ] || [ -z "$PHASE" ] || set_phase "$PHASE"
  wal_tick
  if [ $(( $(date +%s) - LAST_REPORT )) -ge 30 ]; then report; LAST_REPORT=$(date +%s); fi
}
ticking() {
  local pid
  "$@" &
  pid=$!
  while kill -0 "$pid" 2>/dev/null; do
    sleep 5 & wait $!
    kill -0 "$pid" 2>/dev/null && tick
  done
  wait "$pid"
}

# ── the nightly copy ────────────────────────────────────────────────────────
make_point() {
  local id tmp db free est newest
  id=$(date +%Y%m%d_%H%M)
  [ ! -e "$POINTS/$id.dump" ] || return 0
  rm -f "$POINTS"/.*.partial
  db=$(live "SELECT pg_database_size(current_database())") || { BACKUP_ERR="the database did not answer"; return 1; }
  newest=$(ls -1t "$POINTS"/*.dump 2>/dev/null | head -1)
  if [ -n "$newest" ]; then est=$(( $(stat -c %s "$newest") * 3 / 2 )); else est=$(( db / 2 )); fi
  free=$(free_bytes)
  if [ "${free:-0}" -lt $(( est + MARGIN )) ]; then
    BACKUP_ERR="not enough free disk (about $(( (est + MARGIN) / 1048576 )) MB needed, $(( ${free:-0} / 1048576 )) MB free)"
    say "no copy tonight: $BACKUP_ERR"; return 1
  fi
  tmp="$POINTS/.$id.partial"
  say "copy $id ..."
  if ticking nice -n 10 pg_dump -Fc --schema=public --no-owner --no-acl -f "$tmp" && pg_restore -l "$tmp" >/dev/null; then
    printf '%s\n' "$db" > "$POINTS/$id.meta"
    mv "$tmp" "$POINTS/$id.dump"
    BACKUP_ERR=''; LAST_BACKUP=$(date +%s)
    say "copy $id made ($(( $(stat -c %s "$POINTS/$id.dump") / 1024 )) KB)"
  else
    rm -f "$tmp"
    BACKUP_ERR="the copy failed (a full disk is the usual cause)"
    say "copy $id FAILED"; return 1
  fi
  # The KEEP newest stay.
  ls -1 "$POINTS" | sed -n 's/^\([0-9]\{8\}_[0-9]\{4\}\)\.dump$/\1/p' | sort -r | tail -n +$((KEEP + 1)) | while read -r old; do
    rm -f "$POINTS/$old.dump" "$POINTS/$old.meta"; say "removed the older copy $old"
  done
}

LAST_TRY=0
backup_due() {
  local today now
  [ -e "$POINTS/.now" ] && { rm -f "$POINTS/.now"; return 0; }            # ./recovery.sh now
  now=$(date +%s)
  [ $(( now - LAST_TRY )) -ge 3600 ] || return 1                         # a failed one is tried again in an hour
  ls "$POINTS"/*.dump >/dev/null 2>&1 || return 0                        # the first one, right away
  today=$(date +%Y%m%d)
  ls "$POINTS"/"$today"_*.dump >/dev/null 2>&1 && return 1               # tonight's is made
  [ "$(date +%H%M)" \> "${AT%:*}${AT#*:}" ] || [ "$(date +%H%M)" = "${AT%:*}${AT#*:}" ]
}

# ── level "minute": the record of changes ───────────────────────────────────
RECV_PID='' RECV_TRY=0
WAL_ERR=''           # why the record stands still; '' = it runs
BASE_ERR=''          # why the last base copy was not made; '' = it was
BASE_TRY=0
WAL_LOG=$BASE/wal.log
segments() { ls -1 "$WAL" 2>/dev/null | grep -E '^[0-9A-F]{24}(\.gz)?$' | sort; }   # complete files, packed or not
bases()    { ls -1 "$BASES" 2>/dev/null | grep -E '^[0-9]{8}_[0-9]{4}$' | sort; }
meta()     { sed -n "s/^$2=//p" "$BASES/$1/meta" 2>/dev/null | tr -cd '0-9A-F' | head -c 40; }
cluster_bytes() { live "SELECT COALESCE(sum(pg_database_size(oid)), 0)::bigint FROM pg_database WHERE datallowconn" 2>/dev/null; }
recv_alive() { [ -n "$RECV_PID" ] && kill -0 "$RECV_PID" 2>/dev/null; }
recv_stop()  { recv_alive && { kill "$RECV_PID" 2>/dev/null; wait "$RECV_PID" 2>/dev/null; }; RECV_PID=''; }
# (pg_stat_replication hides its details from a role without pg_read_all_stats; a role's own
# sessions in pg_stat_activity are always its to see.)
streaming()  { recv_alive && live "SELECT 1 FROM pg_stat_activity WHERE usename = current_user AND backend_type = 'walsender' AND application_name = 'pg_receivewal' LIMIT 1" 2>/dev/null | grep -qx 1; }

history_from() {   # the end of the oldest base copy: from there on every second can be opened
  local b s; b=$(bases | head -1)
  [ -n "$b" ] || return 0
  s=$(meta "$b" stop)
  [ -n "$s" ] && echo $(( s + 1 ))
}
history_to() {     # now while the record runs; otherwise the last complete file, less a minute
  [ -n "$(bases | head -1)" ] || return 0
  if [ -z "$WAL_ERR" ] && recv_alive; then date +%s; return 0; fi
  local last; last=$(segments | tail -1)
  [ -n "$last" ] && echo $(( $(stat -c %Y "$WAL/$last") - 60 ))
}

start_anew() {     # a hole, or another database than the one recorded: nothing here fits any more
  say "the record of changes starts anew: $1"
  recv_stop
  find "${BASES:?}" "${WAL:?}" -mindepth 1 -delete 2>/dev/null
  BASE_TRY=0
}

wal_tick() {
  [ "$LEVEL" = minute ] || return 0
  local free now line; free=$(free_bytes); now=$(date +%s)
  if recv_alive; then
    if [ "${free:-0}" -lt "$MARGIN" ]; then
      if [ "$(bases | wc -l)" -gt 1 ]; then
        drop_base "$(bases | head -1)" "the disk is nearly full"
      else
        recv_stop
        WAL_ERR="the disk of the server is nearly full ($(( ${free:-0} / 1048576 )) MB free); free some space"
        say "the record of changes stops: $WAL_ERR"
      fi
    elif [ -n "$WAL_ERR" ] && streaming; then
      WAL_ERR=''; say "the record of changes runs"
    fi
    # Pack what is complete, a few files a turn, at low priority. The two newest stay as
    # they came: the recorder continues from them after a restart.
    segments | grep -v '\.gz$' | head -n -2 | head -8 | while read -r line; do
      [[ $line =~ ^[0-9A-F]{24}$ ]] && nice -n 15 gzip -1 -f "$WAL/$line"
    done
    return 0
  fi
  if [ -n "$RECV_PID" ]; then          # it ended by itself: why?
    wait "$RECV_PID" 2>/dev/null; RECV_PID=''
    line=$(grep -v '^$' "$WAL_LOG" 2>/dev/null | tail -1 | cut -c1-300)
    if grep -q 'has already been removed' "$WAL_LOG" 2>/dev/null; then
      start_anew "the database no longer has the changes made while this service was away"
    else
      WAL_ERR="the connection to the database for the record of changes ended${line:+ ($line)}"
      say "$WAL_ERR"
    fi
  fi
  [ "${free:-0}" -ge $(( MARGIN + 268435456 )) ] || { WAL_ERR="the disk of the server is nearly full ($(( ${free:-0} / 1048576 )) MB free); free some space"; return 0; }
  [ $(( now - RECV_TRY )) -ge 15 ] || return 0
  RECV_TRY=$now
  mkdir -p "$WAL" "$BASES" 2>/dev/null
  if ! [ -w "$WAL" ]; then
    [ "$WAL_ERR" = "the folder of the record of changes cannot be written" ] || say "the record of changes stops: its folder cannot be written"
    WAL_ERR="the folder of the record of changes cannot be written"; return 0
  fi
  : > "$WAL_LOG"
  # No slot (see the top of this file). --no-loop: a lost connection ends it, and this
  # function decides what that means.
  pg_receivewal -D "$WAL" --no-loop --status-interval=5 >>"$WAL_LOG" 2>&1 &
  RECV_PID=$!
  [ -n "$WAL_ERR" ] || WAL_ERR="it is starting"
}

close_segment() {  # close the current change file and wait until it is here, complete
  local seg i
  panel "UPDATE panel.recovery_worker SET beat_at=now() WHERE id=1" >/dev/null 2>&1    # a commit after every earlier second
  seg=$(live "SELECT pg_walfile_name(pg_switch_wal())" 2>/dev/null | tr -cd '0-9A-F')
  [ ${#seg} -eq 24 ] || return 1
  for i in $(seq 1 60); do { [ -f "$WAL/$seg" ] || [ -f "$WAL/$seg.gz" ]; } && return 0; sleep 1; done
  return 1
}

drop_base() {      # drop_base <id> <why>: a base copy, and the changes only it needed
  local first f
  [[ $1 =~ ^[0-9]{8}_[0-9]{4}$ ]] || return 0
  find "${BASES:?}/${1:?}" -delete 2>/dev/null; say "removed the base copy $1 ($2)"
  first=$(meta "$(bases | head -1)" first)
  [ ${#first} -eq 24 ] || return 0
  # The newest complete file always stays: the record continues from it after a restart.
  segments | sed '$d' | while read -r f; do
    [[ $f =~ ^[0-9A-F]{24}(\.gz)?$ ]] && [[ ${f%.gz} < $first ]] && rm -f "${WAL:?}/${f:?}"
  done
}

make_base() {
  local id tmp cl free est newest first ident
  id=$(date +%Y%m%d_%H%M)
  [ ! -d "$BASES/$id" ] || return 0
  find "${BASES:?}" -mindepth 1 -maxdepth 1 -name '.*.partial' -exec rm -rf {} + 2>/dev/null
  # A base copy counts only while the record runs and has one complete file to continue from.
  streaming || { BASE_ERR="the record of changes does not run yet"; return 1; }
  [ -n "$(segments | head -1)" ] || close_segment || { BASE_ERR="the record of changes has no complete file yet"; return 1; }
  cl=$(cluster_bytes) || { BASE_ERR="the database did not answer"; return 1; }
  newest=$(bases | tail -1)
  if [ -n "$newest" ]; then est=$(( $(du -sb "$BASES/$newest" | cut -f1) * 3 / 2 )); else est=$(( ${cl:-0} / 2 )); fi
  free=$(free_bytes)
  if [ "${free:-0}" -lt $(( est + MARGIN )) ]; then
    BASE_ERR="not enough free disk for a base copy (about $(( (est + MARGIN) / 1048576 )) MB needed, $(( ${free:-0} / 1048576 )) MB free)"
    say "no base copy: $BASE_ERR"; return 1
  fi
  first=$(live "SELECT pg_walfile_name(pg_current_wal_lsn())" | tr -cd '0-9A-F')
  ident=$(live "SELECT system_identifier FROM pg_control_system()" | tr -cd '0-9')
  tmp="$BASES/.$id.partial"
  say "base copy $id ..."
  # Its own changes travel with it (-X stream), so it is whole by itself. The rate limit
  # keeps the disk of the live database free for its own work.
  if ticking nice -n 10 pg_basebackup -D "$tmp" -Ft --compress=gzip:1 -X stream --checkpoint=fast \
       --max-rate=100M -l edablo_recovery >"$BASE/base.log" 2>&1 \
     && [ -s "$tmp/base.tar.gz" ] && [ -s "$tmp/pg_wal.tar.gz" ] && recv_alive; then
    printf 'stop=%s\nfirst=%s\ncluster=%s\n' "$(date +%s)" "$first" "${cl:-0}" > "$tmp/meta"
    mv "$tmp" "$BASES/$id"
    printf '%s\n' "$ident" > "$BASES/.ident"
    BASE_ERR=''
    say "base copy $id made ($(( $(du -sb "$BASES/$id" | cut -f1) / 1048576 )) MB)"
  else
    find "${tmp:?}" -delete 2>/dev/null
    BASE_ERR="the base copy failed ($(grep -v '^$' "$BASE/base.log" 2>/dev/null | tail -1 | cut -c1-200))"
    say "base copy $id FAILED: $BASE_ERR"; return 1
  fi
  # DAYS stay: the newest base copy that is at least that old, and everything after it.
  local cut keep='' b
  cut=$(( $(date +%s) - DAYS * 86400 ))
  for b in $(bases); do [ "$(meta "$b" stop)" -le "$cut" ] && keep=$b; done
  [ -z "$keep" ] || for b in $(bases); do [[ $b < $keep ]] && drop_base "$b" "older than $DAYS days"; done
  return 0
}

base_due() {
  [ "$LEVEL" = minute ] || return 1
  local now newest; now=$(date +%s)
  [ $(( now - BASE_TRY )) -ge 3600 ] || { [ -e "$BASES/.now" ] && [ $(( now - BASE_TRY )) -ge 30 ]; } || return 1
  streaming || return 1
  [ -e "$BASES/.now" ] && { rm -f "${BASES:?}/.now"; return 0; }
  newest=$(bases | tail -1)
  [ -n "$newest" ] || return 0                                              # the first one, right away
  [ "${newest%_*}" = "$(date +%Y%m%d)" ] && return 1                        # tonight's is made
  [ "$(date +%H%M)" \> "${AT%:*}${AT#*:}" ] || [ "$(date +%H%M)" = "${AT%:*}${AT#*:}" ]
}

# The throwaway for a chosen second: the newest base copy before it, then the changes up to it.
scratch_pitr() {   # scratch_pitr <epoch>
  local t=$1 b best='' pg=$WORK/pg
  for b in $(bases); do [ "$(meta "$b" stop)" -lt "$t" ] && best=$b; done
  [ -n "$best" ] || return 1
  scratch_stop
  SUSER=$SUPER SDB=$PGDATABASE
  mkdir -p "$SOCK" "$pg" && chmod 700 "$SOCK" "$pg" || return 1
  tar -xzf "$BASES/$best/base.tar.gz" -C "$pg" && tar -xzf "$BASES/$best/pg_wal.tar.gz" -C "$pg/pg_wal" \
    || { echo "unpack failed: No space left on device?" >> "$WORK/log"; return 1; }
  rm -f "${pg:?}/postmaster.pid" "${pg:?}/postmaster.opts"
  printf 'local all all trust\n' > "$pg/pg_hba.conf"       # this copy: no network, no password
  cat >> "$pg/postgresql.auto.conf" <<CONF
restore_command = 'if test -f $WAL/%f; then cp $WAL/%f %p; else test -f $WAL/%f.gz && gzip -dc $WAL/%f.gz > %p; fi'
recovery_target_time = '$(date -u -d "@$t" '+%Y-%m-%d %H:%M:%S+00')'
recovery_target_action = 'promote'
CONF
  : > "$pg/recovery.signal"
  # Small on purpose, and nothing of the live server's settings that costs memory or opens a door.
  env -u PGPASSWORD pg_ctl -D "$pg" -w -t 86400 -l "$WORK/log" start -o "-c listen_addresses='' \
    -c unix_socket_directories=$SOCK -c port=5432 -c hot_standby=off -c fsync=off -c synchronous_commit=off \
    -c full_page_writes=off -c archive_mode=off -c max_wal_senders=0 -c autovacuum=off -c ssl=off \
    -c shared_preload_libraries='' -c shared_buffers=32MB -c work_mem=8MB -c maintenance_work_mem=32MB \
    -c max_parallel_workers_per_gather=0 -c max_wal_size=256MB -c logging_collector=off" >/dev/null
  # pg_ctl comes back as soon as the server replays (it takes no connections until it has
  # reached the second and opened): wait for that, as long as the server lives.
  local up=''
  while [ -s "$pg/postmaster.pid" ] && kill -0 "$(head -1 "$pg/postmaster.pid")" 2>/dev/null; do
    throw "SELECT pg_is_in_recovery()" 2>/dev/null | grep -qx f && { up=1; break; }
    sleep 1
  done
  [ -n "$up" ] || { tail -5 "$WORK/log" 2>/dev/null; return 1; }
  throw "SELECT to_regclass('public.database_table') IS NOT NULL" | grep -qx t
}

# ── opening a night or a minute ─────────────────────────────────────────────
JOB='' SNAP=''
set_phase() { panel "UPDATE panel.recovery_jobs SET phase='$1', phase_at=now() WHERE id=$JOB" >/dev/null 2>&1 || true; }
finish() {   # finish ready|error [message]
  panel "UPDATE panel.recovery_jobs SET status='$1', error=$( [ -n "${2:-}" ] && printf "'%s'" "$(q "$2")" || echo NULL ), phase='', phase_at=now(), ready_at=now() WHERE id=$JOB" >/dev/null 2>&1 \
    || say "job $JOB: could not write the result"
}
fail() {
  say "job $JOB FAILED: $1"
  [ -z "$SNAP" ] || panel "DROP SCHEMA IF EXISTS $SNAP CASCADE" >/dev/null 2>&1
  scratch_stop
  finish error "$1"
}
with_heartbeat() {   # with_heartbeat <phase> <command...>
  PHASE=$1; shift
  set_phase "$PHASE"
  ticking "$@"
  local rc=$?
  PHASE=''
  return $rc
}
load_point() {
  # Tables and rows only: a read-only sandbox needs no index, and they are most of the time.
  # Not every statement of a copy has to succeed in a throwaway; the check comes after.
  env -u PGPASSWORD -u PGOPTIONS nice -n 10 pg_restore -h "$SOCK" -p 5432 -U scratch -d point --no-owner --no-acl \
    --section=pre-data --section=data "$1" 2>"$WORK/restore.err"
  throw "SELECT to_regclass('public.database_table') IS NOT NULL" | grep -qx t
}
copy_tables() {
  # shellcheck disable=SC2086  # TARGS is a list of -t arguments by construction
  # At low priority: the recorder of level "minute" must keep up with what this writes.
  env -u PGPASSWORD -u PGOPTIONS nice -n 10 pg_dump -h "$SOCK" -p 5432 -U "$SUSER" -d "$SDB" -Fc --section=pre-data --section=data $TARGS \
    | PGOPTIONS='-c role=edablo_panel' nice -n 10 pg_restore -d "$PGDATABASE" --no-owner --no-acl
}

open_job() {   # JOB TENANT POINT SNAP APPS EXCLUDE SOURCE TARGET (the row the panel wrote)
  local tenant=$2 point=$3 apps=$5 exclude=${6:-0} source=${7:-nightly} target=${8:-} file free need db dbb mem tids csv rels msels subs t msg
  JOB=$1 SNAP=''
  case $JOB in ''|*[!0-9]*) return 0 ;; esac
  # Nothing of the row is trusted as text: every part is checked before it reaches SQL.
  [[ $4 =~ ^snap_[a-z0-9_]+$ ]] || { finish error "the request was not understood (sandbox name)"; return 0; }
  SNAP=$4
  if [ "$source" = pitr ]; then
    [ "$LEVEL" = minute ] || { fail "This installation does not keep a record of changes (./recovery.sh minute switches it on)."; return 0; }
    [[ $target =~ ^[0-9]{9,11}$ ]] || { fail "the request was not understood (the minute)"; return 0; }
  else
    [[ $point =~ ^[0-9]{8}_[0-9]{4}$ ]] || { fail "the request was not understood (backup name)"; return 0; }
  fi
  [[ $apps =~ ^[0-9]+(,[0-9]+)*$ ]] || { fail "the request was not understood (company)"; return 0; }
  [[ $exclude =~ ^[0-9]+$ ]] || exclude=0
  say "job $JOB: opening $point for $tenant into $SNAP"
  file="$POINTS/$point.dump"
  [ "$source" = pitr ] || [ -f "$file" ] || { fail "That backup is no longer on the server. Pick another night."; return 0; }

  # Second line of defence (the panel refused already, from what was reported a moment ago).
  db=$(live "SELECT pg_database_size(current_database())" 2>/dev/null); dbb=''
  [ "$source" = pitr ] || dbb=$(tr -cd '0-9' < "$POINTS/$point.meta" 2>/dev/null)
  [ "${dbb:-0}" -gt "${db:-0}" ] && db=$dbb
  [ "$source" = pitr ] && db=$(cluster_bytes)         # the whole database server is unpacked
  need=$(( 2 * ${db:-0} + MARGIN )); free=$(free_bytes)
  [ "${free:-0}" -ge "$need" ] || { fail "Not enough free disk on the server to open this backup: it needs about $(( need / 1048576 )) MB for a while and $(( ${free:-0} / 1048576 )) MB is free."; return 0; }
  mem=$(mem_avail)
  [ -z "$mem" ] || [ "$mem" -ge "$MIN_MEMORY" ] || { fail "Not enough free memory on the server to open a backup now ($(( mem / 1048576 )) MB available, $(( MIN_MEMORY / 1048576 )) MB needed)."; return 0; }

  set_phase preparing
  if [ "$source" = pitr ]; then
    # The chosen second may be in the file that is still being written: close it first.
    recv_alive && { close_segment || say "job $JOB: the current change file did not arrive in a minute; going on with what is here"; }
    msg=''
    [ -n "$(for t in $(bases); do [ "$(meta "$t" stop)" -lt "$target" ] && echo y; done)" ] \
      || msg="That minute is older than the record of changes kept on this server. Pick a later one, or open a night."
    [ -z "$msg" ] || { fail "$msg"; return 0; }
    with_heartbeat loading scratch_pitr "$target"; t=$?
    SUSER=$SUPER SDB=$PGDATABASE          # scratch_pitr ran in the background: its names again
    if [ $t -ne 0 ]; then
      msg="The copy of that minute could not be built (see: sudo docker compose logs recovery)."
      grep -q 'recovery ended before configured recovery target was reached' "$WORK/log" 2>/dev/null \
        && msg="That minute is not in the record of changes (it stood still at that time). Pick an earlier minute, or open a night."
      grep -q 'No space left on device' "$WORK/log" 2>/dev/null && msg="The disk of the server filled up while the copy of that minute was built."
      fail "$msg"; return 0
    fi
  else
    scratch_start || { fail "The throwaway database did not start (see: sudo docker compose logs recovery)."; return 0; }
    with_heartbeat loading load_point "$file" || { tail -5 "$WORK/restore.err" 2>/dev/null; fail "The backup could not be read (a damaged file or a full disk)."; return 0; }
  fi

  set_phase extracting
  tids=$(throw "SELECT id FROM public.database_table WHERE database_id IN ($apps) AND trashed=false AND id<>$exclude ORDER BY id") \
    || { fail "The tables of the company could not be listed."; return 0; }
  tids=$(echo $tids)
  [ -n "$tids" ] || { fail "This backup has no tables of this company (it may be older than the company)."; return 0; }
  csv=${tids// /,}
  rels=$(throw "SELECT DISTINCT lrf.link_row_relation_id FROM database_linkrowfield lrf JOIN database_field f ON f.id=lrf.field_ptr_id WHERE f.table_id IN ($csv) AND f.trashed=false AND lrf.link_row_relation_id IS NOT NULL" 2>/dev/null); rels=$(echo $rels)
  # The multi-select junctions, found by field type, never by a name pattern (T1774).
  msels=$(throw "SELECT f.id FROM database_field f JOIN django_content_type ct ON ct.id=f.content_type_id WHERE f.table_id IN ($csv) AND f.trashed=false AND ct.model='multipleselectfield'" 2>/dev/null); msels=$(echo $msels)
  throw "ALTER SCHEMA public RENAME TO $SNAP" >/dev/null || { fail "The copy could not be prepared (rename)."; return 0; }
  # The per-type field tables (precision, formula, link target), as the copy itself has them (T1072).
  subs=$(throw "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace JOIN pg_attribute a ON a.attrelid=c.oid AND NOT a.attisdropped WHERE n.nspname='$SNAP' AND c.relkind='r' AND a.attname IN ('field_ptr_id','formulafield_ptr_id') GROUP BY c.relname ORDER BY c.relname" 2>/dev/null)
  subs=$(echo "$subs" | tr -cd 'a-z0-9_\n'); subs=$(echo $subs)
  TARGS=''
  for t in database_table database_field database_selectoption $subs; do TARGS="$TARGS -t $SNAP.$t"; done
  for t in $tids;  do TARGS="$TARGS -t $SNAP.database_table_$t"; done
  for t in $rels;  do TARGS="$TARGS -t $SNAP.database_relation_$t"; done
  for t in $msels; do TARGS="$TARGS -t $SNAP.database_multipleselect_$t"; done
  say "job $JOB: $(echo "$tids" | wc -w) tables, $(echo "$rels" | wc -w) links, $(echo "$msels" | wc -w) multi-selects, $(echo "$subs" | wc -w) field tables"

  panel "CREATE SCHEMA $SNAP" >/dev/null || { fail "The sandbox could not be made in the database."; return 0; }
  with_heartbeat extracting copy_tables || { fail "The company's tables could not be copied into the sandbox (a full disk is the usual cause)."; return 0; }

  set_phase "cleaning up"
  scratch_stop
  finish ready
  say "job $JOB: ready"
}

next_job() {
  local row
  row=$(panel "UPDATE panel.recovery_jobs SET phase='preparing', phase_at=now()
    WHERE id = (SELECT id FROM panel.recovery_jobs WHERE status='running' AND phase='queued' AND source IN ('nightly','pitr')
                ORDER BY id LIMIT 1 FOR UPDATE SKIP LOCKED)
    RETURNING id, regexp_replace(tenant_id, '[^a-zA-Z0-9_-]', '', 'g'), point_id, snap_schema,
              COALESCE(args->>'app_ids', ''), COALESCE(args->>'exclude', '0'), source,
              COALESCE(args->>'target', '')" 2>/dev/null) || return 0
  [ -n "$row" ] || return 0
  local IFS='|'
  # shellcheck disable=SC2086
  set -- $row
  unset IFS
  open_job "$@"
  JOB='' SNAP=''
}

# ── start: what a killed run left behind ────────────────────────────────────
scratch_stop
rm -rf "${WORK:?}"/* "$POINTS"/.*.partial 2>/dev/null
live "SELECT to_regclass('panel.recovery_jobs') IS NOT NULL" 2>/dev/null | grep -qx t && \
panel "SELECT id, snap_schema FROM panel.recovery_jobs WHERE status='running' AND source IN ('nightly','pitr') AND phase<>'queued'" 2>/dev/null \
  | while IFS='|' read -r JOB SNAP; do
      [[ $JOB =~ ^[0-9]+$ ]] || continue
      [[ $SNAP =~ ^snap_[a-z0-9_]+$ ]] || SNAP=''
      fail "The recovery service was restarted while it opened this backup. Live data was not touched; open it again."
    done
JOB='' SNAP=''
trap 'recv_stop; scratch_stop; exit 0' TERM INT

say "level $LEVEL: a copy every night at $AT (this container's clock: $(date +%H:%M\ %Z)), the $KEEP newest stay"
if [ "$LEVEL" = minute ]; then
  mkdir -p "$BASES" "$WAL" && chmod 700 "$BASES" "$WAL"
  find "${BASES:?}" -mindepth 1 -maxdepth 1 -name '.*.partial' -exec rm -rf {} + 2>/dev/null
  # A record made from another database (restore.sh put an older one back) fits nothing here.
  _id=$(live "SELECT system_identifier FROM pg_control_system()" 2>/dev/null | tr -cd '0-9')
  [ ! -s "$BASES/.ident" ] || [ -z "$_id" ] || [ "$_id" = "$(tr -cd '0-9' < "$BASES/.ident")" ] \
    || start_anew "the database is not the one this record was made from"
  say "level minute: every change is recorded, a base copy every night, $DAYS days stay"
elif [ -d "$BASES" ] || [ -d "$WAL" ]; then
  # Back from "minute": the base copies and the record of changes go, the nights stay.
  find "${BASE:?}/base" "${BASE:?}/wal" "${BASE:?}/wal.log" "${BASE:?}/base.log" -delete 2>/dev/null
  say "removed the base copies and the record of changes of level minute"
fi
while :; do
  wal_tick
  if backup_due; then LAST_TRY=$(date +%s); make_point; LAST_REPORT=0; fi
  if base_due; then BASE_TRY=$(date +%s); make_base; LAST_REPORT=0; fi
  if [ $(( $(date +%s) - LAST_REPORT )) -ge 30 ]; then report; LAST_REPORT=$(date +%s); fi
  live "SELECT to_regclass('panel.recovery_jobs') IS NOT NULL" 2>/dev/null | grep -qx t && next_job
  sleep 5 &
  wait $!
done
