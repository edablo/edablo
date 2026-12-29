// SPDX-License-Identifier: AGPL-3.0-or-later
// T2705: the two size limit inputs of a file field, and the server's ceiling per
// file which the editor names. Unknown ceiling = the hint does not name it; the
// server still holds it.
import { useEffect, useState } from 'react';
import { apiFetch } from '../../api/client';

export default function useFileSizeCfg(type) {
  const [maxFileMbCfg,  setMaxFileMbCfg]  = useState('');
  const [maxTotalMbCfg, setMaxTotalMbCfg] = useState('');
  const [maxUploadMb,   setMaxUploadMb]   = useState(null);
  useEffect(() => {
    if (type !== 'file' || maxUploadMb) return;
    apiFetch('/api/upload-limits').then(r => (r.ok ? r.json() : null))
      .then(d => { if (d?.maxUploadMb) setMaxUploadMb(d.maxUploadMb); }).catch(() => {});
  }, [type, maxUploadMb]);
  return { maxFileMbCfg, setMaxFileMbCfg, maxTotalMbCfg, setMaxTotalMbCfg, maxUploadMb };
}
