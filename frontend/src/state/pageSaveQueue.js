// SPDX-License-Identifier: AGPL-3.0-or-later
// state/pageSaveQueue.js
// Which page config is the LATEST one, and is a write of it still waiting (T2494).
//
// usePageEditor writes a page in two ways: settings wait 600 ms and go as one request, a
// drag/resize and structural changes go at once. Both send the WHOLE page. The two did not know
// of each other: a resize was saved, and then Publish flushed the last SETTING change again --
// the page as it was before the resize. The widget went back to its old size in the draft and
// Live, without a message. A setting timer still running did the same a moment after the resize.
//
// So there is one rule here: whatever is sent last is the latest page, and an older one that was
// still waiting is dropped, never sent after it.
//
// And one write at a time: each write names the revision it is based on, and the server answers with
// the next one. Two quick changes used to overlap -- the second named the revision of BEFORE the
// first, so the server refused it (409) and the user read "Page not saved" about their own click.

export function createPageSaveQueue(delay = 600) {
  let latest = null;
  let timer = null;
  let running = null;   // the write on its way
  let waiting = null;   // { cfg, write, promise }: goes when `running` has ended, only the newest page
  const cancel = () => { if (timer) clearTimeout(timer); timer = null; };
  const start = (cfg, write) => {
    const p = write(cfg);
    running = p;
    const done = () => { if (running === p) running = null; };
    p.then(done, done);
    return p;
  };
  return {
    latest: () => latest,
    /** Write `cfg` now, or right after the write on its way; it replaces anything that was waiting. */
    save(cfg, write) {
      cancel();
      latest = cfg;
      if (waiting) { waiting.cfg = cfg; waiting.write = write; return waiting.promise; }
      if (!running) return start(cfg, write);
      const w = { cfg, write };
      const go = () => {
        // after drop() the queue belongs to another page: the old page's last change still goes, on its own
        if (waiting !== w) return w.write(w.cfg);
        waiting = null;
        return start(w.cfg, w.write);
      };
      w.promise = running.then(go, go);
      waiting = w;
      return w.promise;
    },
    /** Send `cfg` after `delay` ms without another change. */
    later(cfg, send) {
      cancel();
      latest = cfg;
      timer = setTimeout(() => { timer = null; send(latest); }, delay);
    },
    /** Send what is waiting NOW, or wait for the write on its way. Nothing pending: nothing sent. */
    async flush(send) {
      if (timer) { cancel(); await send(latest); } else if (waiting) await waiting.promise; else if (running) await running;
    },
    /** Forget everything (the editor moved to another page). */
    drop() { cancel(); latest = null; running = null; waiting = null; },
  };
}
