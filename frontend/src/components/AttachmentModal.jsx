// SPDX-License-Identifier: AGPL-3.0-or-later
// components/AttachmentModal.jsx
// Expanded attachment view. Two display modes: list | thumbs (toggle in header).
// Read-only: view + download only.
// Editable: upload (multi-file), delete single, delete all.
//
// Props:
//   files          {Array}    current Baserow file objects
//   readOnly       {bool}
//   title          {string}   column name shown in header
//   onClose        {fn}
//   onFilesChange  {fn(newFiles)}  called after upload/delete; parent handles PATCH

import { splitBySize, sizeNote } from '../utils/fileSizeLimits.js';   // T2705
import { Image as ImageIcon, FileText, FileSpreadsheet, FileType, File, Download, Trash2, List, LayoutGrid, X, Loader2, Upload, ArrowUpDown, Type, HardDrive, Calendar, Tag, ChevronUp, ChevronDown } from 'lucide-react';
import FilePreviewModal from './FilePreviewModal';
import { useAttachmentThumb, fileTokenQS } from '../utils/attachmentThumb.js';
import { useState, useRef, useMemo, useEffect } from 'react';
import { ACCENT } from '../constants';
import portal from '../utils/portal';
import { apiFetch } from '../api/client';
import { uploadFileUrl, uploadFromUrlUrl, uploadError, uploadProgressText } from '../utils/uploadTarget.js';   // T1556
import useEscapeKey from '../hooks/useEscapeKey';
import useModalResize, { ResizeHandle } from '../hooks/useModalResize';
import { clipboardFilesWithTimestamp } from '../utils/clipboardFiles.js';
import AttachmentSourceModal from './AttachmentSourceModal';
import ConfirmDelete from './ConfirmDelete';
import { useFlashCells } from '../hooks/useFlashCells';
import { failedUploadNote, FRESH_MS } from '../utils/uploadTarget.js';   // T1959
import { isPictureFile } from '../utils/pictureFile';   // T2536

// ── Helpers ────────────────────────────────────────────────────
const EXT_CAT = {
  jpg:'image', jpeg:'image', png:'image', gif:'image',
  webp:'image', svg:'image', heic:'image', bmp:'image', tiff:'image',
  pdf:'pdf',
  doc:'word', docx:'word', odt:'word',
  xls:'excel', xlsx:'excel', csv:'excel',
  ppt:'ppt', pptx:'ppt',
  zip:'archive', rar:'archive', gz:'archive',
  mp4:'video', mov:'video', avi:'video', webm:'video',
  mp3:'audio', wav:'audio', ogg:'audio',
};
const CAT_COLOR = {
  image:   { bg:'#e0f2fe', fg:'#0369a1' },
  pdf:     { bg:'#fee2e2', fg:'#b91c1c' },
  word:    { bg:'#dbeafe', fg:'#1d4ed8' },
  excel:   { bg:'#dcfce7', fg:'#15803d' },
  ppt:     { bg:'#ffedd5', fg:'#c2410c' },
  archive: { bg:'#fef9c3', fg:'#854d0e' },
  video:   { bg:'#ede9fe', fg:'#7c3aed' },
  audio:   { bg:'#fce7f3', fg:'#9d174d' },
  other:   { bg:'var(--surface-2)', fg:'var(--fg-2)' },
};
function extOf(f) {
  const raw = f.visible_name || f.name || '';
  const dot = raw.lastIndexOf('.');
  return dot >= 0 ? raw.slice(dot + 1).toLowerCase() : '';
}
function catOf(f)  { return EXT_CAT[extOf(f)] || 'other'; }
function fmtSize(b) {
  if (!b) return '';
  if (b < 1024)       return `${b} B`;
  if (b < 1048576)    return `${(b/1024).toFixed(0)} KB`;
  return `${(b/1048576).toFixed(1)} MB`;
}
function fmtDate(str) {
  if (!str) return '';
  try {
    const d = new Date(str);
    const dd = String(d.getDate()).padStart(2,'0');
    const mm = String(d.getMonth()+1).padStart(2,'0');
    const yy = String(d.getFullYear()).slice(2);
    const hh = String(d.getHours()).padStart(2,'0');
    const mi = String(d.getMinutes()).padStart(2,'0');
    return `${dd}/${mm}/${yy} ${hh}:${mi}`;
  } catch(e) { return ''; }
}
function isBaserowHash(s) {
  // Baserow internal name: <prefix>_<64hexchars>.<ext> or just <64hexchars>.<ext>
  return typeof s === 'string' && /[0-9a-f]{40,}/i.test(s);
}
function fileLabel(f) {
  const vn = f.visible_name;
  if (vn && !isBaserowHash(vn)) return vn;
  const n = f.name;
  if (n && !isBaserowHash(n)) return n;
  // both are hashes - show extension as fallback label
  const raw = vn || n || '';
  const ext = raw.split('.').pop().toLowerCase();
  return ext ? '[.' + ext + ']' : raw;
}

// ── FileIcon ────────────────────────────────────────────
function FileIcon({ cat, size = 14 }) {
  if (cat === 'image')  return <ImageIcon        size={size} />;
  if (cat === 'pdf')    return <FileText         size={size} />;
  if (cat === 'excel')  return <FileSpreadsheet  size={size} />;
  if (cat === 'word')   return <FileType         size={size} />;
  return <File size={size} />;
}

// ── ThumbBox (modal-sized) ───────────────────────────────────────
const THUMB_H  = 120;
const THUMB_W  = Math.round(THUMB_H / Math.sqrt(2)); // A4 box, icon placeholder only (~85px)
// Rendered thumbnails follow the file's NATURAL ratio at fixed height instead
// (landscape PDF -> wide tile); minWidth stabilises pre-load, maxWidth caps
// pathologically wide files.
function ThumbBox({ file, fresh, onDelete, readOnly, onPreview }) {
  const isImage    = isPictureFile(file);
  const stepThumb  = useAttachmentThumb(file);
  const thumbUrl   = isImage
    ? `/api/file?name=${encodeURIComponent(file.name)}&inline=true&mime_type=${encodeURIComponent(file.mime_type || '')}${fileTokenQS(file)}`
    : stepThumb;
  const cat        = catOf(file);
  const { bg, fg } = CAT_COLOR[cat];
  const label      = file.visible_name || file.name || 'File';

  return (
    <div
      onClick={onPreview}
      className={fresh ? 'edablo-fresh' : undefined}
      style={{ position:'relative', display:'inline-flex', flexDirection:'column',
               alignItems:'center', gap:4, flexShrink:0,
               cursor: onPreview ? 'pointer' : 'default' }}>
      {/* image or icon box */}
      <div style={{ width: thumbUrl ? 'fit-content' : THUMB_W,
                    minWidth: thumbUrl ? Math.round(THUMB_H*0.5) : undefined,
                    height:THUMB_H, maxWidth:'100%', borderRadius:'calc(8px * var(--radius-factor, 1))',
                    border:'1px solid var(--line)', overflow:'hidden',
                    background: thumbUrl ? 'var(--surface-2)' : bg,
                    color: fg, display:'flex', flexDirection:'column',
                    alignItems:'center', justifyContent:'center' }}>
        {thumbUrl
          ? <img key={thumbUrl} src={thumbUrl} alt={label} loading="lazy" decoding="async"
              style={{ height:'100%', width:'auto', maxWidth: Math.round(THUMB_H*10), objectFit:'contain', display:'block' }}
              onError={e => { e.currentTarget.style.display='none'; }}
            />
          : <>
              <FileIcon cat={cat} size={36}/>
              <span className="text-2xs" style={{ fontWeight:700, marginTop:4 }}>
                .{extOf(file)}
              </span>
            </>
        }
      </div>
      {/* filename + size + date */}
      <div style={{ textAlign:'center', width:0, minWidth:'100%' }}>
        <div className="text-2xs" style={{ color:'var(--fg-faint)',
                      wordBreak:'break-word' }}>
          {label}
        </div>
        {fmtSize(file.size) && (
          <div className="text-2xs" style={{ color:'var(--fg-muted)' }}>{fmtSize(file.size)}</div>
        )}
        {fmtDate(file.uploaded_at) && (
          <div className="text-2xs" style={{ color:'var(--fg-muted)' }}>{fmtDate(file.uploaded_at)}</div>
        )}
      </div>
      {/* action buttons: download + delete */}
      <div style={{ display:'flex', gap:4 }}>
        <a href={`/api/file?name=${encodeURIComponent(file.name)}&filename=${encodeURIComponent(label)}${fileTokenQS(file)}`}
          download={label} title="Download"
          onClick={e => e.stopPropagation()}
          style={{ color:'var(--fg-faint)', textDecoration:'none',
                   display:'flex', alignItems:'center', justifyContent:'center',
                   width:26, height:26, borderRadius:'calc(8px * var(--radius-factor, 1))' }}>
          <Download size={14} />
        </a>
        {!readOnly && (
          <button onClick={e => { e.stopPropagation(); onDelete(); }} title="Delete"
            style={{ color:'var(--fg-faint)', background:'none',
                     border:'none', borderRadius:'calc(8px * var(--radius-factor, 1))', cursor:'pointer',
                     display:'flex', alignItems:'center', justifyContent:'center',
                     width:26, height:26 }}>
            <Trash2 size={14} />
          </button>
        )}
      </div>
    </div>
  );
}

// ── ListRow (modal-sized) ─────────────────────────────────────────
function ModalListRow({ file, fresh, onDelete, readOnly, onPreview }) {
  const isImage    = isPictureFile(file);
  const stepThumb  = useAttachmentThumb(file);
  const thumbUrl   = isImage
    ? `/api/file?name=${encodeURIComponent(file.name)}&inline=true&mime_type=${encodeURIComponent(file.mime_type || '')}${fileTokenQS(file)}`
    : stepThumb;
  const cat        = catOf(file);
  const { bg, fg } = CAT_COLOR[cat];
  const label      = file.visible_name || file.name || 'File';
  const size       = fmtSize(file.size);

  return (
    <div
      onClick={onPreview}
      className={fresh ? 'edablo-fresh' : undefined}
      style={{ display:'flex', alignItems:'center', gap:10, padding:'8px 0',
               borderBottom:'1px solid var(--surface-2)',
               cursor: onPreview ? 'pointer' : 'default' }}>
      {/* thumbnail or icon */}
      <div style={{ width:40, height:40, borderRadius:'calc(8px * var(--radius-factor, 1))', overflow:'hidden',
                    background: thumbUrl ? 'var(--surface-2)' : bg, color:fg,
                    display:'flex', alignItems:'center', justifyContent:'center', flexShrink:0,
                    border:'1px solid var(--line)' }}>
        {thumbUrl
          ? <img key={thumbUrl} src={thumbUrl} alt={label} loading="lazy" decoding="async"
              style={{ width:'100%', height:'100%', objectFit:'cover' }}
              onError={e => { e.currentTarget.style.display='none'; }}
            />
          : <FileIcon cat={cat} size={18}/>
        }
      </div>
      {/* name + size */}
      <div style={{ flex:1, minWidth:0 }}>
        <div className="text-sm" style={{ color:'var(--fg)', fontWeight:500,
                      overflow:'hidden', textOverflow:'ellipsis', whiteSpace:'nowrap' }}>
          {label}
        </div>
        <div className="text-2xs" style={{ color:'var(--fg-muted)' }}>{[size, fmtDate(file.uploaded_at)].filter(Boolean).join(' · ')}</div>
      </div>
      {/* download */}
      <a href={`/api/file?name=${encodeURIComponent(file.name)}&filename=${encodeURIComponent(label)}${fileTokenQS(file)}`}
        download={label} title="Download"
        style={{ color:'var(--fg-faint)', textDecoration:'none', flexShrink:0,
                 display:'flex', alignItems:'center', justifyContent:'center',
                 width:28, height:28, borderRadius:'calc(8px * var(--radius-factor, 1))' }}
        onClick={e => e.stopPropagation()}>
        <Download size={14} />
      </a>
      {/* delete */}
      {!readOnly && (
        <button onClick={e => { e.stopPropagation(); onDelete(); }} title="Delete"
          style={{ color:'var(--fg-faint)', background:'none', flexShrink:0,
                   border:'none', borderRadius:'calc(8px * var(--radius-factor, 1))', cursor:'pointer',
                   display:'flex', alignItems:'center', justifyContent:'center',
                   width:28, height:28 }}>
          <Trash2 size={14} />
        </button>
      )}
    </div>
  );
}

// ── AttachmentModal ───────────────────────────────────────────────
// T1910 (the maintainer, 2026-10-17): say what HAPPENED, after it happened. The old
// "Only 1 more file allowed (limit 1)" read as a refusal although the file had
// already gone in.
const capNote = (done, picked, max) =>
  `${done} of ${picked} files uploaded. This field allows ${max} file${max !== 1 ? 's' : ''}.`;

const SORT_OPTIONS = [
  { key: 'name', label: 'Name', Icon: Type      },
  { key: 'size', label: 'Size', Icon: HardDrive },
  { key: 'date', label: 'Date', Icon: Calendar  },
  { key: 'type', label: 'Type', Icon: Tag       },
];

export default function AttachmentModal({ files: initialFiles = [], readOnly = false,
  title = 'Attachments', onClose, onFilesChange, initialSortKey = null, maxFiles = null, uploadCtx = null, limits = null }) {

  const [files,     setFiles]     = useState(initialFiles);
  const [viewMode,  setViewMode]  = useState('thumbs');   // 'list' | 'thumbs'
  const [confirmDeleteAll, setConfirmDeleteAll] = useState(false);
  const [confirmDownloadAll, setConfirmDownloadAll] = useState(false);
  const [previewIdx, setPreviewIdx] = useState(null);
  const [uploading, setUploading] = useState(false), [uploadProgress, setUploadProgress] = useState(null);   // T2322: progress text
  const [uploadErr, setUploadErr] = useState(null);
  const { flashed: fresh, flash: markFresh } = useFlashCells(FRESH_MS);   // T1959: what just went in
  const fileInputRef = useRef(null);
  const [sortKey, setSortKey] = useState(initialSortKey); // null | 'name' | 'size' | 'date' | 'type'
  const [sortDir, setSortDir] = useState('asc');
  const [sortOpen, setSortOpen] = useState(false);
  const [dragOver,  setDragOver]  = useState(false);
  // Corner resize: shared with FieldEditorModal / RecordLayoutsPanel via
  // hooks/useModalResize (T746 merged the three copies of this logic).
  const { boxRef: cardRef, size: cardSize, startResize } = useModalResize({ minW: 380, minH: 220 });

  const sortedFiles = useMemo(() => {
    if (!sortKey) return files;
    const _d = sortDir === 'asc' ? 1 : -1;
    return [...files].sort((a, b) => {
      if (sortKey === 'size') return ((a.size || 0) - (b.size || 0)) * _d;
      let av = '', bv = '';
      if (sortKey === 'name') {
        av = fileLabel(a).toLowerCase();
        bv = fileLabel(b).toLowerCase();
      } else if (sortKey === 'date') {
        av = a.uploaded_at || '';
        bv = b.uploaded_at || '';
      } else if (sortKey === 'type') {
        av = extOf(a);
        bv = extOf(b);
      }
      const primary = (av < bv ? -1 : av > bv ? 1 : 0) * _d;
      if (primary !== 0) return primary;
      // secondary sort by name for stable ordering within same type
      const an = fileLabel(a).toLowerCase();
      const bn = fileLabel(b).toLowerCase();
      return an < bn ? -1 : an > bn ? 1 : 0;
    });
  }, [files, sortKey, sortDir]);

  function handleSortClick(key) {
    if (sortKey === key) {
      sortDir === 'asc' ? setSortDir('desc') : (setSortKey(null), setSortDir('asc'));
    } else {
      setSortKey(key); setSortDir('asc');
    }
    setSortOpen(false);
  }

  // Escape key — registered on global stack so it blocks RecordLayoutModal's
  // handler while this modal is open. Topmost-wins cascade: sub-states first.
  useEscapeKey(() => {
    if (sortOpen) setSortOpen(false);
    else if (confirmDownloadAll) setConfirmDownloadAll(false);
    else if (confirmDeleteAll) setConfirmDeleteAll(false);
    else onClose();
  });

  // ── Upload ──────────────────────────────────────────────────
  // T1959: returns {ok} for AttachmentSourceModal -- only when EVERY picked file went in (a cap cut is not ok).
  async function doUpload(fileList) {
    let selected = Array.from(fileList || []);
    if (!selected.length) return { ok: false };
    let _picked = 0;                                        // T26: per-field cap; >0 = selection was cut
    if (maxFiles != null) {
      const remaining = maxFiles - files.length;
      if (remaining <= 0) { setUploadErr(`Limit reached: ${files.length}/${maxFiles} files`); return { ok: false }; }
      if (selected.length > remaining) { _picked = selected.length; selected = selected.slice(0, remaining); }
    }
    const sized = splitBySize(selected, limits, files); selected = sized.keep;   // T2705
    setUploading(true); setUploadErr(null); const failed = [], uploaded = [];
    for (const file of selected) {
      try {
        const fd = new FormData();
        fd.append('file', file);
        const res = await apiFetch(uploadFileUrl(uploadCtx), {
          method: 'POST', body: fd, timeoutMs: 0, onUploadProgress: (l, t) => setUploadProgress(uploadProgressText(l, t)),   // T2322
        });
        if (res.status === 401) { window.location.href = '/panel/login'; return { ok: false }; }
        if (!res.ok) throw await uploadError(res);   // T1556
        const brFile = await res.json();
        brFile.visible_name = file.name;
        uploaded.push(brFile);
      } catch (err) {
        failed.push({ name: file.name, message: err.message });
      }
    }
    if (failed.length) setUploadErr(failedUploadNote(failed));
    else if (_picked) setUploadErr(capNote(uploaded.length, _picked, maxFiles));   // T1910
    if (sized.refused.length) setUploadErr(e => [sizeNote(sized.refused), e].filter(Boolean).join('\n'));
    if (uploaded.length) {
      const next = [...files, ...uploaded];
      setFiles(next);
      onFilesChange?.(next);
      markFresh(uploaded.map(b => b.name));
    }
    setUploading(false); setUploadProgress(null);
    // reset input so same file can be re-selected
    if (fileInputRef.current) fileInputRef.current.value = '';
    return { ok: !failed.length && !_picked && !sized.refused.length };
  }
  function handleUpload(e) { doUpload(e.target.files); }

  // Add from URL: Baserow fetches the remote file server-side via our proxy route.
  async function doUploadFromUrl(url) {
    if (maxFiles != null && files.length >= maxFiles) {
      setUploadErr(`Limit reached: ${files.length}/${maxFiles} files`);
      return { ok: false };
    }
    setUploading(true); setUploadErr(null); let ok = false;
    try {
      const res = await apiFetch(uploadFromUrlUrl(uploadCtx), {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ url }),
      });
      if (res.status === 401) { window.location.href = '/panel/login'; return { ok: false }; }
      if (!res.ok) throw await uploadError(res);   // T1556
      const bf = await res.json();
      bf.visible_name = bf.visible_name || bf.original_name || url.split('/').pop() || bf.name;
      const { refused } = splitBySize([bf], limits, files);   // T2705: the size is known only now
      if (refused.length) { setUploadErr(sizeNote(refused)); setUploading(false); return { ok: false }; }
      const next = [...files, bf];
      setFiles(next);
      onFilesChange?.(next);
      markFresh([bf.name]); ok = true;
    } catch (err) {
      setUploadErr(failedUploadNote([{ name: url, message: err.message }]));
    }
    setUploading(false);
    return { ok };
  }

  // Source picker (local / drop / paste / URL) open state.
  const [sourceOpen, setSourceOpen] = useState(false);
  const sourceOpenRef = useRef(sourceOpen);
  sourceOpenRef.current = sourceOpen;

  // Ctrl+V: paste files/screenshots from the clipboard into this attachment field.
  // Active while the editable modal is open; a ref keeps the latest doUpload so the
  // append and per-field cap see current state without re-binding the listener.
  // Ignores pastes aimed at inputs/textareas so rename fields keep normal behavior,
  // and pauses while the source picker is open (that dialog has its own paste zone).
  const doUploadRef = useRef(doUpload);
  doUploadRef.current = doUpload;
  useEffect(() => {
    if (readOnly) return undefined;
    function onWindowPaste(e) {
      if (sourceOpenRef.current) return;
      const tgt = e.target;
      if (tgt && (tgt.tagName === 'INPUT' || tgt.tagName === 'TEXTAREA' || tgt.isContentEditable)) return;
      const picked = clipboardFilesWithTimestamp(e.clipboardData);
      if (!picked.length) return;
      e.preventDefault();
      doUploadRef.current(picked);
    }
    window.addEventListener('paste', onWindowPaste);
    return () => window.removeEventListener('paste', onWindowPaste);
  }, [readOnly]);

  // ── Delete single ─────────────────────────────────────────────
  function handleDelete(idx) {
    const next = files.filter((_, i) => i !== idx);
    setFiles(next);
    onFilesChange?.(next);
    // T1910: an upload error describes the state BEFORE this removal (a cap or
    // limit message); left up, it kept saying "only 1 more allowed" over an
    // empty list. The field is valid again, so the message goes.
    setUploadErr(null);
  }

  // ── Delete all ───────────────────────────────────────────────
  function handleDeleteAll() {
    setFiles([]);
    onFilesChange?.([]);
    setConfirmDeleteAll(false);
    setUploadErr(null);   // T1910: see handleDelete
  }

  // ── Download all ────────────────────────────────
  function doDownloadAll() {
    files.forEach(f => { const lbl = fileLabel(f); const a = document.createElement('a'); a.href = '/api/file?name=' + encodeURIComponent(f.name) + '&filename=' + encodeURIComponent(lbl) + fileTokenQS(f); a.download = lbl; document.body.appendChild(a); a.click(); document.body.removeChild(a); });
    setConfirmDownloadAll(false);
  }

  // T26: per-field upload cap (existing files over the cap stay; new uploads blocked).
  const atLimit = maxFiles != null && files.length >= maxFiles;

  return (
    <>
    {previewIdx !== null && portal(
      <FilePreviewModal
        files={sortedFiles}
        initialIndex={previewIdx}
        onClose={() => setPreviewIdx(null)}
      />,
      document.body
    )}
    <div
      /* z-80: must clear the whole RecordLayoutModal stack (z = 60 + depth*2,
         so a nested record panel sits at 62/64/...) -- at z-60 this modal
         rendered BEHIND the record panel and only its backdrop was visible.
         Stays below FilePreviewModal (z-90), which opens from inside here. */
      className="fixed inset-0 z-[80] flex items-center justify-center p-4"
      onMouseDown={e => e.stopPropagation()}
    >
      {/* Backdrop */}
      <div className="absolute inset-0 bg-backdrop" onClick={onClose}/>

      {confirmDownloadAll && (
        <div onClick={e => { e.stopPropagation(); setConfirmDownloadAll(false); }}
          style={{ position:'absolute', inset:0, background:'var(--backdrop)', display:'flex', alignItems:'center', justifyContent:'center', zIndex:70 }}>
          <div onClick={e => e.stopPropagation()}
            style={{ background:'var(--surface)', borderRadius:'calc(12px * var(--radius-factor, 1))', padding:'20px 22px', width:300, maxWidth:'90%', boxShadow:'var(--shadow-modal)' }}>
            <div className="text-sm" style={{ fontWeight:600, color:'var(--fg)', marginBottom:6 }}>Download all files?</div>
            <div className="text-sm" style={{ color:'var(--fg-faint)', marginBottom:16 }}>This will download {files.length} files.</div>
            <div style={{ display:'flex', justifyContent:'flex-end', gap:8 }}>
              <button onClick={() => setConfirmDownloadAll(false)}
                style={{ padding:'7px 14px', borderRadius:'calc(8px * var(--radius-factor, 1))', border:'1px solid var(--line)', background:'var(--surface)', color:'var(--fg)', fontWeight:500, cursor:'pointer' }} className="text-sm">Cancel</button>
              <button onClick={doDownloadAll}
                style={{ padding:'7px 14px', borderRadius:'calc(8px * var(--radius-factor, 1))', border:'none', background:ACCENT, color:'var(--accent-fg)', fontWeight:600, cursor:'pointer', display:'inline-flex', alignItems:'center', gap:6 }} className="text-sm"><Download size={14}/> Download all</button>
            </div>
          </div>
        </div>
      )}

      {/* Card */}
      <div ref={cardRef} className="relative rounded-2xl shadow-modal flex flex-col"
        style={cardSize.w
          ? { width: cardSize.w, height: cardSize.h, overflow: 'hidden', background: 'var(--surface)' }
          : { width: '100%', maxWidth: 640, maxHeight: '80vh', background: 'var(--surface)' }}
        onDragOver={!readOnly ? (e => { e.preventDefault(); setDragOver(true); }) : undefined}
        onDragLeave={!readOnly ? (e => { if (!e.currentTarget.contains(e.relatedTarget)) setDragOver(false); }) : undefined}
        onDrop={!readOnly ? (e => { e.preventDefault(); setDragOver(false); doUpload(e.dataTransfer.files); }) : undefined}>
        {/* Drop overlay */}
        {!readOnly && dragOver && (
          <div style={{ position:'absolute', inset:0, zIndex:200, borderRadius:'calc(16px * var(--radius-factor, 1))',
                        background: atLimit ? 'rgba(239,68,68,0.10)' : 'rgb(var(--accent-tint-rgb) / 0.10)',
                        border:'2px dashed ' + (atLimit ? 'var(--danger)' : ACCENT),
                        display:'flex', alignItems:'center', justifyContent:'center',
                        pointerEvents:'none' }}>
            <span className="text-sm" style={{ fontWeight:600, color: atLimit ? 'var(--danger)' : ACCENT }}>
              {atLimit ? `Limit reached: ${files.length}/${maxFiles} files` : 'Drop files to upload'}
            </span>
          </div>
        )}

        {/* ─ Header ─ */}
        <div style={{ display:'flex', alignItems:'center', gap:10,
                      padding:'14px 18px', borderBottom:'1px solid var(--surface-2)', flexShrink:0 }}>
          {/* title + count */}
          <div style={{ flex:1, minWidth:0 }}>
            <span className="text-sm font-semibold text-fg">{title}</span>
            <span className="text-xs" style={{ color: atLimit ? ACCENT : 'var(--fg-muted)', marginLeft:8, fontWeight: atLimit ? 600 : 400 }}>
              {maxFiles != null
                ? `${files.length} / ${maxFiles} file${maxFiles !== 1 ? 's' : ''}${atLimit ? ' · Limit reached' : ''}`
                : `${files.length} file${files.length !== 1 ? 's' : ''}`}
            </span>
          </div>

          {/* view toggle */}
          <div style={{ display:'flex', gap:2, background:'var(--surface-2)',
                        borderRadius:'calc(8px * var(--radius-factor, 1))', padding:2 }}>
            {['list','thumbs'].map(m => (
              <button key={m} onClick={() => setViewMode(m)} title={m === 'list' ? 'List view' : 'Thumbnails'}
                style={{
                  display:'flex', alignItems:'center', justifyContent:'center',
                  width:28, height:28, borderRadius:'calc(8px * var(--radius-factor, 1))',
                  border:'none', cursor:'pointer',
                  background: viewMode === m ? 'var(--surface)' : 'transparent',
                  color: viewMode === m ? 'var(--fg)' : 'var(--fg-faint)',
                  boxShadow: viewMode === m ? 'var(--shadow-card)' : 'none',
                }}>
                {m === 'list'
                  ? <List size={14} />
                  : <LayoutGrid size={14} />
                }
              </button>
            ))}
          </div>

          {/* sort dropdown */}
          {files.length > 1 && (
            <div style={{ position:'relative' }}>
              <button
                onClick={() => setSortOpen(v => !v)}
                title="Sort"
                style={{
                  display:'flex', alignItems:'center', gap:3,
                  height:28, padding:'0 7px', borderRadius:'calc(8px * var(--radius-factor, 1))',
                  border: sortKey ? '1px solid '+ACCENT : '1px solid var(--line)',
                  background: sortKey ? 'var(--accent-bg)' : 'var(--surface)',
                  color: sortKey ? ACCENT : 'var(--fg-faint)',
                  cursor:'pointer',
                }}>
                {sortKey
                  ? (() => { const opt = SORT_OPTIONS.find(o => o.key === sortKey); return opt ? <opt.Icon size={14}/> : null; })()
                  : <ArrowUpDown size={14}/>
                }
                {sortKey && (sortDir === 'asc' ? <ChevronUp size={12}/> : <ChevronDown size={12}/>)}
              </button>

              {sortOpen && (
                <>
                  <div style={{ position:'fixed', inset:0, zIndex:99 }} onClick={() => setSortOpen(false)}/>
                  <div style={{
                    position:'absolute', top:'calc(100% + 4px)', right:0,
                    background:'var(--surface)', border:'1px solid var(--line)',
                    borderRadius:'calc(8px * var(--radius-factor, 1))', boxShadow:'var(--shadow-menu)',
                    zIndex:100, minWidth:130, overflow:'hidden',
                  }}>
                    {SORT_OPTIONS.map(({ key, label, Icon }) => {
                      const isActive = sortKey === key;
                      return (
                        <button key={key} onClick={() => handleSortClick(key)}
                          style={{
                            display:'flex', alignItems:'center', gap:8,
                            width:'100%', padding:'8px 12px',
                            background: isActive ? 'var(--accent-bg)' : 'var(--surface)',
                            border:'none', cursor:'pointer',
                            color: isActive ? ACCENT : 'var(--fg)',
                          }}>
                          <Icon size={14}/>
                          <span className="text-sm" style={{ flex:1 }}>{label}</span>
                          {isActive && (sortDir === 'asc' ? <ChevronUp size={12}/> : <ChevronDown size={12}/>)}
                        </button>
                      );
                    })}
                    {sortKey && (
                      <button
                        onClick={() => { setSortKey(null); setSortDir('asc'); setSortOpen(false); }}
                        style={{
                          display:'flex', alignItems:'center', gap:8,
                          width:'100%', padding:'7px 12px',
                          borderTop:'1px solid var(--surface-2)',
                          background:'var(--surface)', border:'none', cursor:'pointer',
                          color:'var(--fg-muted)',
                        }} className="text-xs">
                        Clear sort
                      </button>
                    )}
                  </div>
                </>
              )}
            </div>
          )}

          {/* delete all (editable only) */}
          {!readOnly && files.length > 0 && (
            <>
              <ConfirmDelete
                variant="icon"
                armed={confirmDeleteAll}
                onArmedChange={setConfirmDeleteAll}
                label="Delete all"
                confirmLabel="Click again to delete all"
                onConfirm={handleDeleteAll}
                style={{ padding: 4, lineHeight: 0, display: 'flex', alignItems: 'center' }}
              />
            </>
          )}

          {/* download all */}
          {files.length > 1 && (
            <button
              title="Download all"
              onClick={() => setConfirmDownloadAll(true)}
              style={{ background:'none', border:'none', cursor:'pointer',
                       color:'var(--fg-faint)', padding:4, lineHeight:0, display:'flex',
                       alignItems:'center', gap:3, fontWeight:500 }} className="text-2xs">
              <Download size={14}/> All
            </button>
          )}

          {/* close */}
          <button onClick={onClose}
            style={{ background:'none', border:'none', cursor:'pointer',
                     color:'var(--fg-faint)', padding:4, lineHeight:0 }}>
            <X size={16} />
          </button>
        </div>

        {/* ─ Body ─ */}
        <div style={{ flex:1, overflowY:'auto', padding:'12px 18px' }}>
          {files.length === 0 && (
            <div className="text-sm" style={{ textAlign:'center', color:'var(--fg-muted)',
                          padding:'40px 0' }}>No files</div>
          )}

          {/* List view */}
          {viewMode === 'list' && sortedFiles.map((f, i) => (
            <ModalListRow key={(f.name || '') + '-' + i} file={f} fresh={!!fresh[f.name]} readOnly={readOnly} onDelete={() => handleDelete(files.indexOf(f))} onPreview={() => setPreviewIdx(i)}/>
          ))}

          {/* Thumbs view */}
          {viewMode === 'thumbs' && (
            <div style={{ display:'flex', flexWrap:'wrap', gap:16, paddingTop:4, alignItems:'flex-start' }}>
              {sortedFiles.map((f, i) => (
                <ThumbBox key={(f.name || '') + '-' + i} file={f} fresh={!!fresh[f.name]} readOnly={readOnly} onDelete={() => handleDelete(files.indexOf(f))} onPreview={() => setPreviewIdx(i)}/>
              ))}
            </div>
          )}
        </div>

        {/* ─ Footer (editable only) ─ */}
        {!readOnly && (
          <div style={{ padding:'10px 18px', borderTop:'1px solid var(--surface-2)',
                        display:'flex', alignItems:'center', gap:10, flexShrink:0 }}>
            <input
              ref={fileInputRef}
              type="file"
              multiple
              style={{ display:'none' }}
              onChange={handleUpload}
            />
            {uploadErr
              ? <span className="text-xs" style={{ color:'var(--danger)', flex:1,
                               overflow:'hidden', textOverflow:'ellipsis', whiteSpace:'nowrap' }}>
                  {uploadErr}
                </span>
              : <span className="text-2xs" style={{ color:'var(--fg-faint)', flex:1, userSelect:'none' }}>
                  Drop files or click ↑ to upload
                </span>
            }
            <button
              onClick={() => { if (!atLimit) setSourceOpen(true); }}
              disabled={uploading || atLimit}
              title={atLimit ? `Limit reached: ${files.length}/${maxFiles} files` : 'Add attachment'}
              style={{
                display:'flex', alignItems:'center', justifyContent:'center',
                width:30, height:30, borderRadius:'calc(8px * var(--radius-factor, 1))',
                background:'none', color: (uploading || atLimit) ? 'var(--fg-faint)' : ACCENT,
                border:'none', cursor: (uploading || atLimit) ? 'not-allowed' : 'pointer', marginLeft:'auto',
              }}>
              {
                uploading
                  ? <Loader2 size={14} className="animate-spin" />
                  : <Upload size={14} />
              }
            </button>
          </div>
        )}
        {/* Resize handle */}
        <ResizeHandle onPointerDown={startResize} />
      </div>
    </div>
    {sourceOpen && !readOnly && (
      <AttachmentSourceModal
        onClose={() => setSourceOpen(false)}
        onFiles={doUpload}
        onUrl={doUploadFromUrl}
        uploading={uploading} progress={uploadProgress}
        error={uploadErr}
      />
    )}
    </>
  );
}
