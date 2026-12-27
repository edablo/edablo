#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# Creates .env from .env.example, generates the secrets and asks the one question that
# shapes the installation: one company or many. Never touches an existing .env.
#
#   ./init-env.sh                    asks (Enter = one company)
#   EDABLO_MODE=multi ./init-env.sh  does not ask; also: EDABLO_MODE=single
#   ./init-env.sh < /dev/null        does not ask either: one company
set -eu
cd "$(dirname "$0")"
[ -e .env ] && { echo ".env already exists - nothing changed."; exit 1; }
command -v openssl >/dev/null || { echo "openssl is required."; exit 1; }

mode="${EDABLO_MODE:-}"
case "$mode" in
  single|multi) ;;
  "")
    mode=single
    if [ -t 0 ]; then
      echo "One company or many?"
      echo "  1) One company (default): everybody who opens the address works in the same workspace."
      echo "  2) Many companies of your own group: an operator's panel where you add companies,"
      echo "     each with its own workspace at <name>.<your domain>."
      echo "     Licence: AGPL-3.0. Share the source of a modified version with its users (README)."
      printf "Choose 1 or 2 [1]: "
      read -r answer || answer=""
      case "$answer" in
        2|multi|many) mode=multi ;;
        ""|1|single|one) mode=single ;;
        *) echo "Not understood: \"$answer\". Nothing was created."; exit 1 ;;
      esac
    fi ;;
  *) echo "EDABLO_MODE must be single or multi, not \"$mode\". Nothing was created."; exit 1 ;;
esac

umask 077
hex() { openssl rand -hex "$1"; }
# The secrets travel in the environment of awk, never on its command line: a command line
# is readable by every user of the server (ps) while it runs.
PG_PASS=$(hex 24) BASEROW_ADMIN_PASS=$(hex 24) FILE_TOKEN_KEY=$(hex 32) \
BASEROW_TOKEN_KEY=$(openssl rand -base64 32 | tr '+/' '-_') EDABLO_MODE=$mode \
awk 'BEGIN { split("PG_PASS BASEROW_ADMIN_PASS BASEROW_TOKEN_KEY FILE_TOKEN_KEY EDABLO_MODE", k, " ") }
  { for (i in k) if (index($0, k[i] "=") == 1) { $0 = k[i] "=" ENVIRON[k[i]]; break } print }' \
  .env.example > .env
for k in PG_PASS BASEROW_ADMIN_PASS BASEROW_TOKEN_KEY FILE_TOKEN_KEY; do
  grep -q "^$k=..........*" .env || { rm -f .env; echo "Could not generate $k (openssl). Nothing was created."; exit 1; }
done
# As this user has to type it: Docker belongs to root (T2656).
D=docker; [ "$(id -u)" = 0 ] || docker info >/dev/null 2>&1 || D="sudo docker"
if [ "$mode" = multi ]; then
  echo "Created .env for MANY companies. Now set in it:"
  echo "  EDABLO_ADMIN_EMAIL, EDABLO_ADMIN_PASSWORD   who signs in to the operator's panel"
  echo "  EDABLO_PUBLIC_URL                           the address of the operator's panel"
  echo "  EDABLO_DOMAIN                               companies live at <name>.<this domain>"
  echo "then run: $D compose up -d"
else
  echo "Created .env for ONE company. Now set EDABLO_ADMIN_EMAIL, EDABLO_ADMIN_PASSWORD and"
  echo "EDABLO_PUBLIC_URL in it, then run: $D compose up -d"
fi
