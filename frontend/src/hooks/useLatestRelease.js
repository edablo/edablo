// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/useLatestRelease.js (T2343, shared since T2517) -- {latest, one_file} for a newer
// release this installation could move to, or null. One answer for the bar at the top
// and for Settings > About, which said "Up to date" under that very bar.
//
// The server decides (GET /api/version, `update`; the check is backend/update_check.py).
// Asked only for the people the server answers: owner or developer of the
// installation's admin company, not while previewing a role.
import { useEffect, useState } from 'react';
import { apiGet } from '../api/client';
import { isInstallationAdmin } from '../config/systemSections';

const EVERY_MS = 6 * 60 * 60 * 1000;

export default function useLatestRelease(user) {
  const [latest, setLatest] = useState(null);
  const audience = isInstallationAdmin(user)   // T2358: with many companies, the operator only
    && (user?.real_role === 'owner' || !!user?.developer)
    && !user?.view_as?.length;

  useEffect(() => {
    if (!audience) return undefined;
    let alive = true;
    const ask = () => apiGet('/api/version', { noOfflineReport: true })
      .then((r) => { if (alive) setLatest(r?.update?.latest ? r.update : null); })
      .catch(() => {});
    ask();
    const timer = setInterval(ask, EVERY_MS);
    return () => { alive = false; clearInterval(timer); };
  }, [audience]);

  return audience ? latest : null;
}
