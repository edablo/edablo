#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# T2363: the numbers behind the table "What it needs" in selfhosted/README.md.
# Builds each area with selfhosted/routes.sh and prints one Markdown row per area: download,
# peak memory of the build (OSRM's own figure), memory while running, disk, time.
#
#   backend/scripts/measure_routes.sh <area> [...]
#
# Runs in CI (.github/workflows/routes.yml, by hand). Not on our own servers: a build next
# to other programs has taken a machine down before (KL-736).
set -euo pipefail
root=$(cd "$(dirname "$0")/../.." && pwd)
work=$(mktemp -d "${MEASURE_DIR:-$HOME}/routes-XXXXXX")
trap 'docker rm -f routes-serve >/dev/null 2>&1 || true; rm -rf "$work"' EXIT
free=$(awk '/^MemAvailable:/ { printf "%d", $2 / 1024 }' /proc/meminfo)

anon() {   # memory the running server holds for itself, in MB (page cache not counted)
  local id; id=$(docker inspect -f '{{.State.Pid}}' routes-serve)
  awk '/^RssAnon:/ { printf "%d", $2 / 1024 }' "/proc/$id/status"
}

echo "$(nproc) processors ($(sed -n 's/^model name.*: //p' /proc/cpuinfo | head -n 1)), $free MB free"
rows="| Area | Download MB | Build peak MB | Estimate MB | Disk at most MB | Map MB | Running MB | Running, all in memory MB | Build s |
|---|---|---|---|---|---|---|---|---|"
for area in "$@"; do
  dir="$work/${area//\//-}"
  cp -R "$root/selfhosted" "$dir"
  echo "::group::$area"
  # The estimate of the script is given as the limit: a build that fits proves the estimate.
  mb=$(curl -fsIL --retry 5 --retry-all-errors "https://download.geofabrik.de/$area-latest.osm.pbf" | tr -d '\r' | awk 'tolower($1) == "content-length:" { s = $2 } END { printf "%d", s / 1000000 + 1 }')
  eval "$(grep -E '^need_(memory|disk)\(\)' "$dir/routes.sh")"
  limit=$(need_memory "$mb")
  sed -i "s/^keep_mb=[0-9]*/keep_mb=400/" "$dir/routes.sh"   # nothing else runs on this machine
  ( while [ -d "$dir" ]; do { du -sm "$dir/osrm-data" 2>/dev/null || true; } | cut -f1; sleep 1; done ) >"$work/disk" &
  watch=$!
  if ! "$dir/routes.sh" build --only --memory "$limit" "$area"; then
    echo "::endgroup::"; kill $watch || true
    tail -n 5 "$dir/osrm-data/build.log" || true
    rows="$rows
| $area | $mb | not built with $limit MB | | | | | | |"
    rm -rf "$dir"; continue
  fi
  kill $watch || true
  info() { sed -n "s/^$1=//p" "$dir/osrm-data/map/INFO"; }
  image=$(info image)
  disk=$(sort -n "$work/disk" | tail -n 1)
  map=$(du -sm "$dir/osrm-data/map" | cut -f1)
  for way in --mmap=1 ""; do
    docker run -d --name routes-serve -p 127.0.0.1:5000:5000 -v "$dir/osrm-data/map:/data:ro" "$image" \
      osrm-routed --algorithm mld $way /data/map.osrm >/dev/null
    for _ in $(seq 120); do
      case $(curl -s "http://127.0.0.1:5000/nearest/v1/driving/0,0" || true) in *'"code":"Ok"'*) break ;; esac
      sleep 1
    done
    if [ -n "$way" ]; then mapped=$(anon); else loaded=$(anon); fi
    docker rm -f routes-serve >/dev/null
  done
  rows="$rows
| $area | $mb | $(info peak_mb) | $limit | $disk | $map | $mapped | $loaded | $(info build_seconds) |"
  rm -rf "$dir"
  echo "::endgroup::"
done
echo "$rows"
[ -z "${GITHUB_STEP_SUMMARY:-}" ] || echo "$rows" >>"$GITHUB_STEP_SUMMARY"
