#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# Updates one edablo installation, with a backup first.
#
#   ./update.sh           to the newest version: shows what changes and asks once
#   ./update.sh --yes     without the question (for scripts)
#   ./update.sh --check   only says whether there is a newer version
#   ./update.sh 1.4.0     to that version (it writes the number into .env)
#   ./update.sh beta      to the newest beta, and from then on beta after beta (it writes that
#                         into .env); ./update.sh stable  back to the finished versions
#
# What it does, in this order: checks; downloads the new version and checks its signature;
# shows the CHANGELOG and asks; backup (./backup.sh); takes the files of this folder out of
# the new image; starts it and waits until the panel answers. Up to that start nothing has
# changed when something fails. After it, the script says how to go back; it never restores
# by itself.
#
# .env is not touched, apart from EDABLO_VERSION as above. A Caddyfile, compose file or script
# that you changed is kept beside the new one, as <name>.before-update-<date>.
#
# Everything is inside functions and the last line calls main: the shell has read the whole
# script before it replaces its own file.
set -eu

say() { printf '%s\n' "$*"; }
stop() { say "ERROR: $*" >&2; exit 1; }
usage() { say "Usage: ./update.sh [--yes] [--check] [version]"; exit 1; }

container_image() {   # container_image SERVICE: the image its container was made from
  _c=$(docker compose ps -a -q "$1" 2>/dev/null | head -n 1) || _c=
  [ -z "$_c" ] || docker inspect --format '{{.Image}}' "$_c" 2>/dev/null || true
}
# The newest release number in the registry, asked the way the panel's own notice asks.
newest() {
  EDABLO_UPDATE_TOKEN=$(env_get EDABLO_UPDATE_TOKEN) || EDABLO_UPDATE_TOKEN=
  export EDABLO_UPDATE_TOKEN
  docker run --rm --no-healthcheck -e "EDABLO_IMAGE=$image" -e EDABLO_UPDATE_TOKEN --entrypoint python3 "$old_id" -c \
    'import os; from backend import update_check as u; print(u.newest_release(u.fetch_tags(u.repository(), os.environ.get("EDABLO_UPDATE_TOKEN", ""))) or "")' \
    2>/dev/null || true
}

# Room for the download (when it is not here yet) and for one backup.
check_disk() {   # check_disk <KB for the image>
  _last=$(ls -1d backups/[0-9]*-[0-9]* 2>/dev/null | sort | tail -n 1)
  _backup=0
  [ -z "$_last" ] || _backup=$(du -sk "$_last" 2>/dev/null | awk '{print $1}')
  _backup=$((${_backup:-0} * 3 / 2))
  [ "$_backup" -ge 1048576 ] || _backup=1048576
  _root=$(docker info --format '{{.DockerRootDir}}' 2>/dev/null) || _root=
  _here=$(free_kb .)
  if [ -n "$_root" ] && [ -d "$_root" ] && [ "$(disk_of "$_root")" != "$(disk_of .)" ]; then
    _free=$(free_kb "$_root")
    [ -z "$_free" ] || [ "$_free" -ge "$1" ] \
      || stop "not enough free disk for the new version: $((_free / 1024)) MB in $_root, about $(($1 / 1024)) MB needed. Nothing changed."
  else
    _backup=$((_backup + $1))
  fi
  [ -z "$_here" ] || [ "$_here" -ge "$_backup" ] \
    || stop "not enough free disk: $((_here / 1024)) MB free here, about $((_backup / 1024)) MB needed for the download and the backup. Nothing changed."
}

# The old image gets its name back: until the start, `docker compose up` means the old version.
old_names() {
  [ "$moving" = 1 ] || return 0
  docker tag "$old_id" "$image:$version" >/dev/null 2>&1 || true
  [ -z "$old_cad" ] || docker tag "$old_cad" "$image:$version-cad" >/dev/null 2>&1 || true
}

put_files_back() {
  _r=0
  while IFS= read -r _f; do rm -f "$_f" || _r=1; done < "$tmp/added"
  while IFS= read -r _f; do cp -p "$kept/$_f" "$_f" || _r=1; own "$_f"; done < "$tmp/replaced"
  [ ! -f "$tmp/env" ] || cat "$tmp/env" > .env || _r=1
  return $_r
}

go_back() {
  say ""
  say "To go back to $old_version, in this folder ($PWD), one line after the other:"
  say ""
  say "    printf '\\nEDABLO_VERSION=%s\\n' '$old_name' >> .env"
  [ ! -s "$tmp/replaced" ] || say "    cp -a $kept/. ."
  # A name that only this server knows is not in the registry.
  case $old_name in *-before-update) ;; *) say "    $D compose pull" ;; esac
  if [ -n "$(env_get EDABLO_BACKUP_KEY || true)" ]; then
    say "    ./restore.sh --key <your key file> $backup"
  else
    say "    ./restore.sh $backup"
  fi
  say ""
  say "What the panel says: $D compose logs --tail 100 panel"
}

on_exit() {
  rc=$?
  trap - EXIT INT TERM
  trap '' HUP
  set +e
  if [ "$rc" != 0 ]; then
    case $phase in
      check) old_names; say "Nothing changed." ;;
      files)
        old_names
        if put_files_back; then say "Nothing changed: the old version runs on, the files of this folder are as before."
        else say "The old version runs on, but not every file could be put back. The earlier ones are in $kept."; fi ;;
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

# unpack IMAGE FOLDER: the installation files that travel inside an image
unpack() {
  mkdir -p "$2"
  from_image "$1" tar -C /app/selfhosted -cf - . > "$2.tar" && tar -xf "$2.tar" -C "$2" \
    && [ -f "$2/docker-compose.yml" ]
}

main() {
  yes=0 check=0 wanted=
  while [ $# -gt 0 ]; do
    case $1 in
      --yes|-y) yes=1 ;;
      --check) check=1 ;;
      -*) usage ;;
      [0-9]*.[0-9]*.[0-9]*|stable|beta) [ -z "$wanted" ] || usage; wanted=$1 ;;
      *) usage ;;
    esac
    shift
  done
  cd "$(dirname "$0")"
  if [ ! -f .env ] || [ ! -f docker-compose.yml ]; then
    if grep -q EDABLO_SECRETS_DIR docker-compose.yml 2>/dev/null; then
      stop "this is the one-file installation: update.sh does not do it. Update it with
    \$(command -v sudo) sh -c 's=\$(docker run --rm --pull always --entrypoint cat ghcr.io/edablo/edablo:stable /app/selfhosted/env-read.sh /app/selfhosted/easy/update.sh) && sh -c \"\$s\" update.sh \"\$@\"' update.sh
Paste that line in a terminal of this server. Nothing changed."
    fi
    stop "no .env and docker-compose.yml here: run this inside the installation folder. Nothing changed."
  fi
  [ -f env-read.sh ] || stop "env-read.sh is missing here (README, section 6). Nothing changed."
  # shellcheck disable=SC1091
  . ./env-read.sh
  command -v docker >/dev/null || stop "docker is not installed or not in the PATH. Nothing changed."
  with_docker sh "$PWD/update.sh" $([ "$yes" = 0 ] || echo --yes) $([ "$check" = 0 ] || echo --check) ${wanted:+"$wanted"}
  docker info >/dev/null 2>&1 || stop "Docker does not answer (is it running?). Nothing changed."

  rc=0; image=$(env_get EDABLO_IMAGE) || rc=$?
  [ "$rc" = 0 ] && [ -n "$image" ] || stop "EDABLO_IMAGE cannot be read from .env. Nothing changed."
  rc=0; version=$(env_get EDABLO_VERSION) || rc=$?
  [ "$rc" != 2 ] || stop "EDABLO_VERSION cannot be read from .env (see above). Nothing changed."
  version=${version:-stable}
  case $image in
    *.*/*|*:*/*|localhost/*) ;;
    *) stop "$image is an image built on this server, so there is nothing to download. Instead:
    ./backup.sh
    in the source folder:  git pull && $D build -t $image:$version .
    here:                  $D compose up -d
Nothing changed." ;;
  esac
  case $version in [0-9]*) moving=0 ;; *) moving=1 ;; esac

  old_id=$(container_image panel)
  [ -n "$old_id" ] || old_id=$(image_id "$image:$version") || old_id=
  [ -n "$old_id" ] || stop "there is no installed panel here yet. Start it with: $D compose up -d"
  # The name the panel was started with: .env may have been given another one since. A beta and
  # the finished version carry the same number, so only this name tells them apart.
  old_tag=$(docker inspect --format '{{.Config.Image}}' "$(docker compose ps -a -q panel 2>/dev/null | head -n 1)" 2>/dev/null) || old_tag=
  case $old_tag in "$image:"*) old_tag=${old_tag#"$image:"} ;; *) old_tag=$version ;; esac
  # What to write into .env to get exactly this one again.
  case $old_tag in
    [0-9]*) old_version=$old_tag ;;
    *) old_version=$(version_of "$old_id") || stop "the installed version cannot be read. Nothing changed." ;;
  esac
  installed=${old_version%%@*}

  latest=
  if [ -z "$wanted" ] || [ "$check" = 1 ]; then latest=$(newest); fi
  if [ "$check" = 1 ]; then
    [ -n "$latest" ] || stop "the registry could not be asked for the newest version."
    if newer "$latest" "$installed"; then
      way=./update.sh; [ "$version" != beta ] || way='./update.sh stable'
      say "edablo $latest is available; this installation runs $installed. To update: $way"
    elif [ "$old_tag" != "$version" ]; then say "The panel runs $image:$old_tag, and .env names $version now. To change to it: ./update.sh"
    elif [ "$version" = beta ]; then say "This installation runs edablo $installed; no finished version is newer. To get the newest beta: ./update.sh"
    else say "edablo $installed is the newest version."; fi
    exit 0
  fi

  tmp='' phase=check old_cad='' new_cad='' kept='' backup='' old_name=$old_version
  old_cad=$(container_image cad)
  cad=$old_cad
  case ",$(env_get COMPOSE_PROFILES || true)," in *,cad,*) cad=1 ;; esac
  # Downloaded already (by hand, or by the one line of the README): it takes no more room. Its
  # name goes back to the version that runs, so that stopping here really changes nothing.
  pulled=$(image_id "$image:$version") || pulled=
  old_names
  one_at_a_time

  if [ "$wanted" = stable ] || [ "$wanted" = beta ]; then
    target=$wanted
  elif [ -n "$wanted" ]; then
    newer "$installed" "$wanted" && stop "$wanted is older than the installed $installed. Going back needs a backup made with it (README, section 7). Nothing changed."
    [ "$wanted" != "$old_tag" ] || { say "edablo $installed is running already. Nothing changed."; exit 0; }
    target=$wanted
  elif [ "$old_tag" != "$version" ]; then
    target=$version
  elif [ "$moving" = 0 ]; then
    [ -n "$latest" ] || stop "EDABLO_VERSION in .env is fixed at $installed, and the registry could not be asked for the newest one.
Name it: ./update.sh 1.2.3"
    newer "$latest" "$installed" || { say "edablo $installed is the newest version. Nothing changed."; exit 0; }
    say "EDABLO_VERSION in .env is fixed at $installed; the newest version is $latest."
    [ "$yes" = 0 ] || stop "with --yes, name the version you want: ./update.sh --yes $latest
Nothing changed."
    target=$latest
  else
    # The release list speaks for edablo's own image only; a copy of it elsewhere is pulled and compared.
    if [ "$version" = stable ] && [ "$image" = ghcr.io/edablo/edablo ] && [ -n "$latest" ] && ! newer "$latest" "$installed"; then
      say "edablo $installed is the newest version. Nothing changed."; exit 0
    fi
    target=$version
  fi
  [ "$yes" = 1 ] || [ -t 0 ] || stop "there is no terminal to ask on: ./update.sh --yes. Nothing changed."

  trap on_exit EXIT
  trap 'exit 130' INT TERM HUP
  umask 077
  tmp=$(mktemp -d)
  : > "$tmp/added"; : > "$tmp/replaced"; : > "$tmp/changed"

  # ── download ──
  wanted_ref=$image:$target
  have=$(image_id "$wanted_ref") || have=
  [ "$wanted_ref" != "$image:$version" ] || have=$pulled
  if [ -n "$have" ] && [ "$have" != "$old_id" ]; then check_disk 0; else check_disk 3145728; fi
  say "Downloading $wanted_ref ..."
  EDABLO_VERSION=$target docker compose pull panel $([ -z "$cad" ] || echo cad) \
    || stop "the download failed. Check the network, or the version number."
  new_id=$(image_id "$wanted_ref") || stop "$wanted_ref is not here after the download."
  [ -z "$cad" ] || new_cad=$(image_id "$image:${target%%@*}-cad") || new_cad=
  if [ "$new_id" = "$old_id" ]; then
    trap - EXIT; rm -rf "$tmp"
    say "edablo $installed is the newest version. Nothing changed."; exit 0
  fi

  # ── signature, before anything out of the new image runs ──
  if [ "${image}" = ghcr.io/edablo/edablo ]; then
    mkdir "$tmp/sig"
    cp env-read.sh "$tmp/sig/"
    # From what is on this server already; out of the new image only when nothing here has it.
    if [ -f verify.sh ]; then cp verify.sh "$tmp/sig/"
    else
      from_image "$old_id" cat /app/selfhosted/verify.sh > "$tmp/sig/verify.sh" 2>/dev/null \
        || from_image "$new_id" cat /app/selfhosted/verify.sh > "$tmp/sig/verify.sh" \
        || stop "the signature check could not be taken out of the new image."
    fi
    { printf 'EDABLO_IMAGE=%s\nEDABLO_VERSION=%s\n' "$image" "$target"
      line=$(env_get EDABLO_CAD_IMAGE) && [ -n "$line" ] && printf "EDABLO_CAD_IMAGE='%s'\n" "$line" || true
    } > "$tmp/sig/.env"
    sh "$tmp/sig/verify.sh" || stop "the new version is not started: its signature was not confirmed (above)."
  else
    say "Signature not checked: $image is not the image that edablo publishes."
  fi

  new_version=$(version_of "$new_id") || stop "the version of the download cannot be read."
  ! newer "$installed" "$new_version" || stop "$wanted_ref is $new_version, older than the installed $installed: it is not started."
  unpack "$new_id" "$tmp/new" || stop "the files of the new version cannot be taken out of its image."
  unpack "$old_id" "$tmp/old" || mkdir -p "$tmp/old"
  old_names

  # ── what changes ──
  say ""
  say "Installed: $installed    New: $new_version"
  say ""
  from_image "$new_id" cat /app/CHANGELOG.md | awk -v old="${installed%%-*}" '
    /^## \[/ { show = ($0 !~ /^## \[Unreleased\]/); if (index($0, "## [" old "]") == 1) exit }
    show' || true
  ( cd "$tmp/new" && find . -type f ) | sed 's|^\./||' | grep -v -E '^(\.env$|backups/)' > "$tmp/files"
  while IFS= read -r f; do
    [ -f "$f" ] && [ -f "$tmp/old/$f" ] || continue
    cmp -s "$f" "$tmp/old/$f" || cmp -s "$f" "$tmp/new/$f" || printf '%s\n' "$f" >> "$tmp/changed"
  done < "$tmp/files"
  stamp=$(date +%Y%m%d-%H%M%S)
  if [ -s "$tmp/changed" ]; then
    say "You changed these files. The new ones take their place, and yours are kept beside them"
    say "as <name>.before-update-$stamp; put your changes into the new files afterwards:"
    sed 's/^/    /' "$tmp/changed"
    say ""
  fi
  if [ "$yes" = 0 ]; then
    if [ "$target" = "$version" ]; then printf 'Back up and update to %s now? [Y/n]: ' "$new_version"
    else printf 'Back up, write EDABLO_VERSION=%s into .env and update now? [Y/n]: ' "$target"; fi
    read -r answer || answer=n
    case $answer in ''|y|Y|yes|Yes|YES) ;; *) say ""; exit 1 ;; esac
  fi

  # ── backup ──
  say ""
  say "Backup ..."
  ls -1 backups 2>/dev/null > "$tmp/before" || true
  exec 8<&-                       # backup.sh takes the folder's lock itself
  sh ./backup.sh </dev/null || stop "the backup failed, so nothing is updated."
  one_at_a_time
  made=$(ls -1 backups 2>/dev/null | grep -E '^[0-9]{8}-[0-9]{6}$' | grep -v -x -F -f "$tmp/before" | tail -n 1) || made=
  [ -n "$made" ] && [ -f "backups/$made/SHA256SUMS" ] || stop "the backup just made was not found, so nothing is updated."
  backup=backups/$made
  keep_old

  # ── the files of this folder ──
  phase=files
  kept=backups/update-$stamp-files
  mkdir -p "$kept"; own "$kept"
  while IFS= read -r f; do
    if [ -f "$f" ]; then
      ! cmp -s "$f" "$tmp/new/$f" || continue
      mkdir -p "$kept/$(dirname "$f")"; cp -p "$f" "$kept/$f"; own "$kept/$f"
      if grep -q -x -F "$f" "$tmp/changed"; then
        cp -p "$f" "$f.before-update-$stamp"; own "$f.before-update-$stamp"
      fi
      printf '%s\n' "$f" >> "$tmp/replaced"
    else
      printf '%s\n' "$f" >> "$tmp/added"
    fi
    d=$(dirname "$f")
    [ -d "$d" ] || { (umask 022; mkdir -p "$d"); own "$d"; }
    # Ordinary modes whatever the umask: containers read some of them. A new file, then a
    # rename: nothing is changed in place while something reads it.
    cp "$tmp/new/$f" "$f.new.$$"
    case $f in *.sh) chmod 755 "$f.new.$$" ;; *) chmod 644 "$f.new.$$" ;; esac
    mv "$f.new.$$" "$f"
    own "$f"
  done < "$tmp/files"
  if [ "$target" != "$version" ]; then
    # First whole, then under its name: a cut copy (a full /tmp) must never be put back. T2713
    cp .env "$tmp/env.part"
    mv "$tmp/env.part" "$tmp/env"
    { grep -v -E '^[[:space:]]*(export[[:space:]]+)?EDABLO_VERSION[[:space:]]*[=:]' "$tmp/env" || [ $? = 1 ]
      printf 'EDABLO_VERSION=%s\n' "$target"; } > "$tmp/env.new"
    cat "$tmp/env.new" > .env
    say "EDABLO_VERSION=$target is now in .env."
    case $version in *@*) say "The digest that stood there is gone; README, \"Check what you install\", says how to pin the new one." ;; esac
  fi
  docker compose config -q || stop "the new compose file does not accept this .env (see above; new settings are in .env.example)."
  docker compose config --images > "$tmp/images" || stop "the images of the new compose file cannot be listed."
  pull_missing < "$tmp/images" || stop "the download of the other services failed."

  # ── start ──
  if [ "$moving" = 1 ]; then
    docker tag "$new_id" "$wanted_ref"
    [ -z "$new_cad" ] || docker tag "$new_cad" "$image:$target-cad"
  fi
  say ""
  say "Starting edablo $new_version ..."
  phase=started
  docker compose up -d
  # A file that is mounted into a running container is read again only after a restart.
  for pair in caddy:Caddyfile recovery:recovery-worker.sh; do
    grep -q -x -F "${pair#*:}" "$tmp/replaced" || continue
    [ -z "$(docker compose ps -q "${pair%%:*}" 2>/dev/null)" ] || docker compose restart "${pair%%:*}"
  done
  say "Waiting until the panel answers (the database is brought up to date first) ..."
  waited=0
  while :; do
    if docker compose exec -T panel edablo healthcheck >/dev/null 2>&1 \
      && [ "$(docker compose exec -T panel cat /app/VERSION 2>/dev/null)" = "${new_version%%-*}" ]; then break; fi
    [ "$waited" -lt "${EDABLO_UPDATE_WAIT:-900}" ] || stop "the panel does not answer after $((waited / 60)) minutes."
    sleep 5; waited=$((waited + 5))
  done
  phase=done

  say ""
  say "edablo $new_version is running."
  say "The backup made before the update: $backup (copy it off this server)."
  if [ -s "$tmp/changed" ]; then
    say "Your earlier versions of the files you changed:"
    sed "s/\$/.before-update-$stamp/; s/^/    /" "$tmp/changed"
  fi
  line=$(env_get EDABLO_CAD_IMAGE) || line=
  [ -z "$line" ] || say "EDABLO_CAD_IMAGE in .env names a fixed image of the converter and was left as it is: $line"
}

main "$@"; exit
