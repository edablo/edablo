// SPDX-License-Identifier: AGPL-3.0-or-later
// components/templates/useTemplateJob.js — T2593: follow work the server does in the
// background (adding a template, moving sample dates). Closing the window does not stop
// it; a window opened again finds it running and goes on showing it.
import { useCallback, useEffect, useRef, useState } from 'react';
import { getTemplateStatus } from '../../api/system';
import { followJob } from './templateGalleryModel';

const sleep = (ms) => new Promise(r => { setTimeout(r, ms); });

/** {job, follow}: `job` = {progress} while something runs, else null. follow(start)
 *  starts the work and resolves with its end; null = this window was closed first. */
export default function useTemplateJob({ attach = false, onAttachedEnd } = {}) {
  const [job, setJob] = useState(null);
  const alive = useRef(true);
  const attachedEnd = useRef(onAttachedEnd);
  useEffect(() => { attachedEnd.current = onAttachedEnd; });

  const watch = useCallback(async (jobId) => {
    setJob({ progress: null });
    try {
      return await followJob({ ask: getTemplateStatus, jobId, sleep, alive: () => alive.current,
        onProgress: (progress) => { if (alive.current) setJob({ progress }); } });
    } finally {
      if (alive.current) setJob(null);
    }
  }, []);

  useEffect(() => {
    alive.current = true;
    if (attach) {
      getTemplateStatus().then(async (s) => {
        if (!s?.running || !alive.current) return;
        const last = await watch(s.jobId || null);
        if (last && alive.current) attachedEnd.current?.(last);
      }).catch(() => { /* no answer: nothing to show, the gallery itself reports an error */ });
    }
    return () => { alive.current = false; };
  }, [attach, watch]);

  const follow = useCallback(async (start) => watch((await start()).jobId), [watch]);
  return { job, follow };
}
