// SPDX-License-Identifier: AGPL-3.0-or-later
// components/AttachmentSourceModal.jsx
// Source picker for adding attachments: local files, drag & drop, clipboard
// paste (Ctrl+V), or a remote URL. Opened from attachment fields instead of
// firing the native file picker directly, so paste / drop / URL are first-class
// options rather than hidden behind the OS file dialog.
//
// Hands File[] to onFiles and a URL string to onUrl; the parent owns the actual
// upload (cap logic, endpoints, list append). T1959: the parent returns (or
// resolves to) { ok } -- ok means EVERY file of the batch went in, and then this
// dialog closes itself, so the user sees the field (where the parent lights up
// the new thumbnails) instead of an unchanged dialog. Not ok -> it stays open
// and shows the parent's error, which names the file that did not go in.
//
// Props:
//   onClose    {fn}
//   onFiles    {fn(File[]) -> {ok}|Promise<{ok}>}   local / drop / paste
//   onUrl      {fn(string) -> {ok}|Promise<{ok}>}   remote URL
//   uploading  {bool}         parent upload in progress
//   progress   {string|null}  T2322: e.g. "42% · 140 of 330 MB" while a file is sent
//   error      {string|null}  parent upload error
//   accept     {string}       optional accept filter for the native picker
import { useRef, useEffect, useState } from 'react';
import portal from '../utils/portal';
import { X, UploadCloud, Link2, Loader2 } from 'lucide-react';
import { ACCENT } from '../constants';
import { clipboardFilesWithTimestamp } from '../utils/clipboardFiles.js';
import useEscapeKey from '../hooks/useEscapeKey';

export default function AttachmentSourceModal({ onClose, onFiles, onUrl, uploading = false, progress = null, error = null, accept }) {
  const dropRef = useRef(null);
  const fileRef = useRef(null);
  const [dragOver, setDragOver] = useState(false);
  const [url, setUrl] = useState('');

  useEscapeKey(onClose);

  // One batch at a time: a second drop while the first is still going would
  // race the parent's append and the close decision.
  async function hand(fn, arg) {
    if (uploading) return;
    const res = await fn(arg);
    if (res && res.ok) onClose();
  }

  // Focus the drop/paste zone on open so Ctrl+V works without an extra click.
  useEffect(() => { dropRef.current?.focus(); }, []);

  function handlePaste(e) {
    const picked = clipboardFilesWithTimestamp(e.clipboardData);
    if (!picked.length) return;
    e.preventDefault();
    hand(onFiles, picked);
  }
  function handleDrop(e) {
    e.preventDefault();
    setDragOver(false);
    if (e.dataTransfer.files && e.dataTransfer.files.length) hand(onFiles, Array.from(e.dataTransfer.files));
  }
  function submitUrl() {
    const u = url.trim();
    if (!u) return;
    hand(onUrl, u);   // the URL stays in the box on failure so it can be fixed
  }

  return portal(
    <div onClick={onClose}
      style={{ position:'fixed', inset:0, zIndex:1000, background:'var(--backdrop)',
               display:'flex', alignItems:'center', justifyContent:'center', padding:16 }}>
      <div onClick={e=>e.stopPropagation()}
        style={{ width:'min(460px,100%)', background:'var(--popover)', borderRadius:'calc(16px * var(--radius-factor, 1))',
                 boxShadow:'var(--shadow-modal)', overflow:'hidden',
                 display:'flex', flexDirection:'column' }}>
        {/* header */}
        <div style={{ display:'flex', alignItems:'center', justifyContent:'space-between',
                      padding:'12px 16px', borderBottom:'1px solid var(--line)' }}>
          <span className="text-sm" style={{ fontWeight:600, color:'var(--fg-2)' }}>Add attachment</span>
          <button onClick={onClose} style={{ background:'none', border:'none', cursor:'pointer',
                     color:'var(--fg-faint)', padding:4, lineHeight:0 }}><X size={16}/></button>
        </div>

        {/* body */}
        <div style={{ padding:16, display:'flex', flexDirection:'column', gap:14 }}>
          {/* drop / paste / browse zone */}
          <div ref={dropRef} tabIndex={0}
            onPaste={handlePaste}
            onClick={() => { if (!uploading) fileRef.current?.click(); }}
            onDragOver={e=>{ e.preventDefault(); setDragOver(true); }}
            onDragLeave={e=>{ if(!e.currentTarget.contains(e.relatedTarget)) setDragOver(false); }}
            onDrop={handleDrop}
            style={{ border:'2px dashed ' + (dragOver ? ACCENT : 'var(--line-2)'), borderRadius:'calc(8px * var(--radius-factor, 1))',
                     background: dragOver ? 'rgba(244,124,32,0.06)' : 'var(--surface-2)',
                     padding:'28px 16px', textAlign:'center', cursor: uploading ? 'progress' : 'pointer', outline:'none',
                     transition:'border-color .12s, background .12s' }}>
            {uploading ? (
              <>
                <Loader2 size={28} color={ACCENT} className="animate-spin" style={{ marginBottom:8 }}/>
                <div className="text-sm" style={{ color:'var(--fg-2)', fontWeight:500 }}>Uploading...</div>
                {progress && <div className="text-2xs" style={{ color:'var(--fg-faint)', marginTop:4, fontVariantNumeric:'tabular-nums' }}>{progress}</div>}
              </>
            ) : (
              <>
                <UploadCloud size={28} color={ACCENT} style={{ marginBottom:8 }}/>
                <div className="text-sm" style={{ color:'var(--fg-2)', fontWeight:500 }}>
                  Drop files, paste (Ctrl+V), or click to browse
                </div>
                <div className="text-2xs" style={{ color:'var(--fg-faint)', marginTop:4 }}>
                  Pasted screenshots are named with a timestamp
                </div>
              </>
            )}
          </div>
          <input ref={fileRef} type="file" multiple accept={accept} style={{ display:'none' }}
            onChange={e=>{ if(e.target.files && e.target.files.length){ const picked=Array.from(e.target.files); e.target.value=''; hand(onFiles, picked); } }}/>

          {/* URL */}
          <div>
            <div className="text-2xs" style={{ color:'var(--fg-faint)', marginBottom:4, display:'flex', alignItems:'center', gap:4 }}>
              <Link2 size={12}/> Add from URL
            </div>
            <div style={{ display:'flex', gap:6 }}>
              <input type="url" value={url} placeholder="https://..."
                onChange={e=>setUrl(e.target.value)}
                onKeyDown={e=>{ if(e.key === 'Enter') submitUrl(); }}
                className="text-xs" style={{ flex:1, minWidth:0, padding:'6px 8px', borderRadius:'calc(8px * var(--radius-factor, 1))',
                         border:'1px solid var(--line-2)', outline:'none' }}/>
              <button onClick={submitUrl} disabled={!url.trim() || uploading}
                className="text-xs" style={{ fontWeight:500, padding:'6px 14px', borderRadius:'calc(8px * var(--radius-factor, 1))', border:'none',
                         cursor:(!url.trim() || uploading) ? 'not-allowed' : 'pointer',
                         background:(!url.trim() || uploading) ? 'var(--line)' : ACCENT,
                         color:(!url.trim() || uploading) ? 'var(--fg-faint)' : 'var(--accent-fg)' }}>Add</button>
            </div>
          </div>

          {/* status -- the spinner lives in the drop zone above */}
          {error && !uploading && (
            <div className="text-xs" style={{ color:'#b91c1c', whiteSpace:'pre-line' }}>{error}</div>
          )}
        </div>
      </div>
    </div>,
    document.body
  );
}
