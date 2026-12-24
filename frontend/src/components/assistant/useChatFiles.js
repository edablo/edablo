// SPDX-License-Identifier: AGPL-3.0-or-later
// components/assistant/useChatFiles.js -- T2578: the files a person attaches to the next
// message (paperclip, Ctrl+V, drop). Each goes up at once; `send` takes the stored names.
// Nothing is in a record until a card is applied.
import { useCallback, useEffect, useRef, useState } from 'react';
import { uploadChatFile } from '../../api/assistant';
import { refusalText } from './assistantState';

export const MAX_CHAT_FILES = 10;   // mirrors MAX_PER_MESSAGE in backend/ai_chat_files.py

export default function useChatFiles() {
  const [files, setFiles] = useState([]);
  const seq = useRef(0);
  const running = useRef(new Map());   // key -> AbortController, also of files still waiting their turn
  useEffect(() => { const all = running.current; return () => all.forEach(c => c.abort()); }, []);

  const patch = (key, p) => setFiles(fs => fs.map(f => (f.key === key ? { ...f, ...p } : f)));

  const add = useCallback(async (picked) => {
    const batch = picked.map(file => ({ file, key: ++seq.current, ctrl: new AbortController() }));
    batch.forEach(b => running.current.set(b.key, b.ctrl));
    setFiles(fs => [...fs, ...batch.map(b => ({ key: b.key, label: b.file.name, uploading: true, pct: 0 }))]);
    for (const { file, key, ctrl } of batch) {   // one after another: a file can be hundreds of MB
      if (ctrl.signal.aborted) { running.current.delete(key); continue; }
      try {
        const up = await uploadChatFile(file, {
          signal: ctrl.signal,
          onProgress: (l, total) => total && patch(key, { pct: Math.floor((l / total) * 100) }),
        });
        patch(key, { uploading: false, name: up.name, label: up.visible_name });
      } catch (e) {
        if (e?.name !== 'AbortError') patch(key, { uploading: false, error: refusalText(e) });
      } finally {
        running.current.delete(key);
      }
    }
  }, []);

  const remove = useCallback((key) => {
    running.current.get(key)?.abort();
    setFiles(fs => fs.filter(f => f.key !== key));
  }, []);
  const clear = useCallback(() => { running.current.forEach(c => c.abort()); setFiles([]); }, []);

  return { files, add, remove, clear, uploading: files.some(f => f.uploading), ready: files.filter(f => f.name) };
}
