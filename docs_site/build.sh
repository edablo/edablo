#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Builds the documentation website and the PDF. One command, nothing is published.
#   docs_site/build.sh            -> docs_site/_out/site/ and docs_site/_out/edablo-manual.pdf
#   DOCS_FILMS_PREVIEW=1 docs_site/build.sh   the private preview: films without a YouTube id say "coming soon"
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
venv="$here/.venv"
# Reinstall only when the pinned list changes.
if ! cmp -s "$here/requirements.txt" "$venv/requirements.txt"; then
  rm -rf "$venv"
  python3 -m venv "$venv"
  "$venv/bin/pip" install --quiet --disable-pip-version-check --require-hashes --no-deps -r "$here/requirements.txt"
  cp "$here/requirements.txt" "$venv/requirements.txt"
fi
exec "$venv/bin/python" "$here/build.py" "$@"
