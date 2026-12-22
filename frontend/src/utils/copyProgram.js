// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/copyProgram.js -- T2436: the Windows program of the daily copy, filled in for one
// company. The token in it can only fetch copies, which open with the owner's key alone.
import source from '../assets/edablo-copy.cmd?raw';

/** The text of the .cmd file. Refuses values that could change the script. */
export function programText({ server, company, token, hour }, template = source) {
  if (!/^https?:\/\/[A-Za-z0-9.:-]+$/.test(server) || !/^[A-Za-z0-9_-]+$/.test(company)
    || !/^[A-Za-z0-9_-]+$/.test(token) || !Number.isInteger(hour)) throw new Error('bad value');
  return template.replace('__SERVER__', server).replace('__COMPANY__', company).replace('__TOKEN__', token)
    .replace('__HOUR__', String(hour)).replace(/\r?\n/g, '\r\n');       // cmd.exe needs CRLF
}
