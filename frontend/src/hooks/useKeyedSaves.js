// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/useKeyedSaves.js -- T2514 (R3-14-02)
// Delayed saves, one timer per KEY (a cell), not one per table. With a single timer a
// second cell changed inside the delay cancelled the save of the first one, while the
// screen kept showing it as changed.
import { useEffect, useState } from 'react';

/** schedule(key, save): runs `save` after `ms`; the same key again replaces it.
 *  flush(): runs everything that still waits, now. */
export function createKeyedSaves(ms) {
  const waiting = new Map();   // key -> { timer, save }
  const run = (key) => {
    const w = waiting.get(key);
    if (!w) return;
    clearTimeout(w.timer);
    waiting.delete(key);
    w.save();
  };
  return {
    schedule(key, save) {
      clearTimeout(waiting.get(key)?.timer);
      waiting.set(key, { save, timer: setTimeout(() => run(key), ms) });
    },
    flush() { for (const key of [...waiting.keys()]) run(key); },
  };
}

/** The same for a component: what still waits is saved when it unmounts. */
export default function useKeyedSaves(ms) {
  const [saves] = useState(() => createKeyedSaves(ms));
  useEffect(() => () => saves.flush(), [saves]);
  return saves;
}
