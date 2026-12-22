# SPDX-License-Identifier: AGPL-3.0-or-later
# Reads one value from a .env file the way docker compose reads it. Not run on its own:
# backup.sh, restore.sh and routes.sh load it with  . ./env-read.sh
#
#   env_get NAME [FILE]     prints the value (FILE defaults to .env)
#                           exit 0 found, 1 not in the file, 2 found but not readable
#   one_at_a_time           stops when another backup.sh or restore.sh works here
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
