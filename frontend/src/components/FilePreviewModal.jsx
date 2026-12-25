// SPDX-License-Identifier: AGPL-3.0-or-later
// components/FilePreviewModal.jsx
// Lightbox preview for a single file with navigation.
// All file access goes through /api/file proxy (handles Baserow auth).
// image  -> <img src={proxyUrl}> with onError fallback
// pdf    -> "Open PDF" button (inline proxy URL in new tab)
// video  -> <video controls>
// audio  -> <audio controls>
// other  -> "Download" button (attachment proxy URL)
// Props: files {Array}, initialIndex {number}, onClose {fn}

import { useEffect, useState, useRef, useCallback } from 'react';
import { ACCENT } from '../constants';
import { ChevronLeft, ChevronRight, Download, X, File, FileText, ZoomIn, ZoomOut, RotateCcw, Search, ArrowUp, ArrowDown } from 'lucide-react';
import useEscapeKey from '../hooks/useEscapeKey';
import PdfViewer from './LazyPdfViewer.jsx';   // T1448: pdfjs loads when a PDF is opened, not on every page
import LazyCadViewer from '../widgets/CadViewer/LazyCadViewer.jsx';
import { useAttachmentThumb, officePreviewUrl, isPreviewOff, fileTokenQS } from '../utils/attachmentThumb.js';
import { readTextHead, TEXT_HEAD_BYTES } from '../utils/readTextHead';
import { attachPinch } from '../utils/pinchZoom.js';   // T1337
import { isDrawingType, isPictureFile } from '../utils/pictureFile';   // T2536

const TEXT_EXTS = ['txt','log','md','csv','json','xml','yaml','yml','ini','env',
  'js','jsx','ts','tsx','py','sh','bash','sql','html','htm','css','conf','config'];

const mimeIsText = mime => {
  if (!mime) return false;
  if (mime.startsWith('text/')) return true;
  if (mime === 'application/json') return true;
  if (mime === 'application/xml') return true;
  if (mime === 'application/x-yaml') return true;
  return false;
};

const extIsText = name => {
  if (!name) return false;
  const ext = name.split('.').pop().toLowerCase();
  return TEXT_EXTS.includes(ext);
};

// CAD formats with an in-panel viewer (T116). DXF (2D) via DxfView; everything else
// (3D) via StepView: STEP/STP through occt-import-js (WASM worker); STL/OBJ/PLY/FBX/
// 3MF/DAE/GLTF/GLB (T116-S12/S13) through three's own loaders on the main thread.
// LazyCadViewer dispatches by extension.
const CAD_EXTS = ['dxf', 'step', 'stp', 'stl', 'obj', 'ply', 'fbx', '3mf', 'dae', 'gltf', 'glb'];

// Office documents (T163): previewed as their server-converted PDF via <iframe>,
// exactly like a native PDF. visible_name carries the real extension.
const OFFICE_EXTS = ['docx','doc','xlsx','xlsm','xls','pptx','ppt','odt','ods','odp','rtf'];
const extIsOffice = name => {
  if (!name) return false;
  return OFFICE_EXTS.includes(name.split('.').pop().toLowerCase());
};

// Reactive filmstrip thumbnail (T116-S7): a STEP thumbnail is client-captured on
// first preview, so its cell/strip <img> reloads once the capture lands instead of
// staying on the fallback until a manual refresh. Images pass a stable src in.
function StripThumbImg({ file, imageSrc, fname, ext }) {
  const stepThumb = useAttachmentThumb(file);
  const thumb = imageSrc || stepThumb;
  return thumb
    ? <img key={thumb} src={thumb} alt={fname} loading="lazy" decoding="async" style={{ width:'100%', height:'auto', maxHeight:200, objectFit:'contain', display:'block' }} onError={e => { e.currentTarget.style.display='none'; }} />
    : <div style={{ width:'100%', height:76, display:'flex', flexDirection:'column', alignItems:'center', justifyContent:'center', gap:2 }}>
        <File size={22} style={{ color:'#6b7280' }}/>
        {ext && <span className="text-2xs" style={{ fontWeight:700, color:'#9ca3af' }}>{ext}</span>}
      </div>;
}
const extIsCad = name => {
  if (!name) return false;
  return CAD_EXTS.includes(name.split('.').pop().toLowerCase());
};

const MIME_CAT = (mime, name) => {
  if (!mime && !name) return 'other';
  if (mime && mime.startsWith('image/') && !isDrawingType(mime, name)) return 'image';
  if (mime === 'image/vnd.dxf') return 'cad';   // T2536: also without .dxf in the name
  if (mime === 'application/pdf') return 'pdf';
  if ((name || '').toLowerCase().endsWith('.pdf')) return 'pdf';
  if (extIsCad(name)) return 'cad';
  if (extIsOffice(name)) return 'office';
  if (mime && mime.startsWith('video/')) return 'video';
  if (mime && mime.startsWith('audio/')) return 'audio';
  if (mimeIsText(mime) || extIsText(name)) return 'text';
  return 'other';
};

// Build proxy URL — all file access routed through backend
const proxyUrl = (file, inline = false, thumb = false) => {
  const params = new URLSearchParams({
    name: file.name,
    filename: file.visible_name || file.name,
  });
  if (file.mime_type) params.set('mime_type', file.mime_type);
  if (inline) params.set('inline', 'true');
  if (thumb) params.set('thumb', 'true');
  return `/api/file?${params}${fileTokenQS(file)}`;   // T137; T2615: the newest link
};

// Open/download via proxy in new tab (works cross-origin, handles auth)
const openProxy = (file, inline = false) =>
  window.open(proxyUrl(file, inline), '_blank', 'noopener,noreferrer');

function TextPreview({ file }) {
  const [text, setText] = useState(null);
  const [cut, setCut] = useState(false);
  const [error, setError] = useState(null);
  const [findOpen, setFindOpen] = useState(false);
  const [query, setQuery] = useState('');
  const [matchCount, setMatchCount] = useState(0);
  const [activeMatch, setActiveMatch] = useState(0);
  const preRef = useRef(null);
  const findInputRef = useRef(null);
  const marksRef = useRef([]);
  const url = proxyUrl(file, true);

  useEffect(() => {
    setText(null); setCut(false); setError(null); setQuery(''); setFindOpen(false);
    const ctrl = new AbortController();   // T2514: a slow earlier file must not replace this one
    readTextHead(url, { signal: ctrl.signal })
      .then(r => { if (!ctrl.signal.aborted) { setText(r.text); setCut(r.cut); } })
      .catch(e => { if (!ctrl.signal.aborted) setError(e.message); });
    return () => ctrl.abort();
  }, [url]);

  const isJson = (file.mime_type === 'application/json') ||
    (file.visible_name || file.name || '').toLowerCase().endsWith('.json');

  let display = text;
  if (text !== null && isJson && !cut) {
    try { display = JSON.stringify(JSON.parse(text), null, 2); } catch {}
  }

  // Highlight: wrap every case-insensitive hit in <mark class="txthl"> via a
  // TreeWalker over the <pre> text nodes (same DOM technique as the cell popup),
  // then collect the marks into marksRef for navigation. Cleared and rebuilt on
  // each query change; requires >=2 chars to avoid churn on single letters.
  useEffect(() => {
    const el = preRef.current;
    if (!el) return;
    el.querySelectorAll('mark.txthl').forEach(m => { m.replaceWith(...m.childNodes); });
    el.normalize();
    marksRef.current = [];
    if (!query || query.length < 2) { setMatchCount(0); setActiveMatch(0); return; }
    const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    const nodes = []; let n;
    while ((n = walker.nextNode())) nodes.push(n);
    const marks = [];
    const lc = query.toLowerCase();
    nodes.forEach(tn => {
      const txt = tn.textContent; const lcTxt = txt.toLowerCase();
      if (lcTxt.indexOf(lc) === -1) return;
      let pos = 0; const frag = document.createDocumentFragment();
      while (true) {
        const at = lcTxt.indexOf(lc, pos);
        if (at === -1) { frag.appendChild(document.createTextNode(txt.slice(pos))); break; }
        if (at > pos) frag.appendChild(document.createTextNode(txt.slice(pos, at)));
        const mark = document.createElement('mark');
        mark.className = 'txthl';
        mark.textContent = txt.slice(at, at + query.length);
        frag.appendChild(mark); marks.push(mark); pos = at + query.length;
      }
      tn.parentNode?.replaceChild(frag, tn);
    });
    marksRef.current = marks;
    setMatchCount(marks.length);
    setActiveMatch(0);
  }, [query, display]);

  // Move the .active class and scroll the current hit into view. Copied pattern
  // from PdfViewer's match navigation (marksRef + activeMatch + scrollIntoView).
  useEffect(() => {
    const marks = marksRef.current;
    marks.forEach((m, i) => m.classList.toggle('active', i === activeMatch));
    const cur = marks[activeMatch];
    if (cur) cur.scrollIntoView({ block: 'center', behavior: 'smooth' });
  }, [activeMatch, matchCount]);

  const nextMatch = () => { if (matchCount) setActiveMatch(i => (i + 1) % matchCount); };
  const prevMatch = () => { if (matchCount) setActiveMatch(i => (i - 1 + matchCount) % matchCount); };

  // Ctrl/Cmd+F opens the bar. It stays a raw shortcut: it OPENS a layer and has no
  // stack semantics.
  useEffect(() => {
    const onKey = e => {
      if ((e.ctrlKey || e.metaKey) && (e.key === 'f' || e.key === 'F')) {
        e.preventDefault(); e.stopPropagation();
        setFindOpen(true);
        setTimeout(() => findInputRef.current?.focus(), 0);
      }
    };
    window.addEventListener('keydown', onKey, true);
    return () => window.removeEventListener('keydown', onKey, true);
  }, [findOpen]);

  // T1345: Escape closes the find bar, then (a second press) the modal. This used to
  // be a window-CAPTURE listener with stopPropagation -- which did win, but by muting
  // the whole chain rather than by being topmost, so it also silenced anything else
  // that legitimately listens on document. The stack expresses the same precedence
  // without the collateral: the modal registers its handler at mount, this one
  // registers when the bar opens, and the later registrant is the one that fires.
  useEscapeKey(() => { setFindOpen(false); setQuery(''); }, findOpen);

  if (error) return (
    <div style={{ display:'flex', flexDirection:'column', alignItems:'center',
                  justifyContent:'center', gap:12, height:'100%' }}>
      <FileText size={48} strokeWidth={1.2} style={{ color:'#6b7280' }}/>
      <p className="text-sm" style={{ color:'#ef4444' }}>Could not load file: {error}</p>
    </div>
  );

  if (text === null) return (
    <div style={{ display:'flex', alignItems:'center', justifyContent:'center',
                  height:'100%' }}>
      <p className="text-sm" style={{ color:'#9ca3af' }}>Loading…</p>
    </div>
  );

  const fbtn = { display:'inline-flex', alignItems:'center', justifyContent:'center',
                 width:26, height:26, border:'none', background:'transparent',
                 color:'#e5e7eb', borderRadius:'calc(8px * var(--radius-factor, 1))', cursor:'pointer' };

  return (
    <div style={{ width:'100%', height:'100%', overflow:'hidden',
                  display:'flex', flexDirection:'column', position:'relative' }}>
      <style>{`
        mark.txthl { background:#fde047; color:#111; border-radius:2px; }
        mark.txthl.active { background:#fb923c; }
      `}</style>

      <div style={{ display:'flex', justifyContent:'flex-end', padding:'4px 8px',
                    borderBottom:'1px solid #2b3240' }}>
        <button title="Search (Ctrl+F)" style={{ ...fbtn, background: findOpen ? '#374151' : 'transparent' }}
          onClick={() => { setFindOpen(v => !v); setTimeout(() => findInputRef.current?.focus(), 0); }}>
          <Search size={16} />
        </button>
      </div>

      {findOpen && (
        <div style={{ display:'flex', alignItems:'center', gap:4, padding:'4px 8px',
                      background:'#0b0f19', borderBottom:'1px solid #2b3240' }}>
          <input ref={findInputRef}
            className="text-sm" style={{ flex:1, background:'#111827', color:'#e5e7eb',
                     border:'1px solid #374151', borderRadius:'calc(8px * var(--radius-factor, 1))', padding:'3px 8px', outline:'none' }}
            placeholder="Search in file…" value={query}
            onChange={e => setQuery(e.target.value)}
            onKeyDown={e => {
              if (e.key === 'Enter') { if (e.shiftKey) prevMatch(); else nextMatch(); }
              if (e.key === 'Escape') { e.stopPropagation(); setFindOpen(false); setQuery(''); }
            }} />
          <span className="text-xs" style={{ minWidth:52, textAlign:'center', color:'#9ca3af' }}>
            {query.length >= 2 ? (matchCount ? (activeMatch + 1) + '/' + matchCount : '0/0') : ''}
          </span>
          <button style={fbtn} onClick={prevMatch} title="Previous match"><ArrowUp size={14} /></button>
          <button style={fbtn} onClick={nextMatch} title="Next match"><ArrowDown size={14} /></button>
          <button style={fbtn} onClick={() => { setFindOpen(false); setQuery(''); }} title="Close"><X size={14} /></button>
        </div>
      )}

      {cut && (
        <div role="status" className="text-xs" style={{ padding:'4px 20px', color:'#fbbf24', borderBottom:'1px solid #2b3240' }}>
          Only the first {TEXT_HEAD_BYTES / 1048576} MB of this file is shown. Download it to see all of it.
        </div>
      )}

      <div style={{ flex:1, minHeight:0, overflow:'auto' }}>
        <pre ref={preRef} className="text-sm" style={{
          margin:0, padding:'16px 20px',
          fontFamily: "'Cascadia Code','Fira Mono','Consolas','Monaco',monospace",
          lineHeight:1.6,
          color:'#d1fae5',
          background:'transparent',
          whiteSpace:'pre-wrap', wordBreak:'break-word',
        }}>{display}</pre>
      </div>
    </div>
  );
}


// Zoom/pan for the image preview (T_img_zoom): mouse wheel = zoom anchored under
// the cursor, drag = pan once zoomed, double-click = reset, control pill = slider
// + buttons for zoom without a wheel (trackpad/touch). Self-contained: PreviewContent
// mounts a fresh instance per file (key={imgSrc}) so scale/pan reset on navigation.
const IMG_MIN_SCALE = 1;
const IMG_MAX_SCALE = 6;
const clampScale = s => Math.min(IMG_MAX_SCALE, Math.max(IMG_MIN_SCALE, s));

// Keeps the point at (cx, cy) — container-relative, origin at container center —
// visually stationary while scale changes from v.scale to the new (clamped) scale.
function zoomedView(v, targetScale, cx, cy) {
  const next = clampScale(targetScale);
  if (next === v.scale) return v;
  if (next <= IMG_MIN_SCALE) return { scale: IMG_MIN_SCALE, x: 0, y: 0 };
  const ratio = next / v.scale;
  return { scale: next, x: cx - (cx - v.x) * ratio, y: cy - (cy - v.y) * ratio };
}

function ZoomableImage({ file, label, src: imgSrc }) {
  const [imgError, setImgError] = useState(false);
  const [view, setView] = useState({ scale: IMG_MIN_SCALE, x: 0, y: 0 });
  const [isDragging, setIsDragging] = useState(false);
  const containerRef = useRef(null);
  const dragRef = useRef(null);

  // Native (non-passive) wheel listener: React's synthetic onWheel is passive by
  // default, so preventDefault() there can't reliably stop the browser's own
  // ctrl+wheel page zoom while scrolling over the image.
  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;
    const onWheelNative = e => {
      e.preventDefault();
      const rect = el.getBoundingClientRect();
      const cx = e.clientX - rect.left - rect.width / 2;
      const cy = e.clientY - rect.top - rect.height / 2;
      const factor = Math.exp(-e.deltaY * 0.0015);
      setView(v => zoomedView(v, v.scale * factor, cx, cy));
    };
    el.addEventListener('wheel', onWheelNative, { passive: false });
    return () => el.removeEventListener('wheel', onWheelNative);
  }, []);

  const zoomToCenter = targetScale => setView(v => zoomedView(v, targetScale, 0, 0));
  const resetView = () => setView({ scale: IMG_MIN_SCALE, x: 0, y: 0 });

  // T1337: two-finger pinch -- scale about the midpoint between the fingers and
  // follow their travel. touchAction:none on the container (below) already keeps
  // the browser out of it; this is what actually reads the second finger.
  const pinchRef = useRef(null);
  useEffect(() => {
    const el = containerRef.current;
    if (!el) return undefined;
    const pinch = attachPinch(el, {
      onStart: () => { dragRef.current = null; setIsDragging(false); },
      onPinch: ({ factor, cx, cy, dx, dy }) => {
        const rect = el.getBoundingClientRect();
        const ax = cx - rect.left - rect.width / 2, ay = cy - rect.top - rect.height / 2;
        setView(v => { const z = zoomedView(v, v.scale * factor, ax, ay); return z.scale <= IMG_MIN_SCALE ? z : { ...z, x: z.x + dx, y: z.y + dy }; });
      },
    });
    pinchRef.current = pinch;
    return () => { pinch.detach(); pinchRef.current = null; };
  }, []);

  const handlePointerMove = useCallback(e => {
    if (!dragRef.current || (dragRef.current.pointerId != null && e.pointerId !== dragRef.current.pointerId)) return;
    // T2132: the setView updater runs deferred; by then pointerup/pointercancel or
    // a pinch start may have cleared dragRef. Read the gesture start NOW.
    const { startX, startY, startPos } = dragRef.current;
    const dx = e.clientX - startX;
    const dy = e.clientY - startY;
    setView(v => ({ ...v, x: startPos.x + dx, y: startPos.y + dy }));
  }, []);
  // T1462: `pointercancel` ends the gesture too, and it is the ending a phone
  // actually produces -- the system takes the pointer away for a notification, a
  // system-edge swipe, or the second finger arriving for a pinch (T1337). Without
  // it `dragRef` and both window listeners survived the gesture and the image
  // stayed glued to the finger until the next pointerup somewhere else. Every
  // other drag loop in the tree (Scheduler, Matrix, Timeline, Pivot,
  // useModalResize, pinchZoom, pointerDrag.js, DxfView) already listens for it;
  // this was the last one that did not. KL-655.
  const handlePointerUp = useCallback(() => {
    dragRef.current = null;
    setIsDragging(false);
    window.removeEventListener('pointermove', handlePointerMove);
    window.removeEventListener('pointerup', handlePointerUp);
    window.removeEventListener('pointercancel', handlePointerUp);
  }, [handlePointerMove]);
  const handlePointerDown = e => {
    if (view.scale <= IMG_MIN_SCALE) return;
    if (e.pointerType === 'touch' && (pinchRef.current?.count() ?? 0) >= 2) return;   // T1337: second finger = pinch, not pan
    e.preventDefault();
    dragRef.current = { pointerId: e.pointerId, startX: e.clientX, startY: e.clientY, startPos: { x: view.x, y: view.y } };
    setIsDragging(true);
    window.addEventListener('pointermove', handlePointerMove);
    window.addEventListener('pointerup', handlePointerUp);
    window.addEventListener('pointercancel', handlePointerUp);   // T1462
  };

  const iconBtnStyle = disabled => ({
    background:'none', border:'none', padding:4, display:'flex',
    alignItems:'center', justifyContent:'center', color:'#d1d5db',
    cursor: disabled ? 'default' : 'pointer', opacity: disabled ? 0.35 : 1,
  });

  if (imgError) return (
    <div style={{ display:'flex', flexDirection:'column', alignItems:'center',
                  justifyContent:'center', gap:16, height:'100%' }}>
      <File size={64} strokeWidth={1.2} style={{ color:'#6b7280' }}/>
      <p className="text-sm" style={{ fontWeight:500, color:'#f3f4f6' }}>{label}</p>
    </div>
  );

  return (
    <div style={{ position:'relative', width:'100%', height:'100%' }}>
      <div
        ref={containerRef}
        onPointerDown={handlePointerDown}
        onDoubleClick={e => { e.stopPropagation(); resetView(); }}
        style={{
          width:'100%', height:'100%', display:'flex', alignItems:'center',
          justifyContent:'center', overflow:'hidden', touchAction:'none',
          cursor: view.scale > IMG_MIN_SCALE ? (isDragging ? 'grabbing' : 'grab') : 'zoom-in',
        }}>
        <img
          src={imgSrc}
          alt={label}
          draggable={false}
          onError={() => setImgError(true)}
          style={{
            maxWidth:'100%', maxHeight:'100%', objectFit:'contain',
            borderRadius:'calc(8px * var(--radius-factor, 1))', display:'block', userSelect:'none',
            transform: `translate(${view.x}px, ${view.y}px) scale(${view.scale})`,
            transformOrigin:'center center',
            transition: isDragging ? 'none' : 'transform 0.08s ease-out',
          }}
        />
      </div>
      <div
        onClick={e => e.stopPropagation()}
        onDoubleClick={e => e.stopPropagation()}
        style={{
          position:'absolute', left:'50%', bottom:10, transform:'translateX(-50%)',
          display:'flex', alignItems:'center', gap:6,
          background:'rgba(17,24,39,0.85)', border:'1px solid rgba(255,255,255,0.08)',
          borderRadius:'calc(16px * var(--radius-factor, 1))', padding:'5px 10px',
        }}>
        <button title="Zoom out" disabled={view.scale <= IMG_MIN_SCALE}
          onClick={() => zoomToCenter(view.scale - 0.5)} style={iconBtnStyle(view.scale <= IMG_MIN_SCALE)}>
          <ZoomOut size={14}/>
        </button>
        <input type="range" min={IMG_MIN_SCALE} max={IMG_MAX_SCALE} step={0.1} value={view.scale}
          onChange={e => zoomToCenter(parseFloat(e.target.value))}
          style={{ width:90, accentColor: ACCENT, cursor:'pointer' }} />
        <button title="Zoom in" disabled={view.scale >= IMG_MAX_SCALE}
          onClick={() => zoomToCenter(view.scale + 0.5)} style={iconBtnStyle(view.scale >= IMG_MAX_SCALE)}>
          <ZoomIn size={14}/>
        </button>
        <button title="Reset zoom" disabled={view.scale <= IMG_MIN_SCALE}
          onClick={resetView} style={iconBtnStyle(view.scale <= IMG_MIN_SCALE)}>
          <RotateCcw size={14}/>
        </button>
        <span className="text-2xs" style={{ color:'#9ca3af', minWidth:32, textAlign:'right' }}>
          {Math.round(view.scale * 100)}%
        </span>
      </div>
    </div>
  );
}

function PreviewContent({ file }) {
  const cat   = MIME_CAT(file.mime_type, file.visible_name || file.name);
  const label = file.visible_name || file.name || 'File';
  // T2615: the address a viewer opened stays the same while it is open -- a renewed link
  // must not start a film, a document or a 3D model from the beginning.
  const [imgSrc] = useState(() => proxyUrl(file));
  const [inlineSrc] = useState(() => proxyUrl(file, true));
  const [officeSrc] = useState(() => officePreviewUrl(file));

  if (cat === 'image') return <ZoomableImage key={imgSrc} file={file} label={label} src={imgSrc} />;

  if (cat === 'cad') return (
    <LazyCadViewer url={inlineSrc} name={label} fileName={file.name}
      fileSig={file.sig} fileExp={file.exp}
      size={file.size} downloadUrl={proxyUrl(file, false)} />
  );

  if (cat === 'office') {
    if (isPreviewOff('office')) return <NoPreview label={label}
      text="Previews of Office files are switched off in this installation. Download the file to open it."
      hint="For the person who runs the server: add office to COMPOSE_PROFILES in .env. See Workspace, Integrations." />;
    const src = officeSrc;
    if (src) return <PdfViewer src={src} fileName={label}
      errorText="This document could not be shown. Download the file to open it." />;
  }

  if (cat === 'pdf') return <PdfViewer src={inlineSrc} fileName={label} />;

  if (cat === 'video') return (
    <video controls src={imgSrc}
      style={{ maxWidth:'100%', maxHeight:'100%', borderRadius:'calc(8px * var(--radius-factor, 1))',
               outline:'none', display:'block' }}
    />
  );

  if (cat === 'audio') return (
    <div style={{ display:'flex', flexDirection:'column', alignItems:'center',
                  justifyContent:'center', gap:20, height:'100%' }}>
      <File size={56} strokeWidth={1.2} style={{ color:'#4b5563' }}/>
      <p className="text-sm" style={{ fontWeight:500, color:'#f3f4f6' }}>{label}</p>
      <audio controls src={imgSrc} style={{ width:320 }}/>
    </div>
  );

  if (cat === 'text') return <TextPreview file={file}/>;

  // other: epub, zip, ...
  return <NoPreview label={label} text="No preview available" />;
}

function NoPreview({ label, text, hint }) {
  return (
    <div data-no-preview="1" style={{ display:'flex', flexDirection:'column', alignItems:'center',
                  justifyContent:'center', gap:16, height:'100%' }}>
      <File size={64} strokeWidth={1.2} style={{ color:'#6b7280' }}/>
      <p className="text-sm" style={{ fontWeight:500, color:'#f3f4f6', textAlign:'center',
                  padding:'0 16px', wordBreak:'break-all' }}>{label}</p>
      <p className="text-sm" style={{ color:'#9ca3af', textAlign:'center', padding:'0 16px' }}>{text}</p>
      {hint && <p className="text-xs" style={{ color:'#9ca3af', textAlign:'center', padding:'0 16px', maxWidth:460 }}>{hint}</p>}
    </div>
  );
}

const formatSize = bytes => {
  if (!bytes) return '';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
};

const formatUploadDate = str => {
  if (!str) return '';
  const d = new Date(str);
  const p = n => String(n).padStart(2, '0');
  return `${p(d.getDate())}.${p(d.getMonth()+1)}.${d.getFullYear()} ${p(d.getHours())}:${p(d.getMinutes())}`;
};

const fileExt = name => {
  if (!name) return '';
  const parts = name.split('.');
  return parts.length > 1 ? parts[parts.length - 1].toUpperCase() : '';
};

export default function FilePreviewModal({ files = [], initialIndex = 0, onClose }) {
  const [idx, setIdx] = useState(Math.max(0, Math.min(initialIndex, files.length - 1)));
  const [confirmAll, setConfirmAll] = useState(false);
  const file    = files[idx];
  const cat     = file ? MIME_CAT(file.mime_type, file.visible_name || file.name) : 'other';
  const hasPrev = idx > 0;
  const hasNext = idx < files.length - 1;
  const prev    = () => setIdx(i => Math.max(0, i - 1));
  const next    = () => setIdx(i => Math.min(files.length - 1, i + 1));
  const doDownloadAll = () => {
    files.forEach(f => { const a=document.createElement('a'); a.href=proxyUrl(f); a.download=f.visible_name||f.name||'file'; document.body.appendChild(a); a.click(); document.body.removeChild(a); });
    setConfirmAll(false);
  };

  // Escape via global stack (topmost wins): close confirm dialog first, else the modal.
  useEscapeKey(() => { if (confirmAll) setConfirmAll(false); else onClose(); });

  // Keep the active tile visible in the thumbnail rail. Scoped to the rail's own
  // scrollTop (NOT scrollIntoView, which would also scroll every ancestor) and
  // only when the tile is actually out of view -- clicking a visible thumbnail
  // must not yank the rail. Re-aligned once on the next frame because the tiles
  // above carry lazy <img> with height:auto: their height lands after paint and
  // moves the target, so a single measured scroll is stale exactly when the modal
  // opens deep in the list.
  const stripRef  = useRef(null);
  const thumbRefs = useRef([]);
  useEffect(() => {
    const align = (behavior) => {
      const box = stripRef.current, el = thumbRefs.current[idx];
      if (!box || !el) return;
      const b = box.getBoundingClientRect(), e = el.getBoundingClientRect(), pad = 8;
      // In view -> leave the rail alone. Out of view -> CENTRE it rather than
      // nudge it flush to the edge: arrowing forward would otherwise park every
      // file on the bottom rim, with nothing of what comes next visible.
      if (e.top >= b.top + pad && e.bottom <= b.bottom - pad) return;
      const delta = (e.top + e.height / 2) - (b.top + b.height / 2);
      box.scrollTo({ top: box.scrollTop + delta, behavior });
    };
    align('smooth');
    const raf = requestAnimationFrame(() => align('auto'));
    return () => cancelAnimationFrame(raf);
  }, [idx, files.length]);

  useEffect(() => {
    function onKey(e) {
      if (confirmAll) return;
      if (e.key === 'ArrowLeft')   setIdx(i => Math.max(0, i - 1));
      if (e.key === 'ArrowRight')  setIdx(i => Math.min(files.length - 1, i + 1));
    }
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [files.length, confirmAll]);

  // While the preview is open, swallow drag/drop globally (capture phase) so files
  // dropped over the modal don't fall through to the attachment cell behind it. [T163]
  useEffect(() => {
    const block = (e) => { e.preventDefault(); e.stopPropagation(); };
    window.addEventListener('dragover', block, true);
    window.addEventListener('drop', block, true);
    return () => {
      window.removeEventListener('dragover', block, true);
      window.removeEventListener('drop', block, true);
    };
  }, []);

  if (!file) return null;
  const label = file.visible_name || file.name || 'File';

  return (
    // onContextMenu: modal is rendered inline (no portal) inside whatever cell/row opened
    // it, so a native right-click anywhere in the preview (e.g. the DXF canvas, T116)
    // bubbles straight through to the table row's own context menu underneath. Stop it
    // here once for every preview type instead of patching each viewer individually.
    <div data-portal="" className="fixed inset-0 z-[90] flex justify-end" onContextMenu={e => e.stopPropagation()}>
      {/* backdrop */}
      <div className="absolute inset-0 bg-black/50" onClick={e => { e.stopPropagation(); onClose(); }} />
      {/* panel */}
      <div
        className="relative flex flex-col w-full md:w-3/4"
        style={{ background:'#111827', zIndex:1 }}
        onClick={e => e.stopPropagation()}
      >
      {confirmAll && (
        <div onClick={e => { e.stopPropagation(); setConfirmAll(false); }}
          style={{ position:'absolute', inset:0, background:'rgba(0,0,0,0.6)', display:'flex', alignItems:'center', justifyContent:'center', zIndex:10 }}>
          <div onClick={e => e.stopPropagation()}
            style={{ background:'#1f2937', borderRadius:'calc(12px * var(--radius-factor, 1))', padding:'20px 22px', width:300, maxWidth:'90%', boxShadow:'var(--shadow-modal)' }}>
            <div className="text-sm" style={{ fontWeight:600, color:'#f3f4f6', marginBottom:6 }}>Download all files?</div>
            <div className="text-sm" style={{ color:'#9ca3af', marginBottom:16 }}>This will download {files.length} files.</div>
            <div style={{ display:'flex', justifyContent:'flex-end', gap:8 }}>
              <button onClick={() => setConfirmAll(false)}
                style={{ padding:'7px 14px', borderRadius:'calc(8px * var(--radius-factor, 1))', border:'1px solid #374151', background:'transparent', color:'#d1d5db', fontWeight:500, cursor:'pointer' }} className="text-sm">Cancel</button>
              <button onClick={doDownloadAll}
                style={{ padding:'7px 14px', borderRadius:'calc(8px * var(--radius-factor, 1))', border:'none', background:ACCENT, color:'var(--accent-fg)', fontWeight:600, cursor:'pointer', display:'inline-flex', alignItems:'center', gap:6 }} className="text-sm"><Download size={14}/> Download all</button>
            </div>
          </div>
        </div>
      )}
      {/* ─ Header ─ */}
      <div
        onClick={e => e.stopPropagation()}
        style={{ display:'flex', alignItems:'center', gap:10,
                 padding:'10px 16px', background:'rgba(0,0,0,0.55)',
                 flexShrink:0, zIndex:1 }}>
        <span className="text-sm" style={{ flex:1, fontWeight:500, color:'#f3f4f6',
                       overflow:'hidden', textOverflow:'ellipsis', whiteSpace:'nowrap' }}>
          {label}
        </span>
        {files.length > 1 && (
          <span className="text-xs" style={{ color:'#9ca3af', flexShrink:0 }}>
            {idx + 1} / {files.length}
          </span>
        )}
        {/* Header action: Open PDF or Download */}
        {files.length > 1 && (
          <button
            title="Download all files"
            onClick={e => { e.stopPropagation(); setConfirmAll(true); }}
            style={{ background:'none', border:'none', cursor:'pointer', color:'#d1d5db', padding:'0 4px', flexShrink:0, display:'flex', alignItems:'center', gap:3, fontWeight:500 }} className="text-2xs">
            <Download size={14}/> All
          </button>
        )}
        <button
          title={cat === 'pdf' ? 'Open PDF' : 'Download'}
          onClick={e => { e.stopPropagation(); openProxy(file, false); }}
          style={{ background:'none', border:'none', cursor:'pointer', color:'#d1d5db',
                   padding:0, flexShrink:0, display:'flex', alignItems:'center',
                   justifyContent:'center', width:32, height:32 }}>
          <Download size={16}/>
        </button>
        <button
          title="Close"
          onClick={e => { e.stopPropagation(); onClose(); }}
          style={{ background:'none', border:'none', cursor:'pointer', color:'#d1d5db',
                   padding:0, flexShrink:0, display:'flex', alignItems:'center',
                   justifyContent:'center', width:32, height:32 }}>
          <X size={18}/>
        </button>
      </div>

      {/* ─ Body: sidebar + preview + filename ─ */}
      <div onClick={e => e.stopPropagation()} style={{ flex:1, minHeight:0, display:'flex', overflow:'hidden' }}>
        {/* Vertical thumbnail sidebar */}
        {files.length > 1 && (
          <div ref={stripRef} style={{ width:120, flexShrink:0, overflowY:'auto', background:'rgba(0,0,0,0.4)', padding:'8px 6px', display:'flex', flexDirection:'column', gap:5 }}>
            {files.map((f, i) => {
              const isImg = isPictureFile(f);
              const imageSrc = isImg ? proxyUrl(f, true) : null;
              const active = i === idx;
              const fname = f.visible_name || f.name || 'File';
              const ext = fileExt(f.visible_name || f.name);
              return (
                <div key={i} ref={el => { thumbRefs.current[i] = el; }} onClick={() => setIdx(i)}
                  style={{ flexShrink:0, width:108, cursor:'pointer', display:'flex', flexDirection:'column', gap:2,
                           borderRadius:'calc(8px * var(--radius-factor, 1))',
                           // Active tile: a 2px accent ring alone read as "one of the
                           // greys" against 30 neighbours on a black rail, so the
                           // state is carried by four cues at once -- thicker ring,
                           // accent glow around it, accent-tinted tile, and the
                           // filename in accent. Inactive tiles step back (thin grey
                           // ring + slight dim) so the active one is the only thing
                           // at full strength.
                           outline: active ? '3px solid '+ACCENT : '1px solid #374151',
                           outlineOffset: 0,
                           boxShadow: active ? '0 0 0 4px rgb(var(--accent-rgb) / 0.35)' : 'none',
                           opacity: active ? 1 : 0.62,
                           background: active ? 'rgb(var(--accent-rgb) / 0.16)' : '#111827' }}>
                  {/* thumbnail */}
                  {/* Natural-ratio strip tile: fixed WIDTH (sidebar), height follows the image */}
                  <div style={{ width:'100%', borderRadius:'calc(8px * var(--radius-factor, 1))', flexShrink:0, overflow:'hidden', background:'#0d1117' }}>
                    <StripThumbImg file={f} imageSrc={imageSrc} fname={fname} ext={ext} />
                  </div>
                  {/* filename */}
                  <div className="text-2xs" style={{ color: active ? ACCENT : '#9ca3af', fontWeight: active ? 600 : 400,
                                textAlign:'center', lineHeight:1.3,
                                wordBreak:'break-word', overflowWrap:'break-word',
                                padding:'0 3px 4px' }}>
                    {fname}
                  </div>
                </div>
              );
            })}
          </div>
        )}
        {/* Preview + filename */}
        <div style={{ flex:1, display:'flex', flexDirection:'column', minWidth:0 }}>
          <div style={{ flex:1, minHeight:0, display:'flex', alignItems:'center', justifyContent:'center', padding:'12px 16px', overflow:'hidden' }}>
            <PreviewContent key={file.name} file={file}/>
          </div>
          <div style={{ flexShrink:0, padding:'8px 16px', background:'rgba(0,0,0,0.45)', borderTop:'1px solid rgba(255,255,255,0.07)', display:'flex', alignItems:'center', gap:8 }}>
            <span className="text-sm" style={{ flex:1, color:'#f3f4f6', fontWeight:500, overflow:'hidden', textOverflow:'ellipsis', whiteSpace:'nowrap' }}>{label}</span>
            {file.size > 0 && <span className="text-2xs" style={{ color:'#9ca3af', flexShrink:0 }}>{formatSize(file.size)}</span>}
            {file.uploaded_at && <span className="text-2xs" style={{ color:'#9ca3af', flexShrink:0 }}>{formatUploadDate(file.uploaded_at)}</span>}
          </div>
        </div>
      </div>

      {/* ─ Nav arrows ─ */}
      {hasPrev && (
        <button onClick={e => { e.stopPropagation(); prev(); }}
          style={{ position:'absolute', left: files.length > 1 ? 132 : 12, top:'50%', transform:'translateY(-50%)',
                   background:'rgba(255,255,255,0.13)', border:'none', borderRadius:'calc(8px * var(--radius-factor, 1))',
                   cursor:'pointer', color:'#fff', padding:8, zIndex:2,
                   display:'flex', alignItems:'center' }}>
          <ChevronLeft size={26}/>
        </button>
      )}
      {hasNext && (
        <button onClick={e => { e.stopPropagation(); next(); }}
          style={{ position:'absolute', right:12, top:'50%', transform:'translateY(-50%)',
                   background:'rgba(255,255,255,0.13)', border:'none', borderRadius:'calc(8px * var(--radius-factor, 1))',
                   cursor:'pointer', color:'#fff', padding:8, zIndex:2,
                   display:'flex', alignItems:'center' }}>
          <ChevronRight size={26}/>
        </button>
      )}

      </div>
    </div>
  );
}
