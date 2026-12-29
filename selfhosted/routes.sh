#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Your own route server (OSRM) for EDABLO: choose an area, build its road map, switch it on.
#
#   ./routes.sh list [text]             areas you can choose (Geofabrik), e.g. list poland
#   ./routes.sh check <area> [...]      what building it needs, and whether it fits here
#   ./routes.sh build <area> [...]      download, build, test, switch on; several areas
#                                       become one map. Run it again to refresh the map.
#   ./routes.sh export <file.tar>       pack a map built here for another server
#   ./routes.sh import <file.tar>       take a map built on another machine and switch it on
#   ./routes.sh off                     back to the public demo server (keeps the map)
#
#   Options of check and build:
#     --only            only build the map here, do not switch it on (a machine that builds
#                       for another one needs Docker and this folder, not an installation)
#     --memory <MB>     how much memory the build may use. The default is safe next to a
#                       running panel: half of what is free. Set it only on a machine that
#                       does nothing else.
#
# Building needs far more memory than running. The build therefore starts only when the
# estimate fits, runs in a container that cannot take more than its limit, and is the first
# process the system stops when memory runs out. The running map is replaced only after the
# new one has answered a question. README, "Your own route server".
# When your user may not use Docker, it asks for your sudo password and goes on as root.
set -euo pipefail
export LC_ALL=C
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
MIRROR=${GEOFABRIK_URL:-https://download.geofabrik.de}
MIRROR=${MIRROR%/}
# Joining several areas needs osmium, which the OSRM image does not carry. It is built once
# into a local image from a pinned Debian (the only step with network), and the join itself
# then runs as the owner of this folder, without network.
MERGE_BASE=debian:13.8-slim@sha256:faa19aad47c2bab02ff384beff2e98af8a452d6a089015a639b502e123d48979
MERGE_IMAGE=edablo-osmium:13.8
NAME=edablo-routes-build
root="$here/osrm-data"          # new/ while building, map/ in use
keep_mb=1024                    # with --memory: what is always left for the system

die() { printf '%s\n' "$@" >&2; exit 1; }
say() { printf '%s\n' "$*"; }
gb() { awk -v m="$1" 'BEGIN { printf (m < 1000 ? "%d MB" : "%.1f GB"), (m < 1000 ? m : m / 1024) }'; }

# The checksum of a map comes from the same place as the map, so the way there must be safe:
# https only, also after a redirect. Plain http is for a mirror on this computer.
case $MIRROR in
  https://*) scheme='=https' ;;
  http://localhost|http://localhost[:/]*|http://127.0.0.1|http://127.0.0.1[:/]*) scheme='=http,https' ;;
  *) die "GEOFABRIK_URL must start with https:// (now: $MIRROR)." ;;
esac
fetch() { curl --proto "$scheme" --proto-redir "$scheme" "$@"; }

# shellcheck source=env-read.sh
. "$here/env-read.sh"
case ${1:-} in build|import|on|off) with_docker bash "${BASH_SOURCE[0]}" "$@" ;; esac
mine() { ( cd "$here" && own "$@" ); }   # files made as root go to the owner of this folder
env_value() {   # NAME's value in .env, read as docker compose reads it; empty when not set
  local v rc=0
  [ -f "$here/.env" ] || return 0
  v=$(env_get "$1" "$here/.env") || rc=$?
  [ "$rc" != 2 ] || die "$1 in .env cannot be read (see above)."
  printf '%s' "$v"
}

image() {   # the version named in .env, else the default in docker-compose.yml
  local i
  i=$(env_value OSRM_IMAGE)
  [ -n "$i" ] || i=$(sed -n 's/.*\${OSRM_IMAGE:-\([^}]*\)}.*/\1/p' "$here/docker-compose.yml")
  [ -n "$i" ] || die "No OSRM image is named in docker-compose.yml."
  printf '%s' "$i"
}

need_tools() {
  local t
  for t in "$@"; do command -v "$t" >/dev/null || die "$t is required."; done
}

# ── What a build needs, in MB, from the size of the download. Measured: README, the table.
# Rounded up on purpose.
need_memory() { awk -v s="$1" 'BEGIN { printf "%d", 7 * s + 400 }'; }
need_disk()   { awk -v s="$1" 'BEGIN { printf "%d", 3 * s + 300 }'; }

mem_available() { awk '/^MemAvailable:/ { printf "%d", $2 / 1024 }' /proc/meminfo; }
swap_used_percent() {
  awk '/^SwapTotal:/ { t = $2 } /^SwapFree:/ { f = $2 } END { printf "%d", (t ? 100 * (t - f) / t : 0) }' /proc/meminfo
}

memory_limit() {   # what the build may use, in MB
  local free
  free=$(mem_available)
  if [ -n "$memory" ]; then
    [ "$memory" -le $((free - keep_mb)) ] ||
      die "--memory $memory is too much: $(gb "$free") is free here and $(gb $keep_mb) has to stay free."
    printf '%s' "$memory"
  else
    printf '%s' $((free / 2 > 256 ? free / 2 - 256 : 0))
  fi
}

fits() {   # fits <download MB>: says what is needed and what there is; status 1 = do not start
  local size=$1 need limit disk free_disk swap ok=0 fs
  need=$(need_memory "$size"); disk=$(need_disk "$size")
  limit=$(memory_limit) || exit 1
  free_disk=$(df -Pm "$root" | awk 'NR == 2 { print $4 }')
  swap=$(swap_used_percent)
  fs=$(stat -f -c %T "$root")
  say "Memory:   up to $(gb "$need") needed to build; $(gb "$(mem_available)") free here, the build may use $(gb "$limit")"
  say "Disk:     about $(gb "$disk") needed while building; $(gb "$free_disk") free here"
  if [ "$need" -gt "$limit" ]; then
    ok=1; say "  -> Not enough memory. Building anyway could stop the panel and its database."
  fi
  if [ "$swap" -gt 50 ]; then
    ok=1; say "  -> Swap is $swap% full: this server is already short of memory."
  fi
  if [ "$disk" -gt "$free_disk" ]; then ok=1; say "  -> Not enough disk."; fi
  case $fs in
    tmpfs|ramfs) ok=1; say "  -> $root is kept in memory ($fs). Move this folder to a disk." ;;
  esac
  return $ok
}

ways_out() {
  say ""
  say "What you can do:"
  say "  - free memory: stop programs you do not need; when swap stays full, restart the server"
  say "  - choose a smaller area, or only the regions you drive in: ./routes.sh list"
  say "  - build it on a larger computer and bring the result here (README, \"Build it on"
  say "    another machine\"): ./routes.sh build --only, export, import"
}

# ── Areas ───────────────────────────────────────────────────────────────────
url_of() { printf '%s/%s-latest.osm.pbf' "$MIRROR" "$1"; }

size_of() {   # MB of the download, rounded up
  local head bytes rc=0
  head=$(fetch -fsIL --retry 3 --retry-connrefused --max-time 60 "$(url_of "$1")") || rc=$?
  [ $rc != 22 ] || die "No area called \"$1\" was found at $MIRROR. See: ./routes.sh list"
  [ $rc = 0 ] || die "$MIRROR cannot be reached (curl: $rc). Check the connection and try again."
  bytes=$(printf '%s' "$head" | tr -d '\r' | awk 'tolower($1) == "content-length:" { s = $2 } END { print s }')
  # Digits only: bash would read anything else in $(( )) as an expression.
  [[ $bytes =~ ^[0-9]{1,15}$ ]] || die "$MIRROR did not say how large \"$1\" is. Try again later."
  printf '%s' $((10#$bytes / 1000000 + 1))
}

areas_total() {   # prints the size of each area; the sum goes to $total
  local a s
  total=0
  for a in "$@"; do
    [[ $a =~ ^[a-z0-9-]+(/[a-z0-9-]+)*$ ]] || die "\"$a\" is not the name of an area. See: ./routes.sh list"
    s=$(size_of "$a") || exit 1
    say "Area:     $a, $(gb "$s") to download"
    total=$((total + s))
  done
}

cmd_list() {
  need_tools curl
  local index
  index=$(fetch -fsSL --retry 3 --retry-connrefused --max-time 60 "$MIRROR/index-v1-nogeom.json") ||
    die "$MIRROR cannot be reached. Check the connection and try again."
  printf '%s' "$index" | grep -o '"pbf":"[^"]*-latest\.osm\.pbf"' |
    sed 's/^"pbf":"https\{0,1\}:\/\/[^/]*\///; s/-latest\.osm\.pbf"$//' |
    sort -u | { grep -i -- "${1:-}" || die "No area matches \"${1:-}\"."; }
}

# ── Containers ──────────────────────────────────────────────────────────────
merge_image() {   # the image that joins areas: built once, from a pinned Debian
  docker image inspect "$MERGE_IMAGE" >/dev/null 2>&1 && return 0
  say "== Preparing the tool that joins areas (once, about 30 MB)"
  printf 'FROM %s\nRUN apt-get -qq update && apt-get -qq install -y --no-install-recommends osmium-tool >/dev/null && rm -rf /var/lib/apt/lists/*\nUSER 65534:65534\n' \
    "$MERGE_BASE" | docker build -q -t "$MERGE_IMAGE" - >/dev/null \
    || die "The tool that joins areas could not be prepared (docker build of $MERGE_BASE with osmium-tool)."
}

env_tmp=
cleanup() {
  [ -z "$env_tmp" ] || rm -f "$env_tmp"      # a copy of .env, with every secret in it
  docker rm -f "$NAME" "$NAME-test" >/dev/null 2>&1 || true
}

step() {   # step <title> <image> <command...>: one part of the build, with progress
  local title=$1 img=$2 start state code oom used ram
  shift 2
  start=$SECONDS
  mine "$root/new"
  say "== $title"
  cleanup
  docker run -d --name "$NAME" --network "$net" --user "$user" \
    --cap-drop ALL --security-opt no-new-privileges \
    --memory="${limit}m" --memory-swap="${limit}m" --cpu-shares=128 --oom-score-adj=1000 \
    -v "$root/new:/data" "$img" "$@" >/dev/null
  while state=$(docker inspect -f '{{.State.Running}}' "$NAME") && [ "$state" = true ]; do
    sleep 2
    if [ $(((SECONDS - start) % 20)) -lt 2 ]; then
      used=$(docker stats --no-stream --format '{{.MemUsage}}' "$NAME" 2>/dev/null || true)
      say "   $((SECONDS - start)) s, memory $used"
    fi
  done
  docker logs "$NAME" >"$root/new/step.log" 2>&1
  cat "$root/new/step.log" >>"$log"
  # OSRM says itself how much memory each part took at most.
  ram=$(sed -n 's/.*peak bytes used: \([0-9]*\).*/\1/p' "$root/new/step.log" | tail -n 1)
  rm -f "$root/new/step.log"
  ram=$((${ram:-0} / 1048576))
  [ "$ram" -le "$peak" ] || peak=$ram
  code=$(docker inspect -f '{{.State.ExitCode}}' "$NAME")
  oom=$(docker inspect -f '{{.State.OOMKilled}}' "$NAME")
  cleanup
  [ "$code" = 0 ] && { say "   done in $((SECONDS - start)) s$([ "$ram" = 0 ] || printf ', at most %s of memory' "$(gb "$ram")")"; return 0; }
  if [ "$oom" = true ]; then
    say "The build needed more than the $(gb "$limit") it may use and was stopped. Nothing else was touched."
    ways_out; exit 1
  fi
  if [ "$code" = 137 ]; then
    die "The system stopped the build because memory ran out. The map in use was not touched."
  fi
  tail -n 5 "$log" >&2
  die "This step failed (code $code). The whole log: $log"
}

probe() {   # probe <folder>: start the map on a free local port and ask it for a route
  local port answer place i mem
  say "== Testing the new map"
  cleanup
  # An imported map comes from outside: whatever its files make the server do, it can use no
  # more memory than the map is large, change nothing and gain no rights.
  mem=$(($(du -sm "$1" | cut -f1) + 512))
  docker run -d --name "$NAME-test" --user "$user" --read-only \
    --cap-drop ALL --security-opt no-new-privileges --pids-limit 256 \
    --memory="${mem}m" --memory-swap="${mem}m" -p 127.0.0.1::5000 -v "$1:/data:ro" "$(image)" \
    osrm-routed --algorithm mld --mmap=1 /data/map.osrm >/dev/null
  port=$(docker port "$NAME-test" 5000/tcp 2>/dev/null | head -n 1 | sed 's/.*://' || true)
  if [ -z "$port" ]; then
    docker logs "$NAME-test" >>"$log" 2>&1 || true
    tail -n 5 "$log" >&2
    die "The test of the new map did not start, so the map is not used. The log: $log"
  fi
  for i in $(seq 1 60); do
    # The roads nearest to 0,0: wherever the area is, that is some road in it.
    answer=$(curl -s --max-time 10 "http://127.0.0.1:$port/nearest/v1/driving/0,0?number=10" || true)
    case $answer in *'"code":"Ok"'*) break ;; esac
    [ "$(docker inspect -f '{{.State.Running}}' "$NAME-test")" = true ] || break
    sleep 1
  done
  place=$(printf '%s' "$answer" | grep -o '"location":\[[-0-9.e,]*\]' | sed 's/.*\[\(.*\)\]/\1/' | sed -n '1p;$p' | paste -sd';' -)
  case $place in *';'*) ;; *) place="$place;$place" ;; esac
  answer=$(curl -s --max-time 30 "http://127.0.0.1:$port/route/v1/driving/$place?overview=false" || true)
  docker logs "$NAME-test" >>"$log" 2>&1 || true
  cleanup
  case $answer in
    *'"code":"Ok"'*|*'"code":"NoRoute"'*) say "   the map answers" ;;
    *) tail -n 5 "$log" >&2; die "The new map does not answer, so it is not used. The log: $log" ;;
  esac
}

lock() {   # one ./routes.sh at a time changes the map and .env; what it leaves is cleaned up
  need_tools flock
  mkdir -p "$root"
  exec 9>"$root/.lock"
  mine "$root"
  flock -n 9 || die "Another ./routes.sh is working in this folder."
  trap cleanup EXIT
  trap 'exit 1' INT TERM HUP
}

# ── Switching on and off ────────────────────────────────────────────────────
put_env() {   # put_env NAME value; called with the lock held, whose trap removes $env_tmp
  env_tmp=$(mktemp "$here/.env.XXXXXX")
  # The value goes through the environment: awk -v would read a \ in it as an escape.
  ENV_N="$1" ENV_V="$2" awk 'BEGIN { n = ENVIRON["ENV_N"]; v = ENVIRON["ENV_V"] }
    index($0, n "=") == 1 { print n "=" v; done = 1; next }
    { print }
    END { if (!done) print n "=" v }' "$here/.env" >"$env_tmp"
  chmod --reference="$here/.env" "$env_tmp"
  mine "$env_tmp"
  mv "$env_tmp" "$here/.env"
  env_tmp=
}

profiles() {   # COMPOSE_PROFILES without `routes`
  env_value COMPOSE_PROFILES | tr ',' '\n' | tr -d ' ' | grep -vx -e routes -e '' | paste -sd, - || true
}

running() { [ -n "$(cd "$here" && docker compose ps -q panel 2>/dev/null)" ]; }

install_map() {   # new/ becomes map/; the previous map is kept until the switch is done
  rm -rf "$root/previous"
  if [ -d "$root/map" ]; then mv "$root/map" "$root/previous"; fi
  mv "$root/new" "$root/map"
  mine "$root"
}

switch_on() {
  local old others
  if [ ! -f "$here/.env" ]; then
    say "The map is ready, but there is no .env here yet. After ./init-env.sh run:"
    say "  ./routes.sh on"
    return 0
  fi
  [ -f "$root/map/INFO" ] || die "There is no map yet. Build or import one first."
  old=$(env_value OSRM_URL)
  others=$(profiles)
  if [ -n "$old" ] && [ "$old" != http://osrm:5000 ]; then say "OSRM_URL was $old; it now names the included server."; fi
  put_env OSRM_URL http://osrm:5000
  put_env COMPOSE_PROFILES "${others:+$others,}routes"
  if running; then
    ( cd "$here" && docker compose up -d --no-deps --force-recreate osrm && docker compose up -d panel jobs )
    rm -rf "$root/previous"
    say "Your own route server is on. Check: Workspace > Integrations > Driving routes > Test."
  else
    rm -rf "$root/previous"
    say "Set in .env. Your own route server starts with: $D compose up -d"
  fi
}

cmd_on() { lock; switch_on; }

cmd_off() {
  [ -f "$here/.env" ] || die "No .env here: nothing to switch off."
  lock
  put_env COMPOSE_PROFILES "$(profiles)"
  if [ "$(env_value OSRM_URL)" = http://osrm:5000 ]; then put_env OSRM_URL ""; fi
  ( cd "$here" && docker compose --profile routes rm -sf osrm )
  if running; then ( cd "$here" && docker compose up -d panel jobs ); fi
  say "Routes use the public demo server again. The map stays in osrm-data/; delete that folder to free the disk."
}

# ── Building ────────────────────────────────────────────────────────────────
start_work() {   # a fresh new/ and log
  lock
  rm -rf "$root/new"; mkdir -p "$root/new"
  log="$root/build.log"; : >"$log"
  # The containers of the build run as the owner of this folder, also when sudo started this.
  user=$(id -u):$(id -g)
  [ "$(id -u)" != 0 ] || user=$(stat -c %u:%g "$here")
}

cmd_check() {
  need_tools curl awk
  mkdir -p "$root"
  areas_total "$@"
  if fits "$total"; then say "It fits. Build it with: ./routes.sh build $*"; else ways_out; exit 1; fi
}

cmd_build() {
  local a file img started=$SECONDS size fetched
  need_tools curl awk docker flock md5sum
  img=$(image)
  start_work
  areas_total "$@"
  size=$total
  fits "$size" || { ways_out; exit 1; }
  docker image inspect "$img" >/dev/null 2>&1 || docker pull "$img"
  [ "$#" -lt 2 ] || merge_image

  local n=0
  for a in "$@"; do
    n=$((n + 1)); file="$root/new/$n.osm.pbf"
    say "== Downloading $a"
    bar=--silent; if [ -t 2 ]; then bar=--progress-bar; fi
    fetch -fL --retry 3 $bar --show-error -o "$file" "$(url_of "$a")" || die "The download of $a failed."
    sum=$(fetch -fsSL --retry 3 "$(url_of "$a").md5" | cut -d' ' -f1) || die "The checksum of $a could not be read."
    [[ $sum =~ ^[0-9a-f]{32}$ ]] || die "$MIRROR did not send a checksum for $a. Try again later."
    printf '%s  %s\n' "$sum" "$file" | md5sum -c --quiet - || die "The download of $a is damaged. Run the command again."
  done

  # The download may have taken an hour: look again before the part that needs memory.
  fits "$size" >/dev/null || { say "Memory or disk became short during the download:"; fits "$size" || true; ways_out; exit 1; }
  limit=$(memory_limit)
  fetched=$SECONDS

  if [ "$n" -gt 1 ]; then
    net=none; peak=0
    step "Joining $n areas" "$MERGE_IMAGE" sh -c \
      'osmium merge --no-progress /data/[0-9]*.osm.pbf -o /data/map.osm.pbf'
    rm -f "$root"/new/[0-9]*.osm.pbf
  else
    mv "$root/new/1.osm.pbf" "$root/new/map.osm.pbf"
  fi
  net=none; peak=0
  step "Reading the roads (1 of 3, the part that needs the memory)" "$img" osrm-extract -p /opt/car.lua /data/map.osm.pbf
  rm -f "$root/new/map.osm.pbf"
  step "Dividing the map (2 of 3)" "$img" osrm-partition /data/map.osrm
  step "Computing driving times (3 of 3)" "$img" osrm-customize /data/map.osrm
  probe "$root/new"
  { say "image=$img"; say "areas=$*"; say "built=$(date -u +%Y-%m-%d)"
    say "download_mb=$size"; say "peak_mb=$peak"; say "build_seconds=$((SECONDS - fetched))"; } >"$root/new/INFO"
  install_map
  say "The map of $* is ready: $(du -sh "$root/map" | cut -f1) on disk, after $(((SECONDS - started + 59) / 60)) min."
  if [ "$only" = 1 ]; then
    say "Pack it for the other server with: ./routes.sh export map.tar"
  else
    switch_on
  fi
}

cmd_export() {
  [ $# -eq 1 ] || die "Usage: ./routes.sh export <file.tar>"
  [ -f "$root/map/INFO" ] || die "There is no map here yet. Build one first."
  [ ! -e "$1" ] || die "$1 already exists - nothing changed."
  tar --force-local -cf "$1" -C "$root/map" .
  say "Packed into $1 ($(du -h "$1" | cut -f1)). Copy it to the other server and run there:"
  say "  ./routes.sh import $(basename "$1")"
}

cmd_import() {
  local built here_img odd
  [ $# -eq 1 ] && [ -f "$1" ] || die "Usage: ./routes.sh import <file.tar>"
  need_tools curl docker flock
  local file; file=$(realpath "$1")
  here_img=$(image)
  start_work
  # Looked at before it is unpacked: export writes plain files in one folder, nothing else.
  odd=$(tar --force-local --numeric-owner -tvf "$file" | awk '
    { name = $0; sub(/^[^ ]+ +[^ ]+ +[^ ]+ +[^ ]+ +[^ ]+ /, "", name) }
    $1 ~ /^d/ && name == "./" { next }
    $1 !~ /^-[rwx-]+$/ || name !~ /^(\.\/)?[A-Za-z0-9_][A-Za-z0-9._-]*$/ { print }') ||
    die "$1 cannot be read as a .tar file - nothing changed."
  [ -z "$odd" ] || die "$1 was not made by ./routes.sh export - nothing changed. In it:" "$(printf '%s\n' "$odd" | sed -n 1,3p)"
  tar --force-local -xf "$file" --no-same-owner --no-same-permissions -C "$root/new"
  [ -f "$root/new/INFO" ] || die "$1 was not made by ./routes.sh export - nothing changed."
  built=$(sed -n 's/^image=//p' "$root/new/INFO")
  [ "$built" = "$here_img" ] ||
    die "The map was built with $built, this installation runs $here_img." \
        "A map works only with the version that built it. Nothing changed."
  mine "$root/new"      # unpacked by root under umask 077, the test could not read it
  probe "$root/new"
  install_map
  say "Imported: $(sed -n 's/^areas=//p' "$root/map/INFO"), built $(sed -n 's/^built=//p' "$root/map/INFO")."
  switch_on
}

# ────────────────────────────────────────────────────────────────────────────
command=${1:-}; [ $# -eq 0 ] || shift
only=0; memory=; args=()
while [ $# -gt 0 ]; do
  case $1 in
    --only) only=1 ;;
    --memory) shift; memory=${1:-}; [[ $memory =~ ^[0-9]+$ ]] || die "--memory needs a number of MB, e.g. --memory 12000" ;;
    -*) die "Unknown option $1" ;;
    *) args+=("$1") ;;
  esac
  shift
done
set -- ${args[@]+"${args[@]}"}

case $command in
  list) cmd_list "$@" ;;
  check|build) [ $# -gt 0 ] || die "Name an area, e.g. ./routes.sh $command europe/monaco (./routes.sh list shows them)"
    "cmd_$command" "$@" ;;
  export) cmd_export "$@" ;;
  import) cmd_import "$@" ;;
  on) cmd_on ;;
  off) cmd_off ;;
  *) sed -n '2,/^set -euo/p' "${BASH_SOURCE[0]}" | sed '$d; s/^# \{0,1\}//'; [ -z "$command" ] || exit 1 ;;
esac
