// SPDX-License-Identifier: AGPL-3.0-or-later
// frontend/src/help/helpStore.js -- T2647: the help texts (90 kB) are read by whoever sets a
// page up, and rode in the first load of everybody. HelpText asks here; the texts come
// on the first ask (at once when a module that imports the registry itself is here already).
import { useEffect, useSyncExternalStore } from 'react';

let help = null, asked = null;
const listeners = new Set();

function setHelp(entries) { help = entries; listeners.forEach(fn => fn()); }

export function loadHelp() {
  if (!help && !asked) asked = import('./registry').then(m => setHelp(m.HELP)).catch(() => { asked = null; });
  return asked;
}

/** All entries, or null while they are on their way. */
export function useHelp() {
  const entries = useSyncExternalStore((fn) => { listeners.add(fn); return () => listeners.delete(fn); }, () => help);
  useEffect(() => { loadHelp(); }, []);
  return entries;
}
