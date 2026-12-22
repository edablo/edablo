#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Everything CI runs, in one place. CI calls the same parts.
#
#   ./scripts/check.sh            all parts
#   ./scripts/check.sh quick      scan, lint and checks, no tests
#   ./scripts/check.sh scan | lint | checks | build | test-frontend | test-backend
set -uo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
ROOT=$PWD
rc=0

run() {   # run <label> <command...>: print the output only when it failed or checked nothing
  local label=$1 out; shift
  if out=$("$@" 2>&1); then
    case "$out" in
      *"nothing checked"*) echo "FAIL  $label (checked nothing)"; rc=1 ;;
      *) echo "ok    $label" ;;
    esac
  else
    echo "FAIL  $label"; printf '%s\n' "$out" | tail -25 | sed 's/^/      /'; rc=1
  fi
}

scan() {
  run "public scan finds planted data" python3 scripts/test_public_scan.py
  run "CLA bot" python3 scripts/test_cla.py
  run "no workflow merges" python3 scripts/test_workflows.py
  run "public scan" python3 scripts/public_scan.py
  run "licence line in every source file" python3 backend/scripts/spdx_headers.py
  run "credentials" python3 backend/scripts/check_secrets.py --root .
  if command -v gitleaks >/dev/null; then run "gitleaks" gitleaks dir . --redact --no-banner
  else echo "skip  gitleaks (not installed; CI runs it)"; fi
}

lint() {
  run "eslint" bash -c "cd frontend && ./node_modules/.bin/eslint src --quiet"
  run "python compiles" python3 -m compileall -q backend mcp scripts auth.py config.py
}

checks() {
  mapfile -t ui < <(git ls-files 'frontend/src/*.js' 'frontend/src/*.jsx' '*.css')
  mapfile -t js < <(git ls-files 'frontend/src/*.js' 'frontend/src/*.jsx')
  mapfile -t css < <(git ls-files '*.css')
  [ "${#js[@]}" -gt 0 ] && [ "${#css[@]}" -gt 0 ] || { echo "FAIL  no files listed (is this a git checkout?)"; rc=1; return; }
  local c
  for c in color_tokens radius_tokens icon_sizes shadow_tokens font_tokens select_metrics \
           storage_access bare_handlers line_length overlay_width; do
    run "$c" python3 "backend/scripts/check_$c.py" --root "$ROOT" "${ui[@]}"
  done
  for c in zindex cjs_syntax harness_no_undef silent_except pg_conn_closed row_scope_coverage \
           table_id_scope test_imports import_cycle_backend audit_actions print_parity chart_type_parity; do
    run "$c" python3 "backend/scripts/check_$c.py" --root "$ROOT"
  done
  for c in palette_sync groupable_sync sort_dir_labels collation endpoint_calls link_dim_filter \
           help_registry record_nav_registry row_scope_write_coverage seed_link_keys; do
    run "$c" python3 "backend/scripts/check_$c.py"
  done
  run "imports are declared" python3 backend/scripts/check_req_drift.py --root . --imports-only
  for c in unknown_props tap_targets harness_anchor config_defaults view_scope view_integrity_refs; do
    run "$c" node "frontend/scripts/check_$c.cjs" --root "$ROOT"
  done
  for c in named_imports updater_side_effects setvalues_sources; do
    run "$c" node "frontend/scripts/check_$c.cjs"
  done
  run "orphan modules" node frontend/scripts/check_import_cycles.cjs --strict-orphans
  run "use_before_define" node frontend/scripts/check_use_before_define.cjs "${js[@]}"
  run "css_parses" node frontend/scripts/check_css_parses.cjs "${css[@]}"
}

build() { run "vite build" npm --prefix frontend run build; }

tests() {   # tests <interpreter> <files...>
  local with=$1 t n=0; shift
  for t in "$@"; do [ -e "$t" ] || continue; n=$((n + 1)); run "$(basename "$t")" "$with" "$t"; done
  [ "$n" -gt 0 ] || { echo "FAIL  no tests found"; rc=1; }
}
test-frontend() { tests node frontend/scripts/test_*.cjs; }
test-backend() { mkdir -p frontend/dist/assets; EDABLO_STRICT_IMPORTS=1 tests python3 backend/scripts/test_*.py; }

case "${1:-all}" in
  all) scan; lint; checks; build; test-frontend; test-backend ;;
  quick) scan; lint; checks ;;
  scan|lint|checks|build|test-frontend|test-backend) "$1" ;;
  *) sed -n '2,7p' "$0"; exit 2 ;;
esac
[ "$rc" = 0 ] && echo "PASS" || echo "FAILED"
exit $rc
