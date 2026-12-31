# SPDX-License-Identifier: AGPL-3.0-or-later
# Reads one value from a .env file the way docker compose reads it. Not run on its own:
# backup.sh, restore.sh, recovery.sh and routes.sh load it with  . ./env-read.sh
#
#   env_get NAME [FILE]     prints the value (FILE defaults to .env)
#                           exit 0 found, 1 not in the file, 2 found but not readable
#   one_at_a_time           stops when another backup.sh or restore.sh works here
#   with_docker CMD...      starts CMD (the script itself) again with sudo when this user may
#                           not use Docker; does nothing when they may
#   own FILE...             gives files made as root to the owner of this folder
#   newer, image_id, from_image, version_of, free_kb, disk_of, pull_missing, keep_old   helpers of the two
#                           update scripts
#   $D                      docker, as this person types it: "docker" or "sudo docker"
#
# What compose does and this does too:
#   - the LAST line with the name wins
#   - Windows line ends (CRLF) are ignored
#   - blank lines and lines starting with # are skipped; "export NAME=..." is allowed
#   - 'single quotes': the text between them, exactly; only \' stands for a quote
#   - "double quotes": \n \r \t \\ \" \$ are read as escapes
#   - no quotes: a comment starts at " #" (a # with a space before it); spaces around
#     the value are dropped
# What it refuses (exit 2, with the reason): a "$" in a value that is not in single
# quotes. Compose would replace it with another variable, and guessing that wrong would
# give a wrong password. Put such a value in single quotes. An unclosed quote too, and text
# after the closing quote that is not a comment: compose takes it for the next setting.
env_get() {
  [ -f "${2:-.env}" ] || return 1
  ENV_WANT="$1" awk -v sq="'" '
    BEGIN { want = ENVIRON["ENV_WANT"] }
    { sub(/\r$/, "") }
    /^[ \t]*(#|$)/ { next }
    {
      line = $0
      sub(/^[ \t]+/, "", line)
      sub(/^export[ \t]+/, "", line)
      i = index(line, "=")
      if (!i) next
      k = substr(line, 1, i - 1)
      sub(/[ \t]+$/, "", k)
      if (k != want) next
      found = 1; bad = ""; val = ""
      v = substr(line, i + 1)
      sub(/^[ \t]+/, "", v)
      c = substr(v, 1, 1)
      if (c == sq) {
        closed = 0; esc = 0
        for (p = 2; p <= length(v); p++) {
          ch = substr(v, p, 1)
          if (ch == sq && !esc) { closed = 1; break }
          if (ch == sq) val = substr(val, 1, length(val) - 1) sq
          else val = val ch
          esc = (ch == "\\") ? !esc : 0
        }
        if (!closed) { bad = "an opening single quote without a closing one"; next }
        rest = substr(v, p + 1)
      } else if (c == "\"") {
        closed = 0
        for (p = 2; p <= length(v); p++) {
          ch = substr(v, p, 1)
          if (ch == "\\" && p < length(v)) {
            p++; e = substr(v, p, 1)
            if (e == "n") val = val "\n"
            else if (e == "r") val = val "\r"
            else if (e == "t") val = val "\t"
            else if (e == "\\" || e == "\"" || e == "$") val = val e
            else val = val "\\" e
          } else if (ch == "\"") { closed = 1; break }
          else if (ch == "$") { bad = "a $ inside double quotes (use single quotes)"; break }
          else val = val ch
        }
        if (!closed && bad == "") bad = "an opening double quote without a closing one"
        rest = substr(v, p + 1)
      } else {
        if (v ~ /^#/) v = ""
        if (match(v, /[ \t]#/)) v = substr(v, 1, RSTART - 1)
        sub(/[ \t]+$/, "", v)
        if (index(v, "$")) bad = "a $ in a value without quotes (use single quotes)"
        val = v; rest = ""
      }
      if (bad == "" && rest !~ /^[ \t]*(#|$)/) bad = "text after the closing quote"
    }
    END {
      if (!found) exit 1
      if (bad != "") { printf "%s in %s: %s\n", want, FILENAME, bad > "/dev/stderr"; exit 2 }
      printf "%s", val
    }' "${2:-.env}"
}

# one_at_a_time: backup.sh and restore.sh stop and start the same containers, so only one of
# them works in an installation at a time (a backup by hand while the nightly one runs). T2514
# The lock is on the folder itself: no lock file that root makes and the cron user cannot open.
one_at_a_time() {
  command -v flock >/dev/null || { echo "Note: no flock on this server, so nothing stops a second backup or restore from running at the same time." >&2; return 0; }
  exec 8<.
  _rc=0; flock -n 8 || _rc=$?
  [ "$_rc" != 1 ] || { echo "Another ./backup.sh or ./restore.sh is working in this folder. Nothing changed; try again when it is done."; exit 1; }
}

# with_docker: Docker belongs to root. A user outside the group docker needs no other rights
# than sudo: the whole script runs again with it, so the password is asked once, at the start,
# and not in the middle of a backup while the panel is stopped. T2656
D=docker; [ -z "${SUDO_USER:-}" ] || D="sudo docker"
with_docker() {
  [ "$(id -u)" != 0 ] || return 0
  _said=$(docker info 2>&1) || true        # no pipe: routes.sh runs with pipefail
  case $_said in *[Pp]ermission\ denied*) ;; *) return 0 ;; esac
  command -v sudo >/dev/null || { echo "Your user may not use Docker, and there is no sudo here: run this as root." >&2; exit 1; }
  echo "Docker needs root here: going on with sudo." >&2
  # sudo drops the environment; the one variable a script reads from it is routes.sh's.
  exec sudo env ${GEOFABRIK_URL:+"GEOFABRIK_URL=$GEOFABRIK_URL"} "$@"
}
# own: what root makes in the installation folder stays the property of whoever owns that
# folder (.env, backups), so they can read, copy and delete it as before. A disk that knows no
# owners (a USB stick) is no error.
own() {
  [ "$(id -u)" = 0 ] || return 0
  chown -hR "$(stat -c %u:%g .)" "$@" 2>/dev/null || true
}

# For update.sh and easy/update.sh.
# newer A B: is version A newer than B? 2.0.0-beta.1 comes before 2.0.0 (sort -V puts a "~"
# before everything); what follows a + or @ (a digest) does not count.
newer() {
  _a=$(printf '%s' "${1%%[+@]*}" | sed 's/-/~/') _b=$(printf '%s' "${2%%[+@]*}" | sed 's/-/~/')
  [ "$_a" != "$_b" ] && [ "$(printf '%s\n%s\n' "$_a" "$_b" | sort -V | tail -n 1)" = "$_a" ]
}
image_id() { docker image inspect --format '{{.Id}}' "$1" 2>/dev/null; }
# from_image IMAGE PROGRAM ARGS...: one program out of an image, without a network.
from_image() {
  _i=$1 _p=$2; shift 2
  docker run --rm --no-healthcheck --network none --entrypoint "$_p" "$_i" "$@"
}
# version_of IMAGE: its number. The file VERSION of a beta says 2.0.0, as in the finished version;
# which beta it is (2.0.0-beta.1) stands in the image's label.
version_of() {
  _v=$(from_image "$1" cat /app/VERSION) || return 1
  _l=$(docker image inspect --format '{{index .Config.Labels "org.opencontainers.image.version"}}' "$1" 2>/dev/null) || _l=
  case $_l in "$_v"-*) _v=$_l ;; esac
  printf '%s\n' "$_v"
}
# pull_missing: reads names of images, one in a line, and downloads those that are not here.
# (`docker compose pull --policy missing` does the same, but only from Compose 2.22 on.) T2713
pull_missing() {
  while IFS= read -r _i; do
    [ -z "$_i" ] || image_id "$_i" >/dev/null || docker pull "$_i" </dev/null || return 1
  done
}
# keep_old: the way back needs a name for the image that runs now. The registry of edablo keeps
# every release under its number; another moving name (a test build, a copy elsewhere) may have no
# such number, so the image gets a name of its own here. One is kept, the latest. Sets old_name;
# reads old_id, old_cad, image, old_tag (the name it was started with) and old_version of the
# calling script. T2713
keep_old() {
  old_name=$old_version
  case $old_tag in [0-9]*) return 0 ;; esac
  [ "$image:$old_tag" != ghcr.io/edablo/edablo:stable ] || return 0
  _own=$(printf '%s' "$old_version" | tr -c 'A-Za-z0-9_.-' -)-before-update
  docker tag "$old_id" "$image:$_own" >/dev/null 2>&1 || return 0
  [ -z "$old_cad" ] || docker tag "$old_cad" "$image:$_own-cad" >/dev/null 2>&1 || true
  old_name=$_own
  for _t in $(docker image ls --format '{{.Tag}}' "$image" 2>/dev/null); do
    case $_t in "$_own"|"$_own-cad") ;; [0-9]*-before-update|[0-9]*-before-update-cad) docker image rm "$image:$_t" >/dev/null 2>&1 || true ;; esac
  done
}
free_kb() { df -Pk "$1" 2>/dev/null | awk 'NR==2 {print $4}'; }
disk_of() { df -Pk "$1" 2>/dev/null | awk 'NR==2 {print $1}'; }
