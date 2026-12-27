#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# Was the edablo image on this server built by the release workflow of the public repository?
#
#   sudo docker compose pull && ./verify.sh && sudo docker compose up -d
#
# Checks the image that .env names (EDABLO_IMAGE, EDABLO_VERSION), and the converter of large
# models when it is on this server. Nothing out of these images is run. Exit 0: every signature
# is valid. Anything else: exit 1, and `&&` above does not start it.
#
# The check is done by cosign: the one on this server (3 or newer), otherwise cosign's own Docker
# image, by its digest. Nothing is installed. It needs the internet, and no account.
set -eu
cd "$(dirname "$0")"
[ -f .env ] || { echo "No .env here: run this inside the installation folder." >&2; exit 1; }
# shellcheck disable=SC1091
. ./env-read.sh
with_docker "$PWD/verify.sh"
stop() { echo "ERROR: $*" >&2; exit 1; }

# The same three values as in site/install.sh.
SIGNED_IMAGE=ghcr.io/edablo/edablo
SIGNED_BY='^https://github\.com/edablo/edablo/\.github/workflows/release-image\.yml@refs/tags/v'
COSIGN_IMAGE=ghcr.io/sigstore/cosign/cosign:v3.1.7@sha256:14c59b6bf8c81a92558aef3628978860e0ca4997797cff8d1bb363d61266134d

image=$(env_get EDABLO_IMAGE) || image=$SIGNED_IMAGE
version=$(env_get EDABLO_VERSION) || version=
version=${version:-stable}
[ "$image" = "$SIGNED_IMAGE" ] || stop "only $SIGNED_IMAGE is signed by edablo, and .env names $image."

major=0
if command -v cosign >/dev/null; then
  major=$(cosign version 2>&1 | sed -n 's/^GitVersion: *v\{0,1\}\([0-9][0-9]*\)\..*/\1/p')
fi
if [ "${major:-0}" -ge 3 ]; then cosign=cosign; else cosign="docker run --rm $COSIGN_IMAGE"; fi

# verify REFERENCE VERSION
verify() {
  digest=$(docker image inspect --format '{{range .RepoDigests}}{{println .}}{{end}}' "$1" \
    | awk -v name="$image@" 'index($0, name) == 1 { print substr($0, length(name) + 1); exit }')
  # A reference with a digest is that image; the first one in the list may be another name of it.
  case "$1" in *@*) digest=${1#*@} ;; esac
  [ -n "$digest" ] || stop "$1 was not downloaded from the registry, so it has no signature to check."
  # A version number must have been built from the tag of exactly that version.
  by=$SIGNED_BY
  case "$2" in [0-9]*.*) by="$by$(printf '%s' "$2" | sed 's/[.+]/\\&/g')\$" ;; esac
  # shellcheck disable=SC2086
  if why=$($cosign verify-attestation --type slsaprovenance1 --certificate-identity-regexp "$by" \
      --certificate-oidc-issuer https://token.actions.githubusercontent.com "$image@$digest" 2>&1 >/dev/null); then
    echo "Signature valid: $1"
    echo "                 $digest"
    return 0
  fi
  printf '%s\n' "$why" | tail -n 5 >&2
  stop "the signature of $1 could not be confirmed. Do not start it.
    What cosign says is above. Versions up to 1.1.0 have no signature."
}

docker image inspect "$image:$version" >/dev/null 2>&1 \
  || stop "$image:$version is not on this server yet: $D compose pull"
verify "$image:$version" "${version%%@*}"
cad=$(env_get EDABLO_CAD_IMAGE) || cad=
cad=${cad:-$image:${version%%@*}-cad}
if docker image inspect "$cad" >/dev/null 2>&1; then verify "$cad" "${version%%@*}"; fi
