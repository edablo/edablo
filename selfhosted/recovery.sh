#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# Recovery inside the panel (Workspace > Recovery) for this installation: off, nightly or
# any minute.
#
#   ./recovery.sh               what it is set to, what it holds, how much disk is free
#   ./recovery.sh nightly       switch it on: a copy of the database every night, and the owner
#                               can open a night in the panel and bring back single rows
#   ./recovery.sh minute        nightly, and every change is recorded as it happens: the owner
#                               can open any minute of the last days (EDABLO_RECOVERY_DAYS, 3).
#                               It says how much disk that takes and asks; --yes does not ask.
#                               The database is not restarted and keeps nothing for it.
#   ./recovery.sh now           make a copy now (e.g. before a large import)
#   ./recovery.sh off           switch it off; the copies made so far stay on the disk
#   ./recovery.sh off --delete  switch it off and delete the copies
#
# When your user may not use Docker, it asks for your sudo password and goes on as root.
#
# Off is the default, and off means nothing runs and nothing is stored. Switched on, one
# more service runs (`recovery`), with a memory limit, and the copies take disk: one night
# is roughly a fifth of the database, seven nights stay (EDABLO_RECOVERY_KEEP in .env), and
# opening a night needs, for a while, free disk of twice the database plus 1 GB.
# Level "minute" takes more: a compressed copy of the whole database for every day kept and
# one more, and the changes of those days. When the disk gets low it keeps fewer days and
# then stops recording; the live database is never held up by it.
#
# This is not the backup of the server: the copies lie on the same disk as the database.
# Keep making ./backup.sh and send that folder elsewhere. README, "Recovery in the panel".
set -eu
. "$(dirname "$0")/env-read.sh"
with_docker sh "$0" "$@"
say() { printf '%s\n' "$*"; }
usage() { say "Usage: ./recovery.sh [nightly | minute [--yes] | now | off [--delete]]"; exit 1; }
cd "$(dirname "$0")"
[ -f .env ] || { say "No .env here: run this inside the installation folder."; exit 1; }

value() { rc=0; v=$(env_get "$1") || rc=$?; [ "$rc" != 2 ] || { say "$1 cannot be read from .env (see above)."; exit 1; }; printf '%s' "$v"; }
put_env() {   # put_env NAME value: replaces the line, or adds it
  tmp=$(mktemp .env.XXXXXX)
  ENV_N="$1" ENV_V="$2" awk 'BEGIN { n = ENVIRON["ENV_N"]; v = ENVIRON["ENV_V"] }
    index($0, n "=") == 1 { if (!done) print n "=" v; done = 1; next }
    { print }
    END { if (!done) print n "=" v }' .env > "$tmp" || { rm -f "$tmp"; exit 1; }
  chmod --reference=.env "$tmp" 2>/dev/null || chmod 600 "$tmp"
  own "$tmp"
  mv "$tmp" .env
}
profiles() {   # COMPOSE_PROFILES without `recovery`
  value COMPOSE_PROFILES | tr ',' '\n' | tr -d ' ' | grep -vx -e recovery -e '' | paste -sd, - || true
}
level() { l=$(value EDABLO_RECOVERY | tr 'A-Z' 'a-z'); case $l in nightly|minute) say "$l" ;; *) say off ;; esac; }
running() { [ -n "$(docker compose ps -q "$1" 2>/dev/null)" ]; }
mb() { awk -v b="${1:-0}" 'BEGIN { m = b / 1048576; printf (m < 1000 ? "%d MB" : "%.1f GB"), (m < 1000 ? m : m / 1024) }'; }
sql() { docker compose exec -T postgres psql -U baserow -d baserow -X -q -tA -F '|' -c "$1" 2>/dev/null; }
# The tables in the schema `panel` belong to the panel: they are read and cleared as its
# role, never as the superuser. What comes out of them is data: a number is digits only.
panel_sql() { docker compose exec -T postgres psql -U edablo_panel -d baserow -X -q -tA -F '|' -c "$1" 2>/dev/null; }
digits() { printf '%s' "$1" | tr -cd '0-9'; }
fits() {   # fits nightly|minute: do the image and the files of this folder both know the level?
  # The two travel separately (README, "Update"), so one can be newer than the other.
  # Said here, in words, before anything is written to .env.
  word=receive; [ "$1" = minute ] || word=pg_dump
  if ! grep -q '^  recovery:' docker-compose.yml 2>/dev/null || ! grep -q "$word" recovery-worker.sh 2>/dev/null \
     || ! grep -q "$1" db-setup.sh 2>/dev/null; then
    say "The files of this folder are older than this script and do not know the level \"$1\"."
    say "Unpack the files of your version (README, section 6 \"Update\"), then run this again."
    say "Nothing was changed."
    exit 1
  fi
  if running panel; then rc=0; docker compose exec -T panel sh -c "grep -q \"^${2} = \" /app/backend/recovery_selfhosted.py" >/dev/null 2>&1 || rc=$?
  else rc=0; docker compose run --rm --no-deps -T --entrypoint sh panel -c "grep -q \"^${2} = \" /app/backend/recovery_selfhosted.py" >/dev/null 2>&1 || rc=$?
  fi
  if [ "$rc" != 0 ]; then
    say "The edablo image of this installation ($(value EDABLO_IMAGE):$(value EDABLO_VERSION)) is older than the files"
    say "of this folder and has no Recovery at the level \"$1\" in the panel. Update the image first:"
    say "    $D compose pull && $D compose up -d"
    say "(with a number in EDABLO_VERSION, put the new number there first; README, section 6"
    say "\"Update\"), then run this again. Nothing was changed."
    exit 1
  fi
}
switch_on() {   # switch_on nightly|minute
  others=$(profiles)
  put_env EDABLO_RECOVERY "$1"
  put_env COMPOSE_PROFILES "${others:+$others,}recovery"
  if running panel; then
    # db-setup gives the database role of the service what this level needs; the panel and
    # jobs read the new setting. Postgres itself is not restarted.
    docker compose up -d
    return 0
  fi
  say "Set in .env. Recovery starts with: $D compose up -d"
  return 1
}

cmd=${1:-status}
case $cmd in
  status)
    [ $# -le 1 ] || usage
    say "Recovery in the panel: $(level)"
    [ "$(level)" != off ] || { say "Switch it on with: ./recovery.sh nightly   (or: ./recovery.sh minute)"; exit 0; }
    running recovery || { say "The service is NOT running. Start it with: $D compose up -d"; exit 1; }
    row=$(panel_sql "SELECT (SELECT count(*) FROM panel.recovery_points), used_bytes, free_bytes, db_bytes, COALESCE(backup_error, ''), EXTRACT(epoch FROM now() - beat_at)::int, backup_at, keep_nights FROM panel.recovery_worker WHERE id = 1") || row=''
    [ -n "$row" ] || { say "The service has not reported yet. Its log: $D compose logs recovery"; exit 0; }
    IFS='|' read -r n used free db err age at keep <<EOF
$row
EOF
    n=$(digits "$n") used=$(digits "$used") free=$(digits "$free") db=$(digits "$db") age=$(digits "$age") keep=$(digits "$keep")
    say "Copies: $n (every night at $at, the $keep newest stay), $(mb "$used") on the disk"
    say "Free disk: $(mb "$free"). Opening a night needs about $(mb $(( 2 * db + 1073741824 ))) for a while."
    [ -z "$err" ] || say "THE LAST COPY WAS NOT MADE: $err"
    if [ "$(level)" = minute ]; then
      row=$(panel_sql "SELECT COALESCE(to_char(history_from, 'YYYY-MM-DD HH24:MI'), ''), COALESCE(to_char(history_to, 'YYYY-MM-DD HH24:MI'), ''), COALESCE(history_bytes, 0), COALESCE(history_error, ''), COALESCE(keep_days, 0), (history_to > now() - interval '3 minutes')::int FROM panel.recovery_worker WHERE id = 1") || row=''
      IFS='|' read -r hfrom hto hbytes herr hdays fresh <<EOF
$row
EOF
      hbytes=$(digits "$hbytes") hdays=$(digits "$hdays") fresh=$(digits "$fresh")
      if [ -z "$hfrom" ]; then
        say "Any minute: not yet. The first base copy is being made${herr:+ ($herr)}."
      elif [ "${fresh:-0}" = 1 ] && [ -z "$herr" ]; then
        say "Any minute: from $hfrom UTC to now ($hdays days stay), $(mb "$hbytes") on the disk"
      else
        say "Any minute: from $hfrom UTC to ${hto:-?} UTC, $(mb "$hbytes") on the disk"
        say "THE RECORD OF CHANGES STANDS STILL: ${herr:-the service does not report it}"
      fi
    fi
    [ "${age:-0}" -le 120 ] || say "The service has been silent for $age seconds. Its log: $D compose logs recovery"
    ;;
  nightly)
    [ $# -eq 1 ] || usage
    one_at_a_time
    fits nightly NIGHTLY
    was=$(level)
    if switch_on nightly; then
      if [ "$was" = minute ]; then
        say "Recovery is at level nightly. The record of changes and its base copies are being removed;"
        say "the nights stay. What it holds: ./recovery.sh"
      else
        say "Recovery is on: Workspace > Recovery in the panel. The first copy is being made now;"
        say "after that one every night. What it holds: ./recovery.sh"
      fi
    fi
    say "It is not the backup of the server: keep making ./backup.sh and send it elsewhere."
    ;;
  minute)
    yes=0
    case ${2:-} in '') ;; --yes) yes=1 ;; *) usage ;; esac
    [ $# -le 2 ] || usage
    one_at_a_time
    fits minute MINUTE
    days=$(value EDABLO_RECOVERY_DAYS); case $days in ''|*[!0-9]*|0|???*) days=3 ;; esac
    say "Level \"minute\": every change of the database is recorded as it happens, and the owner"
    say "can open any minute of the last $days days in the panel (and any of the last nights)."
    say "The database is NOT restarted for it and keeps nothing for it: when the recording"
    say "stops for any reason, the database goes on as if it were not there."
    row=$(sql "SELECT (SELECT COALESCE(sum(pg_database_size(oid)), 0)::bigint FROM pg_database WHERE datallowconn)") || row=''
    free=$(docker compose exec -T postgres df -B1 --output=avail /var/lib/postgresql/data 2>/dev/null | tail -1 | tr -cd '0-9') || free=''
    if [ -n "$row" ]; then
      copies=$(( (days + 1) * row / 2 )); open=$(( 2 * row + 1073741824 ))
      say ""
      say "Disk (the database is $(mb "$row") now${free:+, $(mb "$free") is free}):"
      say "  about $(mb "$copies") for $(( days + 1 )) base copies (one a night, compressed),"
      say "  plus the changes of $days days: little when people edit rows, about the size of"
      say "  the data for every large import and for every backup that is opened,"
      say "  1 GB that the database itself keeps of its last changes (a fixed amount),"
      say "  and $(mb "$open") free for a while when a minute is opened."
      say "When less than 1 GB is free it keeps fewer days, then stops recording and says so."
      if [ -n "$free" ] && [ "$free" -lt $(( row / 2 + open + 1073741824 )) ]; then
        say ""
        say "NOT ENOUGH FREE DISK for this level now: at least $(mb $(( row / 2 + open + 1073741824 ))) is needed. Free some"
        say "space first, or stay with: ./recovery.sh nightly"
        exit 1
      fi
    else
      say ""
      say "The database does not answer now, so its size is not known. As a rule: half the"
      say "database for each of $(( days + 1 )) base copies, plus the changes of $days days."
    fi
    if [ "$yes" != 1 ]; then
      [ -t 0 ] || { say ""; say "Not switched on: nobody to ask. Run it in a terminal, or with --yes."; exit 1; }
      printf '\nSwitch it on? [y/N] '
      read -r answer || answer=''
      case $answer in y|Y|yes|YES) ;; *) say "Nothing was changed."; exit 1 ;; esac
    fi
    if switch_on minute; then
      say "Recovery is at level minute: Workspace > Recovery in the panel. The first base copy is"
      say "being made now; any minute can be opened from when it is done. See: ./recovery.sh"
    fi
    say "It is not the backup of the server: keep making ./backup.sh and send it elsewhere."
    ;;
  now)
    [ $# -eq 1 ] || usage
    [ "$(level)" != off ] && running recovery || { say "Recovery is not on. Switch it on with: ./recovery.sh nightly"; exit 1; }
    docker compose exec -T -u postgres recovery touch /recovery/points/.now
    say "A copy is being made. It shows in Workspace > Recovery in a minute or two; ./recovery.sh says when."
    ;;
  off)
    delete=0
    case ${2:-} in '') ;; --delete) delete=1 ;; *) usage ;; esac
    [ $# -le 2 ] || usage
    one_at_a_time
    put_env EDABLO_RECOVERY off
    put_env COMPOSE_PROFILES "$(profiles)"
    docker compose --profile recovery rm -sf recovery >/dev/null 2>&1 || true
    if running panel; then
      docker compose up -d
      # What an opened night left in the database, and the worker's two tables.
      panel_sql "DO \$\$ DECLARE r record; BEGIN
             IF to_regclass('panel.recovery_jobs') IS NOT NULL THEN
               FOR r IN SELECT DISTINCT snap_schema FROM panel.recovery_jobs
                         WHERE source IN ('nightly', 'pitr') AND status IN ('running', 'ready') AND snap_schema ~ '^snap_[a-z0-9_]+\$' LOOP
                 EXECUTE format('DROP SCHEMA IF EXISTS %I CASCADE', r.snap_schema);
                 IF to_regclass('panel.snapshots') IS NOT NULL THEN DELETE FROM panel.snapshots WHERE schema_name = r.snap_schema; END IF;
               END LOOP;
               UPDATE panel.recovery_jobs SET status = 'expired' WHERE source IN ('nightly', 'pitr') AND status IN ('running', 'ready');
             END IF;
             DROP TABLE IF EXISTS panel.recovery_worker, panel.recovery_points;
           END \$\$" >/dev/null || say "Note: the database did not answer; an opened night may still be listed under Snapshots."
    fi
    if [ "$delete" = 1 ]; then
      project=$(docker compose config --format json 2>/dev/null | sed -n 's/^  "name": "\(.*\)",\{0,1\}$/\1/p' | head -1)
      docker volume rm "${project:-edablo}_recovery_data" >/dev/null 2>&1 \
        && say "Recovery is off and its copies are deleted." \
        || say "Recovery is off. The copies could not be deleted ($D volume rm ${project:-edablo}_recovery_data)."
    else
      say "Recovery is off. The copies stay on the disk; delete them with: ./recovery.sh off --delete"
    fi
    ;;
  *) usage ;;
esac
