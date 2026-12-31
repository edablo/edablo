#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# Updates a one-file installation (easy/docker-compose.yml, also the one behind Traefik), with
# a backup first. It works from any folder and finds the installation by its containers. Paste
# this one line in a terminal of the server:
#
#   $(command -v sudo) sh -c 's=$(docker run --rm --pull always --entrypoint cat ghcr.io/edablo/edablo:stable /app/selfhosted/env-read.sh /app/selfhosted/easy/update.sh) && sh -c "$s" update.sh "$@"' update.sh
#
# Options, at the end of the line: --yes (no question), --check (only says whether there is a
# newer version), a version such as 1.4.0, beta or stable (the newest beta and from then on beta
# after beta; back to the finished versions),
# --project NAME (when there are two), --restore FOLDER (puts one of its backups back).
#
# What it does: finds the installation; downloads the new version and checks its signature;
# shows the CHANGELOG and asks; backup (database, uploaded files, pages, secrets); the newer
# compose file; starts it and waits until the panel answers. It never restores by itself.
#
# It runs with env-read.sh in front of it (see the line above), and everything is inside
# functions: the last line calls main.
set -eu

PUBLISHED=ghcr.io/edablo/edablo
# In this order; the names are those of the files in a backup.
VOLUMES='baserow_data:baserow:/baserow/data panel_data:panel:/data secret_db:postgres:/run/secret-db secret_panel:panel:/run/secret-panel'

say() { printf '%s\n' "$*"; }
stop() { say "ERROR: $*" >&2; exit 1; }
usage() { say "Options: [--yes] [--check] [--project NAME] [version, beta or stable] | --restore FOLDER"; exit 1; }
how() { [ -z "${SUDO_USER:-}" ] && printf 'sh' || printf 'sudo sh'; }

label() { docker inspect --format "{{index .Config.Labels \"$2\"}}" "$1" 2>/dev/null; }
env_of() { docker inspect --format '{{range .Config.Env}}{{println .}}{{end}}' "$1" 2>/dev/null; }
# container SERVICE: the container of that service of the project.
container() {
  docker ps -a -q --filter "label=com.docker.compose.project=$project" \
    --filter "label=com.docker.compose.service=$1" --filter label=com.docker.compose.oneoff=False | head -n 1
}
project_containers() {
  docker ps -a -q --filter "label=com.docker.compose.project=$project" --filter label=com.docker.compose.oneoff=False
}
volume_at() {   # volume_at CONTAINER PATH: the name of the volume mounted there
  docker inspect --format "{{range .Mounts}}{{if eq .Destination \"$2\"}}{{.Name}}{{end}}{{end}}" "$1"
}

# ── which installation ──
find_installation() {
  one='' folder=''
  for c in $(docker ps -a -q --filter label=com.docker.compose.service=panel --filter label=com.docker.compose.oneoff=False); do
    e=$(env_of "$c")
    p=$(label "$c" com.docker.compose.project)
    case $e in
      *EDABLO_SECRETS_DIR=/run/secret-panel*) one="$one $p" ;;
      *EDABLO_SELF_HOSTED=1*) folder="$folder $p" ;;
    esac
  done
  if [ -n "$wanted_project" ]; then
    case " $one " in *" $wanted_project "*) project=$wanted_project; return 0 ;; esac
    stop "there is no one-file installation with the name $wanted_project. Nothing changed."
  fi
  # shellcheck disable=SC2086
  set -- $one $folder
  [ $# -gt 0 ] || stop "no edablo installation was found on this server (no container of its panel). Nothing changed."
  if [ $# -gt 1 ]; then
    say "There is more than one installation here:"
    for p in $one; do say "    $p   (one file): add  --project $p  to the end of the line"; done
    for p in $folder; do project=$p; say "    $p   (folder):   cd $(label "$(container panel)" com.docker.compose.project.working_dir) && ./update.sh"; done
    stop "nothing changed."
  fi
  if [ -n "$folder" ]; then
    project=$1
    dir=$(label "$(container panel)" com.docker.compose.project.working_dir)
    say "This is the installation folder kind, not the one-file kind. Update it with:"
    say "    cd $dir && ./update.sh"
    [ -f "$dir/update.sh" ] || say "There is no update.sh in it yet: the line for that is in section 6 of the self-hosted guide."
    stop "nothing changed."
  fi
  project=$1
}

# The compose file of the project: reachable=1 when this script can read it and run it.
find_files() {
  p=$(container panel)
  workdir=$(label "$p" com.docker.compose.project.working_dir)
  files='' main_file='' reachable=1
  old_ifs=$IFS; IFS=,
  for f in $(label "$p" com.docker.compose.project.config_files); do
    case $f in */edablo-update-keep.json) continue ;; esac
    if [ ! -f "$f" ]; then reachable=0; continue; fi
    files="$files$f
"
    [ -n "$main_file" ] || ! grep -q EDABLO_SECRETS_DIR "$f" || main_file=$f
  done
  IFS=$old_ifs
  [ -n "$main_file" ] && [ -d "$workdir" ] || reachable=0
  docker compose version >/dev/null 2>&1 || reachable=0
  envfile=$(label "$p" com.docker.compose.project.environment_file) || envfile=
  case $envfile in *,*) reachable=0 ;; /*) [ -f "$envfile" ] || envfile= ;; *) envfile= ;; esac
  [ -n "$envfile" ] || envfile=$workdir/.env
}

# compose ENVFILE ARGS...: docker compose for this project, with its own files.
compose() {
  _e=$1; shift
  _n=$#
  set -- "$@" -p "$project" --project-directory "$workdir" --env-file "$_e"
  old_ifs=$IFS; IFS='
'
  for f in $files; do set -- "$@" -f "$f"; done
  IFS=$old_ifs
  [ ! -s "$tmp/edablo-update-keep.json" ] || set -- "$@" -f "$tmp/edablo-update-keep.json"
  # What was appended goes in front of the command.
  while [ "$_n" -gt 0 ]; do set -- "$@" "$1"; shift; _n=$((_n - 1)); done
  # A variable of this shell must not stand in for one of the installation's.
  ( for v in $(grep -oE '\$\{[A-Za-z_][A-Za-z0-9_]*' "$main_file" | tr -d '${' | sort -u) COMPOSE_PROFILES COMPOSE_FILE; do unset "$v"; done
    exec docker compose "$@" )
}

checker() {   # checker IMAGE: the signature check of that image, into $tmp/sig
  from_image "$1" cat /app/selfhosted/verify.sh > "$tmp/sig/verify.sh" \
    && from_image "$1" cat /app/selfhosted/env-read.sh > "$tmp/sig/env-read.sh"
}

carry() {   # carry IMAGE MODE: carry.py of that image on the folder $tmp/carry
  docker run --rm --no-healthcheck --network none --user 0 -v "$tmp/carry:/w:ro" \
    --entrypoint python3 "$1" /app/selfhosted/easy/carry.py "$2" /w
}

# ── backup ──
backups_root() {
  if [ -n "${EDABLO_BACKUPS:-}" ]; then say "$EDABLO_BACKUPS"
  elif [ "$(id -u)" = 0 ]; then say /root/edablo-backups
  else say "$HOME/edablo-backups"; fi
}

check_disk() {   # check_disk <KB for the download>
  _root=$(docker info --format '{{.DockerRootDir}}' 2>/dev/null) || _root=
  _mounts=
  for v in $VOLUMES; do
    _name=$(volume_at "$(container "$(say "$v" | cut -d: -f2)")" "${v##*:}")
    [ -z "$_name" ] || _mounts="$_mounts -v $_name:/v/${v%%:*}:ro"
  done
  _name=$(volume_at "$(container postgres)" /var/lib/postgresql/data)
  [ -z "$_name" ] || _mounts="$_mounts -v $_name:/v/postgres:ro"
  # shellcheck disable=SC2086
  _backup=$(docker run --rm --no-healthcheck --network none --user 0 $_mounts --entrypoint du "$old_id" -sk /v 2>/dev/null | awk '{print $1}') || _backup=
  _backup=${_backup:-0}
  [ "$_backup" -ge 1048576 ] || _backup=1048576
  _dest=$(backups_root)
  while [ ! -d "$_dest" ]; do _dest=$(dirname "$_dest"); done
  if [ -n "$_root" ] && [ -d "$_root" ] && [ "$(disk_of "$_root")" != "$(disk_of "$_dest")" ]; then
    _free=$(free_kb "$_root")
    [ -z "$_free" ] || [ "$_free" -ge "$1" ] \
      || stop "not enough free disk for the new version: $((_free / 1024)) MB in $_root, about $(($1 / 1024)) MB needed. Nothing changed."
  else
    _backup=$((_backup + $1))
  fi
  _free=$(free_kb "$_dest")
  [ -z "$_free" ] || [ "$_free" -ge "$_backup" ] \
    || stop "not enough free disk: $((_free / 1024)) MB free, about $((_backup / 1024)) MB needed for the download and the backup. Nothing changed."
}

stop_writers() {
  stopped=
  for s in panel jobs mcp baserow; do
    c=$(container "$s")
    [ -n "$c" ] || continue
    [ "$(docker inspect --format '{{.State.Running}}' "$c")" = true ] || continue
    stopped="$stopped $c"
  done
  [ -z "$stopped" ] || docker stop $stopped >/dev/null
}
start_again() {
  [ -z "${stopped:-}" ] || docker start $stopped >/dev/null \
    || say "The services did not start again: docker start$stopped"
  stopped=
}
postgres_up() {
  pg=$(container postgres)
  [ -n "$pg" ] || stop "the container of the database is not there."
  docker start "$pg" >/dev/null
  _i=0
  until docker exec "$pg" pg_isready -U baserow -d baserow >/dev/null 2>&1; do
    [ "$_i" -lt 60 ] || stop "the database does not answer."
    sleep 2; _i=$((_i + 1))
  done
}

make_backup() {
  root=$(backups_root)
  mkdir -p "$root"; chmod 700 "$root"
  backup=$root/$(date +%Y%m%d-%H%M%S)
  [ ! -e "$backup" ] || stop "$backup already exists."
  partial=$root/.partial
  rm -rf "$partial"; mkdir -m 700 "$partial"
  say ""
  say "Backup ..."
  postgres_up
  stop_writers || return 1
  say "database ..."
  docker exec "$pg" pg_dump -U baserow -d baserow -Fc > "$partial/db.dump" || return 1
  docker exec -i "$pg" pg_restore -f /dev/null < "$partial/db.dump" || return 1
  : > "$partial/volumes"
  for v in $VOLUMES; do
    what=${v%%:*}
    name=$(volume_at "$(container "$(say "$v" | cut -d: -f2)")" "${v##*:}")
    [ -n "$name" ] || { say "The volume $what was not found."; return 1; }
    say "$what ..."
    docker run --rm --no-healthcheck --network none --user 0 -v "$name:/v:ro" --entrypoint tar "$old_id" -C /v \
      --exclude=./copies --exclude=./.restore-old --exclude=./.restore-new -czf - . > "$partial/$what.tar.gz" || return 1
    gzip -t "$partial/$what.tar.gz" || return 1
    say "$what $name" >> "$partial/volumes"
  done
  say "$project" > "$partial/project"
  say "$workdir" > "$partial/workdir"
  say "$image:$version" > "$partial/image"
  say "$old_id" > "$partial/image-id"
  say "$old_version" > "$partial/version"
  [ -z "$old_cad" ] || say "$old_cad" > "$partial/cad-id"
  say "$envfile" > "$partial/envfile"
  [ ! -f "$envfile" ] || cp "$envfile" "$partial/env" || return 1
  cp "$tmp/env.all" "$partial/env.all" || return 1
  # The compose files, when this script can reach them.
  : > "$partial/files"
  if [ "$reachable" = 1 ]; then
    n=0
    old_ifs=$IFS; IFS='
'
    for f in $files; do
      n=$((n + 1)); cp "$f" "$partial/compose.$n" || return 1
      say "$f" >> "$partial/files"
    done
    IFS=$old_ifs
  fi
  # This script travels with its backup: it is the way back.
  from_image "$new_id" cat /app/selfhosted/env-read.sh /app/selfhosted/easy/update.sh > "$partial/update.sh" || return 1
  ( cd "$partial" && find . -type f ! -name SHA256SUMS -exec sha256sum {} + > SHA256SUMS ) || return 1
  sync "$partial"/* 2>/dev/null || sync
  chmod -R go-rwx "$partial" || return 1
  mv "$partial" "$backup" || return 1
  say "Backup written to $backup"
  # The three newest of this script's own backups stay.
  ls -1 "$root" | grep -E '^[0-9]{8}-[0-9]{6}$' | sort -r | tail -n +4 | while read -r old; do
    [ -f "$root/$old/SHA256SUMS" ] && [ -f "$root/$old/update.sh" ] || continue
    rm -rf "${root:?}/$old"
    say "Deleted the older backup $root/$old"
  done
}

# ── the way back: --restore FOLDER ──
restore() {
  b=$1
  [ -f "$b/SHA256SUMS" ] && [ -f "$b/db.dump" ] || stop "$b is not a backup made by this script. Nothing changed."
  ( cd "$b" && sha256sum -c SHA256SUMS >/dev/null ) || stop "the backup is damaged (checksums). Nothing changed."
  project=$(cat "$b/project") workdir=$(cat "$b/workdir") ref=$(cat "$b/image") id=$(cat "$b/image-id")
  old_version=$(cat "$b/version") envfile=$(cat "$b/envfile")
  [ -n "$(container postgres)" ] || stop "the installation $project has no database container here. Nothing changed."
  if [ "$yes" = 0 ]; then
    [ -t 0 ] || stop "there is no terminal to ask on: add --yes. Nothing changed."
    printf 'This REPLACES all data of %s with the backup %s. Type "restore": ' "$project" "$b"
    read -r answer || answer=
    [ "$answer" = restore ] || exit 1
  fi
  if ! docker image inspect "$id" >/dev/null 2>&1; then
    back=${ref%:*}:$old_version
    docker pull "$back" || stop "the earlier version $back cannot be downloaded. Nothing changed."
    id=$(image_id "$back")
  fi
  tmp=$(mktemp -d)
  trap 'rm -rf "$tmp"; [ "$done_" = 1 ] || say "THE RESTORE DID NOT FINISH. The backup is unchanged: run the same command again."' EXIT
  done_=0
  all=$(project_containers)
  postgres_up
  for c in $all; do [ "$c" = "$pg" ] || docker stop "$c" >/dev/null; done
  sql() { docker exec "$pg" psql -v ON_ERROR_STOP=1 -q -U baserow -d postgres -c "$1" >/dev/null; }
  say "database ..."
  sql 'DROP DATABASE IF EXISTS edablo_restore'
  docker exec "$pg" createdb -U baserow -O baserow edablo_restore
  docker exec -i "$pg" pg_restore -U baserow -d edablo_restore --exit-on-error < "$b/db.dump"
  sql 'DROP DATABASE IF EXISTS baserow WITH (FORCE)'
  sql 'ALTER DATABASE edablo_restore RENAME TO baserow'
  while read -r what name; do
    say "$what ..."
    docker run --rm -i --no-healthcheck --network none --user 0 -v "$name:/v" --entrypoint sh "$id" \
      -c 'find /v -mindepth 1 -delete && tar -xzpf - -C /v' < "$b/$what.tar.gz"
  done < "$b/volumes"
  docker tag "$id" "$ref" 2>/dev/null || true
  [ ! -f "$b/cad-id" ] || docker tag "$(cat "$b/cad-id")" "$ref-cad" 2>/dev/null || true
  if [ ! -s "$b/files" ]; then
    done_=1
    say ""
    [ "$(image_id "${ref%:*}:$old_version-before-update")" != "$id" ] || old_version=$old_version-before-update
    say "The data is back. The services stay stopped: the new version would change the data again."
    say "In the page where you manage the project, set EDABLO_VERSION=$old_version and redeploy."
    return 0
  fi
  files='' n=0
  while IFS= read -r f; do
    n=$((n + 1)); cat "$b/compose.$n" > "$f"
    files="$files$f
"
    [ -n "${main_file:-}" ] || ! grep -q EDABLO_SECRETS_DIR "$f" || main_file=$f
  done < "$b/files"
  if [ -f "$b/env" ]; then cat "$b/env" > "$envfile"; else rm -f "$envfile"; fi
  cp "$b/env.all" "$tmp/env.all"
  compose "$tmp/env.all" up -d
  done_=1
  say ""
  say "Back to edablo $old_version. The panel is starting."
}

# ── after a failure ──
go_back() {
  say ""
  say "To go back to $old_version, paste:"
  say ""
  say "    $(how) $backup/update.sh --restore $backup"
  say ""
  say "What the panel says: docker logs --tail 100 $(container panel)"
}

# The panel of a finished installation is healthy. Before its first account is made (the setup
# page) it answers but says 503: then an answer is all that can be waited for.
new_version_answers() {
  [ "$(compose "$tmp/env.all" exec -T panel cat /app/VERSION 2>/dev/null)" = "${new_version%%-*}" ] || return 1
  if [ "$was_healthy" = 1 ]; then compose "$tmp/env.all" exec -T panel edablo healthcheck >/dev/null 2>&1
  else compose "$tmp/env.all" exec -T panel python3 -c 'import urllib.error as e, urllib.request as r
try: r.urlopen("http://127.0.0.1:8080/api/health", timeout=5)
except e.HTTPError: pass' >/dev/null 2>&1; fi
}

# The old image gets its name back: until the start, a redeploy means the old version.
old_names() {
  docker tag "$old_id" "$image:$version" >/dev/null 2>&1 || true
  [ -z "$old_cad" ] || docker tag "$old_cad" "$image:$version-cad" >/dev/null 2>&1 || true
}

on_exit() {
  rc=$?
  trap - EXIT INT TERM
  trap '' HUP
  set +e
  if [ "$rc" != 0 ]; then
    case $phase in
      check) old_names; say "Nothing changed." ;;
      backup)
        start_again; rm -rf "$partial"; old_names
        say "THE BACKUP FAILED, so nothing is updated. The services run again as before." ;;
      files)
        start_again; old_names
        [ -z "$kept" ] || cat "$kept" > "$main_file"
        if [ -f "$backup/env" ]; then cat "$backup/env" > "$envfile"; elif [ "$wrote_env" = 1 ]; then rm -f "$envfile"; fi
        say "Nothing changed: the old version runs on. The backup stays: $backup" ;;
      started)
        say ""
        say "THE UPDATE DID NOT FINISH. The new version was started, so your data may already be"
        say "changed for it. Nothing is restored by itself. The backup made just before: $backup"
        go_back ;;
    esac
  fi
  [ -z "$tmp" ] || rm -rf "$tmp"
  exit "$rc"
}

main() {
  yes=0 check=0 wanted='' wanted_project='' restore_from=''
  while [ $# -gt 0 ]; do
    case $1 in
      --yes|-y) yes=1 ;;
      --check) check=1 ;;
      --project) [ $# -ge 2 ] || usage; wanted_project=$2; shift ;;
      --restore) [ $# -ge 2 ] || usage; restore_from=$2; shift ;;
      -*) usage ;;
      [0-9]*.[0-9]*.[0-9]*|stable|beta) [ -z "$wanted" ] || usage; wanted=$1 ;;
      *) usage ;;
    esac
    shift
  done
  command -v docker >/dev/null || stop "docker is not installed or not in the PATH. Nothing changed."
  docker info >/dev/null 2>&1 || stop "Docker does not answer: is it running, and may this user use it? Nothing changed."
  tmp='' stopped='' main_file=''
  if [ -n "$restore_from" ]; then
    case $restore_from in /*) ;; *) restore_from=$PWD/$restore_from ;; esac
    restore "$restore_from"; return 0
  fi
  find_installation
  find_files
  panel=$(container panel)
  old_id=$(docker inspect --format '{{.Image}}' "$panel")
  ref=$(docker inspect --format '{{.Config.Image}}' "$panel")
  image=${ref%/*}; last=${ref##*/}; version=${last#*:}; [ "$version" != "$last" ] || version=latest
  [ "$image" = "$ref" ] && image=${last%%:*} || image=$image/${last%%:*}
  old_version=$(version_of "$old_id") || stop "the installed version cannot be read. Nothing changed."
  installed=$old_version
  case $image in
    *.*/*|*:*/*|localhost/*) ;;
    *) stop "$image is an image built on this server, so there is nothing to download. Nothing changed." ;;
  esac
  # shellcheck disable=SC2034  # keep_old in env-read.sh reads it
  old_tag=$version
  case $version in [0-9]*) moving=0; old_version=$version; installed=${version%%@*} ;; *) moving=1 ;; esac
  c=$(container cad); old_cad=''
  [ -z "$c" ] || old_cad=$(docker inspect --format '{{.Image}}' "$c")

  phase=check partial='' backup='' kept='' wrote_env=0
  trap on_exit EXIT
  trap 'exit 130' INT TERM HUP
  umask 077
  tmp=$(mktemp -d)
  mkdir "$tmp/carry"
  # The line that started this script downloaded the newest image already: its name goes back
  # to the version that runs, so that stopping here really changes nothing.
  target=$version
  if [ "$wanted" = stable ] || [ "$wanted" = beta ]; then
    target=$wanted
  elif [ -n "$wanted" ]; then
    newer "$installed" "$wanted" && stop "$wanted is older than the installed $installed. Going back needs a backup made with it."
    [ "$wanted" != "$version" ] || { say "edablo $installed is running already."; old_names; say "Nothing changed."; exit 0; }
    target=$wanted
  elif [ "$moving" = 0 ]; then
    target=stable
  fi
  have=$(image_id "$image:$target") || have=
  # Downloaded already (by the one line): it takes no more room.
  if [ -n "$have" ] && [ "$have" != "$old_id" ]; then check_disk 0; else check_disk 3145728; fi
  say "Downloading $image:$target ..."
  docker pull -q "$image:$target" >/dev/null || stop "the download failed. Check the network, or the version number."
  new_id=$(image_id "$image:$target") || stop "$image:$target is not here after the download."
  if [ "$new_id" = "$old_id" ]; then
    old_names; say "edablo $installed is the newest version. Nothing changed."; exit 0
  fi
  if [ -n "$old_cad" ]; then
    docker pull -q "$image:${target%%@*}-cad" >/dev/null 2>&1 || say "The converter of large models was not downloaded yet."
  fi
  new_cad=$(image_id "$image:${target%%@*}-cad") || new_cad=

  # ── signature, before anything else out of the new image runs ──
  if [ "$image" = "$PUBLISHED" ]; then
    mkdir "$tmp/sig"
    # The checker of the installed version, which is on this server already: an image does not
    # vouch for itself. The new one's only when the installed version has none. T2713
    checker "$old_id" 2>/dev/null || checker "$new_id" || stop "the signature check could not be taken out of the new image."
    printf 'EDABLO_IMAGE=%s\nEDABLO_VERSION=%s\n' "$image" "$target" > "$tmp/sig/.env"
    sh "$tmp/sig/verify.sh" || stop "the new version is not started: its signature was not confirmed (above)."
  else
    say "Signature not checked: $image is not the image that edablo publishes."
  fi
  new_version=$(version_of "$new_id") || stop "the version of the download cannot be read."
  # The same number is no reason to stop: what was downloaded is another image than the one that runs.
  if newer "$installed" "$new_version"; then
    old_names
    [ -z "$wanted" ] || stop "$image:$target is $new_version, older than the installed $installed: it is not started. Nothing changed."
    say "edablo $installed is the newest version. Nothing changed."; exit 0
  fi
  old_names

  if [ "$check" = 1 ]; then
    if [ "$new_version" = "$installed" ]; then
      say "A newer build of edablo $installed is available. To update: the same line without --check."
    else
      say "edablo $new_version is available; this installation runs $installed. To update: the same line without --check."
    fi
    exit 0
  fi
  if [ "$moving" = 0 ] && [ -z "$wanted" ]; then
    say "The installation names the fixed version $installed; the newest is $new_version."
    [ "$yes" = 0 ] || stop "with --yes, name the version you want at the end of the line: --yes $new_version"
    target=$new_version
    docker pull -q "$image:$target" >/dev/null || stop "the download failed."
    [ "$(image_id "$image:$target")" = "$new_id" ] || stop "$image:$target is not the image that was checked. Nothing changed."
    [ -z "$old_cad" ] || docker pull -q "$image:$target-cad" >/dev/null 2>&1 || true
    new_cad=$(image_id "$image:$target-cad") || new_cad=
  fi
  [ "$yes" = 1 ] || [ -t 0 ] || stop "there is no terminal to ask on: add --yes at the end of the line."

  say ""
  say "Installation: $project    Installed: $installed    New: $new_version"
  say ""
  from_image "$new_id" cat /app/CHANGELOG.md | awk -v old="${installed%%-*}" '
    /^## \[/ { show = ($0 !~ /^## \[Unreleased\]/); if (index($0, "## [" old "]") == 1) exit }
    show' || true

  # ── what the installation is set to ──
  project_containers | xargs docker inspect > "$tmp/carry/inspect.json"
  : > "$tmp/carry/env"
  [ ! -f "$envfile" ] || cp "$envfile" "$tmp/carry/env"
  cp "$tmp/carry/env" "$tmp/env.all"
  : > "$tmp/found"
  safe=1 changed=0 newfile=
  if [ "$reachable" = 1 ]; then
    cp "$main_file" "$tmp/carry/compose.yml"
    carry "$new_id" recover > "$tmp/found" || stop "the settings of the installation cannot be read."
    { echo; cat "$tmp/found"; } >> "$tmp/env.all"
    newfile=/app/selfhosted/easy/docker-compose.yml oldfile=$newfile
    ! grep -q 'traefik\.tcp\.routers\.edablo' "$main_file" \
      || { newfile=/app/selfhosted/easy/traefik/docker-compose.yml; oldfile=$newfile; }
    from_image "$new_id" cat "$newfile" > "$tmp/new.yml" || stop "the compose file of the new version cannot be taken out of its image."
    from_image "$old_id" cat "$oldfile" > "$tmp/old.yml" 2>/dev/null || : > "$tmp/old.yml"
    cmp -s "$main_file" "$tmp/old.yml" || cmp -s "$main_file" "$tmp/new.yml" || changed=1
    compose "$tmp/env.all" config --format json > "$tmp/carry/rendered.json" || stop "compose does not accept the file as it is (see above)."
    if ! carry "$new_id" check > "$tmp/differ"; then
      safe=0
      say ""
      say "These settings of the running installation could not be read back safely:"
      sed 's/^/    /' "$tmp/differ"
      say "So the compose file stays as it is: only the version of edablo moves."
      carry "$new_id" override > "$tmp/edablo-update-keep.json" || reachable=0
    fi
  fi
  stamp=$(date +%Y%m%d-%H%M%S)
  if [ "$reachable" = 1 ] && [ "$safe" = 1 ] && [ "$changed" = 1 ]; then
    say ""
    say "You changed $main_file. The new one takes its place, and yours is kept as"
    say "$main_file.before-update-$stamp; put your changes into the new file afterwards."
  fi
  say ""
  if [ "$yes" = 0 ]; then
    printf 'Back up and update to %s now? [Y/n]: ' "$new_version"
    read -r answer || answer=n
    case $answer in ''|y|Y|yes|Yes|YES) ;; *) say ""; exit 1 ;; esac
  fi

  exec </dev/null
  phase=backup
  was_healthy=0
  ! docker exec "$panel" edablo healthcheck >/dev/null 2>&1 || was_healthy=1
  root=$(backups_root)
  # One at a time.
  mkdir -p "$root"; cd "$root"; one_at_a_time
  make_backup || exit 1
  keep_old

  if [ "$reachable" = 0 ]; then
    phase=check
    start_again
    old_names
    say ""
    say "The compose file of this installation cannot be changed from here. Now open the page where you manage"
    say "the project (Portainer or your provider's Docker page) and press Redeploy or Update with \"pull the newest image\" on."
    [ "$target" = "$version" ] || say "Set EDABLO_VERSION=$target there first."
    rm -rf "$tmp"; tmp=; trap - EXIT
    exit 2
  fi

  # ── the compose file, and the settings that were in no file ──
  phase=files
  if [ "$safe" = 1 ]; then
    if ! cmp -s "$main_file" "$tmp/new.yml"; then
      [ "$changed" = 0 ] || cp -p "$main_file" "$main_file.before-update-$stamp"
      cp "$main_file" "$tmp/main.kept"; kept=$tmp/main.kept
      cat "$tmp/new.yml" > "$main_file"
    fi
  fi
  if [ "$target" != "$version" ]; then printf "EDABLO_VERSION='%s'\n" "$target" >> "$tmp/found"; fi
  { echo; cat "$tmp/found"; } > "$tmp/add"
  cat "$tmp/carry/env" "$tmp/add" > "$tmp/env.all"
  if [ -s "$tmp/found" ] && { [ "$safe" = 1 ] || [ "$target" != "$version" ]; }; then
    [ -f "$envfile" ] || wrote_env=1
    cat "$tmp/env.all" > "$envfile"
    # Whoever owns the compose file reads it too: docker compose without sudo needs that.
    [ "$(id -u)" != 0 ] || chown "$(stat -c %u:%g "$main_file")" "$envfile" 2>/dev/null || true
    say "Written into $envfile, so that it stays in force: $(sed 's/=.*//' "$tmp/found" | tr '\n' ' ')"
  fi
  compose "$tmp/env.all" config -q || stop "the new compose file does not accept the settings (see above)."
  compose "$tmp/env.all" config --images > "$tmp/images" || stop "the images of the new compose file cannot be listed."
  pull_missing < "$tmp/images" || stop "the download of the other services failed."

  # ── start ──
  if [ "$moving" = 1 ]; then
    docker tag "$new_id" "$image:$target"
    [ -z "$new_cad" ] || docker tag "$new_cad" "$image:${target%%@*}-cad"
  fi
  say ""
  say "Starting edablo $new_version ..."
  phase=started
  stopped=
  compose "$tmp/env.all" up -d
  say "Waiting until the panel answers (the database is brought up to date first) ..."
  waited=0
  while :; do
    ! new_version_answers || break
    [ "$waited" -lt "${EDABLO_UPDATE_WAIT:-900}" ] || stop "the panel does not answer after $((waited / 60)) minutes."
    sleep 5; waited=$((waited + 5))
  done
  phase=done

  say ""
  say "edablo $new_version is running."
  say "The backup made before the update: $backup"
  say "It holds all your data and the secrets of this installation: copy it off this server and keep it private."
}

main "$@"; exit
