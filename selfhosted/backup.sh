#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# Backs up one edablo installation: database, the two data volumes and .env.
#
#   ./backup.sh                  into ./backups/<date>-<time>/
#   ./backup.sh /mnt/x/today     into the folder you name (it must not exist yet)
#   ./backup.sh --keep 14        and delete the older ones in ./backups, keep the 14 newest
#   ./backup.sh --new-key FILE   make a key: from now on every backup is encrypted with it
#   ./backup.sh --nightly 03:00  every night by itself, keeping 14 (--nightly off stops it)
#
# Without a key, the first backup and --nightly offer to make one. They ask only at a terminal:
# in a script nothing is asked (with a terminal, as in ssh -t, add </dev/null).
#
# When your user may not use Docker, it asks for your sudo password and goes on as root; the
# files it makes belong to the owner of this folder all the same.
#
# The panel and Baserow are stopped while the copy is taken (usually a few minutes),
# so that the database and the files match, and started again afterwards -- also when
# the backup fails. The folder holds your secrets (.env): copy it off this server and
# keep it private. With a key (EDABLO_BACKUP_KEY in .env) every part is encrypted before
# it reaches the disk, in the open age format, and this server cannot open it again.
#
# The copy is written into a hidden folder next to the target (.<name>.partial) and gets
# its real name only when every part is complete and checked. A backup that fails (a full
# disk, a stopped command) is removed and the script ends with an error, so a folder with
# the target's name is always a whole backup.
set -eu
. "$(dirname "$0")/env-read.sh"
with_docker sh "$0" "$@"
say() { printf '%s\n' "$*"; }
usage() { say "Usage: ./backup.sh [--keep N] [folder] | --new-key FILE | --nightly HH:MM [--keep N] | --nightly off"; exit 1; }
number() { case $1 in ''|0|*[!0-9]*|????*) usage ;; esac; }
mode=backup keep='' at='' keyfile=''
while [ $# -gt 0 ]; do
  case $1 in
    --keep) [ $# -ge 2 ] || usage; number "$2"; keep=$2; shift 2 ;;
    --new-key) [ $# -eq 2 ] || usage; mode=key keyfile=$2; shift 2 ;;
    --nightly) [ $# -ge 2 ] || usage; mode=nightly at=$2; shift 2 ;;
    -*) usage ;;
    *) break ;;
  esac
done
[ $# -le 1 ] || usage
dest=${1:-}
case $keyfile in ''|/*) ;; *) keyfile="$PWD/$keyfile" ;; esac
[ -z "$dest" ] || case $dest in /*) ;; *) dest="$PWD/$dest" ;; esac
cd "$(dirname "$0")"
[ -f .env ] || { echo "No .env here: run this inside the installation folder."; exit 1; }
rc=0; image=$(env_get EDABLO_IMAGE) || rc=$?
[ "$rc" != 2 ] || { say "EDABLO_IMAGE cannot be read from .env (see above)."; exit 1; }
rc=0; version=$(env_get EDABLO_VERSION) || rc=$?
image="$image:${version:-stable}"
# The encryption runs in the edablo image: nothing to install, and no network.
needs_image() {
  case $image in :*) say "EDABLO_IMAGE is not in .env (see .env.example): the encryption runs in that image. Nothing changed."; exit 1 ;; esac
}
age() { docker run --rm -i --network none --entrypoint python3 "$image" -m backend.age_crypt "$@"; }

# make_key FILE -- a new key pair: the file with the private key; its public key in $public
make_key() {
  needs_image
  [ ! -e "$1" ] || { say "$1 already exists - nothing changed."; exit 1; }
  umask 077
  : > "$1"; chmod 600 "$1"      # not only umask: default ACLs override it
  age keygen </dev/null > "$1" || { rm -f "$1"; say "The key was not made."; exit 1; }
  public=$(sed -n 's/^# public key: \(age1[0-9a-z]*\)$/\1/p' "$1")
  [ -n "$public" ] || { rm -f "$1"; say "The key was not made."; exit 1; }
  own "$1"
}
# use_key -- from now on every backup is encrypted with $public
use_key() {
  : > .env.new; chmod 600 .env.new
  { grep -v '^EDABLO_BACKUP_KEY=' .env || true; printf 'EDABLO_BACKUP_KEY=%s\n' "$public"; } > .env.new
  own .env.new
  mv .env.new .env
}

# offer_key -- a person at a terminal, and no key yet: offers to encrypt the backups. The key
# comes into use only after they have shown that they have it; until then nothing is changed.
# Without a terminal (cron, a script) nothing is asked.
offer_key() {
  [ -t 0 ] && [ -t 1 ] || return 0
  rc=0; key=$(env_get EDABLO_BACKUP_KEY) || rc=$?
  [ "$rc" != 2 ] && [ -z "$key" ] || return 0
  say "A backup holds all your data and the secrets of this installation. Encrypt the backups? (recommended)"
  say "This makes a key that you must keep somewhere else than on this server, for example in your"
  say "password manager. Without that key nobody can open the backups, not even we."
  printf 'Encrypt the backups? [Y/n]: '
  read -r answer || { say ""; say "No answer - nothing changed."; exit 1; }
  case $answer in
    ''|y|Y|yes|Yes|YES) ;;
    n|N|no|No|NO) say "Not encrypted. To change that later: ./backup.sh --new-key edablo-backup-key.txt"
      return 0 ;;
    *) say "Not understood: \"$answer\". Nothing changed."; exit 1 ;;
  esac
  file="$PWD/edablo-backup-key.txt"
  make_key "$file"
  trap 'rm -f "$file"; say ""; say "The key was removed again. Nothing changed."' EXIT
  trap 'exit 130' INT TERM HUP
  secret=$(sed -n '/^AGE-SECRET-KEY-1/{p;q;}' "$file")
  say ""
  say "Your key. Copy this whole line to a safe place now:"
  say ""
  say "$secret"
  say ""
  tries=0
  while :; do
    printf 'From the copy you made, type the last 6 characters of the key: '
    read -r answer || exit 1
    [ "$(printf '%s' "$answer" | tr 'a-z' 'A-Z' | tr -d ' ')" != "$(printf '%s' "$secret" | tail -c 6)" ] || break
    tries=$((tries + 1))
    [ "$tries" -lt 3 ] || exit 1
    say "Those are not its last 6 characters."
  done
  trap '' INT TERM HUP      # .env names the key and the file is there, or neither
  use_key
  trap - EXIT INT TERM HUP
  say "Every backup from now on is encrypted. The key is also in the file $file:"
  say "copy the file off this server, then delete it here. Next to the backups it protects nothing."
  say ""
}

if [ "$mode" = key ]; then
  make_key "$keyfile"
  use_key
  say "Every backup from now on is encrypted. The key that opens it: $keyfile"
  say "MOVE that file off this server, to two safe places. Without it nobody can open the backups."
  exit 0
fi

if [ "$mode" = nightly ]; then
  [ -z "$dest" ] || usage
  # Everything is checked before a line of a crontab changes: a typing error must not cost the
  # nightly backup that is already there.
  if [ "$at" != off ]; then
    case $at in [01][0-9]:[0-5][0-9]|2[0-3]:[0-5][0-9]) ;; *) usage ;; esac
    case $PWD in *[!A-Za-z0-9_./-]*) say "The path $PWD has characters cron does not take."; exit 1 ;; esac
  fi
  command -v crontab >/dev/null || { say "There is no crontab on this server: install cron first."; exit 1; }
  mark="# edablo-backup $PWD"
  others=$(crontab -l 2>/dev/null | grep -vF "$mark" || true)
  # With sudo the line goes into root's crontab. One this user made before (as a member of the
  # group docker) goes away, else there would be two, or one that cannot run any more.
  drop_own_line() {
    if [ "$(id -u)" = 0 ] && [ -n "${SUDO_USER:-}" ] && [ "$SUDO_USER" != root ] \
      && crontab -u "$SUDO_USER" -l 2>/dev/null | grep -qF "$mark"; then
      crontab -u "$SUDO_USER" -l | { grep -vF "$mark" || true; } | crontab -u "$SUDO_USER" -
    fi
  }
  if [ "$at" = off ]; then
    printf '%s\n' "$others" | crontab -
    drop_own_line
    say "No nightly backup any more. The backups made so far stay."
    exit 0
  fi
  offer_key
  h=${at%:*} m=${at#*:}
  mkdir -p backups; chmod 700 backups; own backups
  { [ -z "$others" ] || printf '%s\n' "$others"
    printf '%s\n' "${m#0} ${h#0} * * * cd $PWD && PATH=/usr/local/bin:/usr/bin:/bin ./backup.sh --keep ${keep:-14} >> backups/backup.log 2>&1 $mark"
  } | crontab -
  drop_own_line      # only now that the new line is in place
  say "A backup every night at $at, the ${keep:-14} newest stay. What happened: backups/backup.log"
  [ "$(id -u)" != 0 ] || say "It runs as root (root's crontab): let nobody else change the files of this folder."
  [ -n "$(env_get EDABLO_BACKUP_KEY || true)" ] || say "They are NOT encrypted. To change that: ./backup.sh --new-key edablo-backup-key.txt"
  say "A copy on the same server does not help when the server is lost: send the folder elsewhere too."
  exit 0
fi

one_at_a_time
# The first backup by hand (the folder backups comes with it, or with the nightly one).
if [ ! -d backups ] && { [ -z "$dest" ] || [ ! -e "$dest" ]; }; then
  offer_key
  [ ! -t 0 ] || { mkdir -p -m 700 backups; own backups; }      # asked once
fi
rc=0; key=$(env_get EDABLO_BACKUP_KEY) || rc=$?
[ "$rc" != 2 ] || { say "EDABLO_BACKUP_KEY cannot be read from .env (see above)."; exit 1; }
if [ -n "$key" ]; then      # a wrong key is found now, not after the panel was stopped
  needs_image
  age seal "$key" </dev/null >/dev/null || {
    if age keygen </dev/null >/dev/null 2>&1; then say "EDABLO_BACKUP_KEY in .env is not a public key (age1...). Nothing changed."
    else say "The encryption does not run in the image $image: Docker cannot start it, or this version is too old for it. Nothing changed."; fi
    exit 1
  }
fi
own=$dest
[ -n "$dest" ] || dest="$PWD/backups/$(date +%Y%m%d-%H%M%S)"
dest=${dest%/}
[ -e "$dest" ] && { echo "$dest already exists - nothing changed."; exit 1; }
umask 077
mkdir -p "$(dirname "$dest")"
[ -n "$own" ] || own backups
tmp="$(dirname "$dest")/.$(basename "$dest").partial"
# A .partial folder can only be left by a backup that was killed outright (kill -9, power).
rm -rf "$tmp"
# The default name holds the time, so an old one is never met again: clear those named by this
# script that nobody has written to for 12 hours (a younger one may be a backup still running).
[ -n "$own" ] || find "$PWD/backups" -maxdepth 1 -type d -mmin +720 \
  -name '.[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]-[0-9][0-9][0-9][0-9][0-9][0-9].partial' \
  -exec rm -rf {} + 2>/dev/null || true
# -m, not only umask: a folder with default ACLs overrides the umask.
mkdir -m 700 "$tmp"

stopped=0 complete=0
finish() {
  rc=$?
  trap - EXIT INT TERM
  trap '' HUP          # the clean-up below runs to its end
  set +e
  if [ "$complete" != 1 ]; then
    rm -rf "$tmp"
    echo "THE BACKUP FAILED (code $rc) and was removed; $dest was not created."
    [ "$rc" = 130 ] || echo "A full disk is the usual cause: df -h $(dirname "$dest")"
  fi
  if [ "$stopped" = 1 ]; then
    docker compose start baserow panel jobs \
      || echo "The services did not start again: run  $D compose up -d"
  fi
  [ "$complete" = 1 ] || exit 1
}
trap finish EXIT
# HUP: the SSH connection was lost. Without it the script died here and left the panel
# stopped (T2344, measured on a clean server).
trap 'exit 130' INT TERM HUP

# part <file> <command>: the output of the command into the folder, encrypted on the way
# when there is a key. A pipe reports only its last command, so a first one that fails
# leaves a mark.
part() {
  _f=$1; shift
  if [ -z "$key" ]; then "$@" > "$tmp/$_f"; return; fi
  { "$@" || : > "$tmp/.failed"; } | age seal "$key" > "$tmp/$_f.age"
  [ ! -e "$tmp/.failed" ]
}

docker compose up -d --wait postgres
stopped=1
docker compose stop panel jobs baserow

echo "database ..."
part db.dump docker compose exec -T postgres pg_dump -U baserow -d baserow -Fc
# The copy must be readable to its last byte, else it is not a backup (a full disk cuts it).
# An encrypted one cannot be read here: the exit code of every step has to do.
[ -n "$key" ] || docker compose exec -T postgres pg_restore -f /dev/null < "$tmp/db.dump"
# What restore.sh keeps aside (.restore-old, .restore-new) is not part of the installation.
echo "uploaded files (baserow_data) ..."
part baserow_data.tar.gz docker compose run --rm --no-deps -T --user 0 --cap-add DAC_READ_SEARCH --entrypoint tar baserow -C /baserow/data \
  --exclude=./.restore-old --exclude=./.restore-new -czf - .
# ./copies holds the files of Workspace > My copy: made from this same data, up to 7 days old.
echo "pages and settings (panel_data) ..."
part panel_data.tar.gz docker compose run --rm --no-deps -T --user 0 --cap-add DAC_READ_SEARCH --entrypoint tar panel -C /data \
  --exclude=./copies --exclude=./.restore-old --exclude=./.restore-new -czf - .
if [ -z "$key" ] && command -v gzip >/dev/null; then
  gzip -t "$tmp/baserow_data.tar.gz" && gzip -t "$tmp/panel_data.tar.gz"
fi
# Without the owner's first password: it only creates the account, and that is in the database.
part env sed -e 's/^\([[:space:]]*\(export[[:space:]]\{1,\}\)\{0,1\}EDABLO_ADMIN_PASSWORD[[:space:]]*=\).*/\1/' \
  -e 's/^\([[:space:]]*\(export[[:space:]]\{1,\}\)\{0,1\}EDABLO_ADMIN_PASSWORD_HASH[[:space:]]*=\).*/\1/' .env
printf '%s\n' "$image" > "$tmp/image"      # restore.sh opens the parts with it on a new server
( cd "$tmp" && sha256sum db.dump* baserow_data.tar.gz* panel_data.tar.gz* env* image > SHA256SUMS )
sync "$tmp"/* 2>/dev/null || sync
chmod -R go-rwx "$tmp"
own "$tmp"
mv "$tmp" "$dest"
complete=1
echo "Backup written to $dest$([ -z "$key" ] || echo ' (encrypted)')"

# Only whole backups this script named itself, never a folder somebody else put there.
if [ -n "$keep" ] && [ -z "$own" ]; then
  ls -1 backups | grep -E '^[0-9]{8}-[0-9]{6}$' | sort -r | tail -n +"$((keep + 1))" | while read -r old; do
    [ -f "backups/$old/SHA256SUMS" ] || continue
    rm -rf "backups/$old"
    echo "Deleted the older backup backups/$old"
  done
fi
