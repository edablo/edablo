// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/updateCommand.js (T2711) -- the line that updates a one-file installation. The same
// text as in selfhosted/easy/update.sh; backend/scripts/test_selfhosted_easy_update.py
// compares them.
export const ONE_FILE_UPDATE = String.raw`$(command -v sudo) sh -c 's=$(docker run --rm --pull always --entrypoint cat ghcr.io/edablo/edablo:stable /app/selfhosted/env-read.sh /app/selfhosted/easy/update.sh) && sh -c "$s" update.sh "$@"' update.sh`;
