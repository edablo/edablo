// SPDX-License-Identifier: AGPL-3.0-or-later
// state/afterBoot.js -- T2525: how long a background request that is not part of the
// page waits after mounting. The first screen needs /me, the menu and the page config;
// the AI proposal and assistant-status reads used to leave in the same instant and share
// the one server process with them.
export const AFTER_BOOT_MS = 1500;
