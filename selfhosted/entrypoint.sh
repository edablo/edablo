#!/bin/bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# T2342: what the EDABLO image runs.
#   edablo serve         the panel (default)
#   edablo jobs          the background scans (due-date reminders, automation alerts, health)
#   edablo check         state of the installation and pending migrations; writes nothing
#   edablo unused-files  how many stored files nothing uses, and their size; deletes nothing.
#                        --clean-up removes those unused for a whole history period, after a
#                        question; only in the service `clean-up` (docker-compose.yml)
#   edablo button-rights  which buttons let a role change a field that is locked for it; reads only
#   edablo admin-link    a fresh one-time set-password link for the owner
#   edablo api-token <name> [e-mail]   a token for another program (n8n), shown once
#   edablo reset-2fa <e-mail> [company]   remove one person's lost second step
#   edablo designer-token create <name> [e-mail] [--days N] | list | revoke <id>
#                        a token an AI assistant builds with (for an owner), shown once
#   edablo hash-password  reads a password from stdin, prints its hash (for the installer)
#   edablo mcp           the MCP server for AI assistants (mcp/server.py; compose profile "mcp")
#   edablo healthcheck   exit 0 when the panel answers
set -u
cd /app || exit 1

# T2451: the panel's database password, made by the service db-setup (db-setup.sh) into
# a volume. Read here once, so every command of this image (serve, jobs, check, tokens)
# connects as the panel's own role. Not printed.
if [ -n "${PG_PASS_FILE:-}" ]; then
  if [ -r "$PG_PASS_FILE" ] && [ -s "$PG_PASS_FILE" ]; then
    PG_PASS=$(cat "$PG_PASS_FILE"); export PG_PASS
  elif [ "${1:-serve}" != healthcheck ] && [ "${1:-}" != mcp ]; then
    echo "[edablo] the database password $PG_PASS_FILE is missing: the service db-setup makes it." >&2
    echo "[edablo] Run  sudo docker compose up -d  (it runs db-setup first), then look at  sudo docker compose logs db-setup" >&2
  fi
fi

# T2594: an installation without .env (selfhosted/easy) keeps these three as files in a
# volume, made once by its service `secrets`. Each becomes the variable of its name when
# that variable is empty. Without EDABLO_SECRETS_DIR nothing here runs. Not printed.
if [ -n "${EDABLO_SECRETS_DIR:-}" ] && [ "${1:-serve}" != healthcheck ] && [ "${1:-}" != mcp ]; then
  for pair in BASEROW_ADMIN_PASS:baserow-admin-pass BASEROW_TOKEN_KEY:baserow-token-key FILE_TOKEN_KEY:file-token-key; do
    var=${pair%%:*}; file="$EDABLO_SECRETS_DIR/${pair##*:}"
    [ -z "${!var:-}" ] || continue
    if [ -r "$file" ] && [ -s "$file" ]; then
      export "$var=$(cat "$file")"
    else
      echo "[edablo] the secret $file is missing: the service secrets makes it. Start the whole project again." >&2
    fi
  done
fi

health() {   # health <url>
  python3 - "$1" <<'PY'
import sys, urllib.request
try:
    sys.exit(0 if urllib.request.urlopen(sys.argv[1], timeout=8).status == 200 else 1)
except Exception:
    sys.exit(1)
PY
}

child=""
stopping=0
trap 'stopping=1; [ -n "$child" ] && kill -TERM "$child" 2>/dev/null' TERM INT

pause() { sleep "$1" & child=$!; wait "$child"; child=""; }

# run <command>: in the background, so that a stop reaches it at once. (bash runs a trap only
# after a command in the foreground has ended: `docker compose stop` waited in vain for a
# running scan, and then killed it.)
run() {
  local rc
  "$@" & child=$!
  wait "$child"; rc=$?
  # `wait` returns early when the trap fires: wait again for the real end.
  while kill -0 "$child" 2>/dev/null; do wait "$child"; rc=$?; done
  child=""
  return "$rc"
}

serve() {
  mkdir -p /data/tenants /data/state /data/cache/thumbnails || exit 1
  # /tmp is a volume (docker-compose.yml): what a killed upload left there goes after a day.
  if [ -n "${EDABLO_SELF_HOSTED:-}" ]; then
    find /tmp -mindepth 1 -mmin +1440 -user "$(id -u)" -delete 2>/dev/null
  fi
  run python3 -m uvicorn backend.main:app --host 0.0.0.0 --port 8080 --timeout-graceful-shutdown 5
  rc=$?
  [ "$stopping" = 1 ] && exit 0
  # A start that failed (wrong .env, failed migration) exits with the reason as its last
  # log lines. The container is restarted by Docker, because `on-failure:N` would also
  # leave the panel down after a reboot of the host; this pause turns that restart from a
  # tight loop into one attempt a minute, so the reason stays readable.
  if [ "$rc" -ne 0 ]; then
    echo "[edablo] stopped with code $rc; next attempt in ${EDABLO_RETRY_DELAY:-60}s (sudo docker compose stop panel = no more attempts)"
    pause "${EDABLO_RETRY_DELAY:-60}"
  fi
  exit "$rc"
}

# T2404: a hung scan used to stop every other schedule of this container. Each scan has
# its own ceiling (a scan finishes in seconds to a few minutes); on the ceiling it is
# killed and the loop goes on, and the log says so.
job_timeout=900

job() {   # job <name> [python arguments; default: the script of that name]
  [ "$stopping" = 0 ] || return 0
  local name=$1 rc; shift
  [ $# -gt 0 ] || set -- "backend/scripts/$name.py"
  run timeout -k 10 "$job_timeout" python3 "$@"
  rc=$?
  [ "$stopping" = 0 ] || return 0
  if [ "$rc" -eq 124 ]; then echo "[jobs] $name stopped after ${job_timeout}s; it runs again at its next turn"
  elif [ "$rc" -ne 0 ]; then echo "[jobs] $name failed (code $rc); it runs again at its next turn"; fi
  return 0
}

many() {   # does this installation serve many companies? (the answer can change: a switch)
  python3 -c 'import sys; from backend import edablo_mode as m; sys.exit(0 if m.is_self_hosted() and not m.is_single() else 1)' 2>/dev/null
}

jobs_loop() {
  # Not before the panel is up: it creates the database these scans read.
  until health "${EDABLO_PANEL_URL:-http://panel:8080}/api/health"; do
    [ "$stopping" = 1 ] && exit 0
    pause 15
  done
  echo "[jobs] started"
  n=0
  while [ "$stopping" = 0 ]; do
    job automation_alert_scan                              # every 5 minutes
    [ $((n % 3)) -eq 0 ] && job health_scan_sweep          # every 15 minutes
    [ $((n % 12)) -eq 0 ] && job notification_scan         # every hour
    # Many companies: what each one uses (records, storage, users), for Customers and
    # for the company's own Usage page. With one company there are no plans to measure.
    [ $((n % 12)) -eq 0 ] && [ "$stopping" = 0 ] && many && job usage_collector -m backend.usage_collector
    n=$((n + 1))
    [ "$stopping" = 0 ] && pause 300
  done
}

case "${1:-serve}" in
  serve)       serve ;;
  jobs)        jobs_loop ;;
  check)       exec python3 -m backend.bootstrap --check ;;
  unused-files) shift; exec python3 -m backend.unused_files "$@" ;;
  button-rights) exec python3 -m backend.button_list --all ;;
  admin-link)  exec python3 -m backend.bootstrap --admin-link ;;
  api-token)   shift; exec python3 -m backend.bootstrap --api-token "$@" ;;
  reset-2fa)   shift; exec python3 -m backend.bootstrap --reset-2fa "$@" ;;
  designer-token) shift; exec python3 -m backend.bootstrap --designer-token "$@" ;;
  # The same hash as tenant_users.hash_password, without the panel's settings or database.
  hash-password) exec python3 -c 'import sys, bcrypt; print(bcrypt.hashpw(sys.stdin.buffer.read(), bcrypt.gensalt()).decode())' ;;
  mcp)         exec python3 /app/mcp/server.py ;;
  healthcheck) health http://127.0.0.1:8080/api/health ;;
  *)           exec "$@" ;;
esac
