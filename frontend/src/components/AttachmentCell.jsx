// SPDX-License-Identifier: AGPL-3.0-or-later
// components/AttachmentCell.jsx
// Attachment cell renderer.
// displayMode: 'thumbnails' | 'list'
// Click per-file → opens URL in new tab.
// Hover → expand button (Maximize2) → onOpen() → AttachmentModal.
// editable + drag files over cell → onDrop(fileList) → parent uploads.
import { useState } from 'react';
import { ACCENT } from '../constants';
import portal from '../utils/portal';
import { Image as ImageIcon, FileText, FileSpreadsheet, FileType, File, Maximize2, Download, Trash2 } from 'lucide-react';
import FilePreviewModal from './FilePreviewModal';
import { useAttachmentThumb, imageProxyUrl, fileTokenQS, thumbTooBigMb } from '../utils/attachmentThumb.js';
import useThumbGate from '../utils/thumbGate.js';
import { isPictureFile } from '../utils/pictureFile';   // T2536

const EXT_CAT = {
  jpg:'image', jpeg:'image', png:'image', gif:'image',
  webp:'image', svg:'image', heic:'image', bmp:'image', tiff:'image',
  pdf:'pdf',
  doc:'word',  docx:'word',  odt:'word',
  xls:'excel', xlsx:'excel', csv:'excel',
  ppt:'ppt',   pptx:'ppt',
  zip:'archive', rar:'archive', '7z':'archive', gz:'archive',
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

function extOf(file) { return (file.visible_name || file.name || '').split('.').pop().toLowerCase(); }
function catOf(file) { return EXT_CAT[extOf(file)] || 'other'; }
function fmtSize(bytes) {
  if (!bytes) return '';
  if (bytes < 1024)       return `${bytes} B`;
  if (bytes < 1024*1024)  return `${(bytes/1024).toFixed(0)} KB`;
  return `${(bytes/(1024*1024)).toFixed(1)} MB`;
}

function doDownload(file) {
  // Always route through the /api/file proxy with an explicit &filename so the
  // backend sets Content-Disposition to the visible name. Using file.url (raw
  // Baserow storage, cross-origin) makes the browser ignore a.download and save
  // the hashed internal name instead.
  const label = file.visible_name || file.name || 'File';
  const url =
    '/api/file?name=' + encodeURIComponent(file.name) +
    '&filename=' + encodeURIComponent(label) +
    '&mime_type=' + encodeURIComponent(file.mime_type || '') +
    fileTokenQS(file);
  const a = document.createElement('a');
  a.href = url; a.download = label; a.target = '_blank';
  document.body.appendChild(a); a.click(); document.body.removeChild(a);
}

function FileIcon({ cat, size = 14 }) {
  if (cat === 'image')  return <ImageIcon        size={size} />;
  if (cat === 'pdf')    return <FileText         size={size} />;
  if (cat === 'excel')  return <FileSpreadsheet  size={size} />;
  if (cat === 'word')   return <FileType         size={size} />;
  return <File size={size} />;
}

// The tile for a file whose preview cannot exist because the source is over the render
// cap. It is a STATED reason, not an inferred one: thumbTooBigMb() answers from the
// attachment's own `size`, so nothing here guesses. Every other empty tile (renderer
// down, not warmed yet, source gone) keeps the plain icon -- from the browser those are
// indistinguishable, and a confident wrong reason is worse than none. [T1294]
//
// Wording is fixed at three lines because the tile is as small as ~24px in a dense grid
// row: the icon always shows, the extension shows from ~40px, the sentence from ~72px,
// and the full text always rides in the title tooltip.
function TooBigTile({ file, capMb, w, h, onClick, bg, fg }) {
  const ext = extOf(file);
  const mb = typeof file.size === 'number' ? (file.size / (1024 * 1024)).toFixed(1) : null;
  return (
    <div onClick={onClick} className="edablo-thumb-box"
      title={`${file.visible_name || file.name} — preview unavailable, file too big`
        + `${mb ? ` (${mb} MB` : ' ('}, limit ${capMb} MB)`}
      style={{
        height: h, width: w, maxWidth: '100%', flexShrink: 0, cursor: 'pointer',
        borderRadius: 'calc(8px * var(--radius-factor, 1))', border: '1px dashed var(--line)',
        background: bg, color: fg, display: 'flex', flexDirection: 'column',
        alignItems: 'center', justifyContent: 'center', gap: 2, padding: 2, overflow: 'hidden',
      }}>
      <FileIcon cat={catOf(file)} size={Math.min(h * 0.28, 20)} />
      {h >= 40 && (
        <span style={{ fontSize: Math.max(9, h * 0.13), /* edablo-lint-allow-font (dynamic scale) */ fontWeight: 600, lineHeight: 1 }}>.{ext}</span>
      )}
      {h >= 72 && (
        <span style={{ fontSize: Math.max(9, h * 0.10), /* edablo-lint-allow-font (dynamic scale) */ lineHeight: 1.15, textAlign: 'center', opacity: 0.85, padding: '0 4px' }}>
          Preview unavailable<br />file too big
        </span>
      )}
    </div>
  );
}

// T2531: a picture the server could not give (404) leaves the file's icon, not an empty box.
function useThumbOrIcon(url) {
  const [failedUrl, setFailedUrl] = useState(null);
  return [url === failedUrl ? null : url, () => setFailedUrl(url)];
}

function Thumb({ file, sizePx, onClick }) {
  const isImage  = isPictureFile(file);
  const [thumbUrl, onThumbFailed] = useThumbOrIcon(useAttachmentThumb(file)
    || (isImage ? imageProxyUrl(file, sizePx) : null));
  // T1004: the box mounts now, the request waits for the row to prove it was
  // looked at rather than scrolled past.
  const [thumbReady, onThumbSettled] = useThumbGate(thumbUrl);
  const cat        = catOf(file);
  const { bg, fg } = CAT_COLOR[cat];
  const ext        = extOf(file);
  // Natural-ratio thumbnails: fixed HEIGHT, width follows the file's own aspect
  // (landscape PDF -> wide tile, portrait -> narrow). minWidth keeps a stable
  // footprint before the image loads; maxWidth caps pathologically wide files
  // (letterboxed via object-fit). Icon placeholder keeps the old A4 box (no
  // natural ratio to follow).
  const CARD_RATIO = 1 / Math.sqrt(2);
  const thumbH = sizePx;
  const thumbW = Math.round(thumbH * CARD_RATIO);
  const tooBigMb = thumbTooBigMb(file);
  if (tooBigMb) return (
    <TooBigTile file={file} capMb={tooBigMb} w={thumbW} h={thumbH} onClick={onClick} bg={bg} fg={fg} />
  );
  if (thumbUrl) return (
    <div onClick={onClick} title={file.visible_name || file.name} className="edablo-thumb-box" style={{
      height: thumbH, width: 'fit-content', minWidth: Math.round(thumbH * 0.5),
      maxWidth: '100%', borderRadius: 'calc(8px * var(--radius-factor, 1))', flexShrink: 0,
      border: '1px solid var(--line)', cursor:'pointer',
      background: 'var(--surface-2)', overflow: 'hidden',
      display:'flex', alignItems:'center', justifyContent:'center',
    }}>
      {thumbReady && <img key={thumbUrl} src={thumbUrl} alt="" decoding="async" className="edablo-thumb-img"
        style={{ height:'100%', width:'auto', maxWidth: Math.round(thumbH * 10), objectFit:'contain', display:'block' }}
        onLoad={onThumbSettled}
        onError={() => { onThumbSettled(); onThumbFailed(); }} />}
    </div>
  );
  return (
    <div onClick={onClick} title={file.visible_name || file.name} className="edablo-thumb-box" style={{
      height:thumbH, width:thumbW, maxWidth:'100%', borderRadius:'calc(8px * var(--radius-factor, 1))', border:'1px solid var(--line)',
      background:bg, color:fg, display:'flex', flexDirection:'column',
      alignItems:'center', justifyContent:'center', gap:2, flexShrink:0,
      cursor:'pointer',
    }}>
      <FileIcon cat={cat} size={Math.min(thumbH*0.4, 24)}/>
      <span style={{ fontSize:Math.max(9, thumbH*0.16), /* edablo-lint-allow-font (dynamic scale) */ fontWeight:600, lineHeight:1 }}>.{ext}</span>
    </div>
  );
}

// Thumb with hover strip for multiRow record-layout read mode
function ThumbLayout({ file, sizePx, onClick, readOnly, onDelete, showFileName=false }) {
  const [hov, setHov] = useState(false);
  const isImage = isPictureFile(file);
  const [thumbUrl, onThumbFailed] = useThumbOrIcon(useAttachmentThumb(file)
    || (isImage ? imageProxyUrl(file, sizePx) : null));
  const [thumbReady, onThumbSettled] = useThumbGate(thumbUrl);   // T1004
  const cat = catOf(file); const { bg, fg } = CAT_COLOR[cat];
  // Natural-ratio variant (see Thumb above): fixed height, image-driven width.
  // The <img> is IN FLOW (not absolute) so the box hugs it; the hover strip
  // stays an absolute overlay at the bottom. Wrapper is a flex column so the
  // filename caption (width:0 + minWidth:100%) matches the image width without
  // widening the tile. Icon placeholder keeps the old A4 box.
  const R = 1 / Math.sqrt(2); const tH = sizePx; const tW = Math.round(tH * R);
  // Same stated reason as Thumb above, kept inside this variant's own box so the hover
  // strip (download/delete) still works on a file we cannot preview. [T1294]
  const tooBigMb = thumbTooBigMb(file);
  return (
    <div style={{ position: 'relative', flexShrink: 0, maxWidth: '100%', display: 'flex', flexDirection: 'column', alignItems: 'center' }}
      onMouseEnter={() => setHov(true)} onMouseLeave={() => setHov(false)}
    >
      <div onClick={onClick} className="edablo-thumb-box"
        title={tooBigMb
          ? `${file.visible_name || file.name} — preview unavailable, file too big (limit ${tooBigMb} MB)`
          : (file.visible_name || file.name)}
        style={{
        height: tH, maxWidth: '100%', borderRadius: 'calc(8px * var(--radius-factor, 1))', cursor: 'pointer',
        border: tooBigMb ? '1px dashed var(--line)' : '1px solid var(--line)', overflow: 'hidden', position: 'relative',
        ...(thumbUrl
          ? { width: 'fit-content', minWidth: Math.round(tH * 0.5), background: 'var(--surface-2)',
              display: 'flex', alignItems: 'center', justifyContent: 'center' }
          : { width: tW, background: bg, color: fg, display: 'flex', flexDirection: 'column',
              alignItems: 'center', justifyContent: 'center', gap: 2 }),
      }}>
        {thumbUrl && thumbReady && <img key={thumbUrl} src={thumbUrl} alt="" decoding="async" className="edablo-thumb-img" style={{ height:'100%', width:'auto', maxWidth: Math.round(tH * 10), objectFit:'contain', display:'block' }} onLoad={onThumbSettled} onError={() => { onThumbSettled(); onThumbFailed(); }} />}
        {!thumbUrl && <><FileIcon cat={cat} size={Math.min(tH*(tooBigMb?0.28:0.4),24)}/><span style={{fontSize:Math.max(9,tH*0.16), /* edablo-lint-allow-font (dynamic scale) */ fontWeight:600,lineHeight:1}}>.{extOf(file)}</span>
          {tooBigMb && tH >= 72 && <span style={{fontSize:Math.max(9,tH*0.10), /* edablo-lint-allow-font (dynamic scale) */ lineHeight:1.15,textAlign:'center',opacity:0.85,padding:'0 4px'}}>Preview unavailable<br />file too big</span>}</>}
        {hov && (
          <div style={{ position: 'absolute', bottom: 0, left: 0, right: 0, background: 'rgba(0,0,0,0.6)',
            display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 6, padding: '4px' }}>
            <button onMouseDown={e=>e.stopPropagation()} onClick={e=>{e.stopPropagation();doDownload(file);}} title="Download" style={{color:'white',lineHeight:0,background:'none',border:'none',cursor:'pointer',padding:0}}><Download size={12}/></button>
            {!readOnly && onDelete && <button onMouseDown={e=>e.stopPropagation()} onClick={e=>{e.stopPropagation();onDelete();}} title="Delete" style={{color:'#fca5a5',lineHeight:0,background:'none',border:'none',cursor:'pointer',padding:0}}><Trash2 size={12}/></button>}
          </div>
        )}
      </div>
      {showFileName && (
        <span className="text-2xs" style={{color:'var(--fg-muted)',width:0,minWidth:'100%',lineHeight:'12px',textAlign:'center',display:'block',wordBreak:'break-all',overflowWrap:'break-word'}}>
          {file.visible_name||file.name}
        </span>
      )}
    </div>
  );
}

function MoreBadge({ n }) {
  return (
    <span className="text-2xs" style={{ fontWeight:600, color:'var(--fg-faint)', whiteSpace:'nowrap', flexShrink:0 }}>+{n}</span>
  );
}

// DropOverlay is defined inline inside AttachmentCell (T26: it needs to read the
// per-field maxFiles cap from component scope to switch to a "Limit reached" state).

export default function AttachmentCell({
  files = [], rowPx = 40,
  displayMode = 'thumbnails',
  onOpen, readOnly = false,
  editable = false, onDrop,
  multiRow = false,
  grow = false,
  thumbPx: thumbPxProp = null,
  showFileName = false,
  maxFiles = null,
  valueAlign = 'left',
  // Height (px) of the EMPTY state in grow (Auto height) mode -- see the twin prop
  // on AttachmentEditorInline. With height:'auto' and no files the wrapper collapsed
  // to 0px, so a read-only viewer of an empty attachment field saw the label sitting
  // on nothing. Fed with the shared FIELD_CONTROL_MIN_H so it matches a one-line
  // control at the same value size. Fixed height mode keeps height:100%.
  emptyMinH = 0,
}) {
  const [hovered,    setHovered]    = useState(false);
  const [previewIdx, setPreviewIdx] = useState(null);
  const [dragOver, setDragOver] = useState(false);

  // T26: per-field upload cap. Existing files over the cap are still shown
  // (read-only over limit); only NEW uploads are blocked.
  const atLimit = maxFiles != null && files.length >= maxFiles;

  const handleDragOver  = e => { e.preventDefault(); setDragOver(true); };
  const handleDragLeave = ()  => setDragOver(false);
  const handleDrop      = e  => {
    e.preventDefault();
    setDragOver(false);
    if (atLimit) return;                       // T26: block drop over the cap
    const dropped = Array.from(e.dataTransfer.files);
    if (dropped.length && onDrop) onDrop(dropped);
  };

  // Inline so it can read atLimit / maxFiles from scope (see comment above the import block).
  const DropOverlay = () => (
    <div style={{
      position:'absolute', inset:0, zIndex:8,
      background: atLimit ? 'rgba(239,68,68,0.10)' : 'rgb(var(--accent-tint-rgb) / 0.13)',
      border:'2px dashed ' + (atLimit ? '#ef4444' : ACCENT),
      borderRadius:'calc(8px * var(--radius-factor, 1))',
      display:'flex', alignItems:'center', justifyContent:'center',
      pointerEvents:'none',
    }}>
      <span className="text-2xs" style={{ fontWeight:600, color: atLimit ? '#ef4444' : ACCENT }}>
        {atLimit ? `Limit reached: ${files.length}/${maxFiles} files` : 'Drop to upload'}
      </span>
    </div>
  );

  const previewModal = previewIdx !== null
    ? portal(<FilePreviewModal files={files} initialIndex={previewIdx} onClose={() => setPreviewIdx(null)} />, document.body)
    : null;

  const wrapperProps = {
    style: { position:'relative', height: grow ? 'auto' : '100%', width:'100%' },
    onMouseEnter: () => setHovered(true),
    onMouseLeave: () => setHovered(false),
    ...(editable ? { onDragOver: handleDragOver, onDragLeave: handleDragLeave, onDrop: handleDrop } : {}),
  };

  const expandBtn = hovered && onOpen ? (
    <button
      onClick={e => { e.stopPropagation(); onOpen(); }}
      title="Expand"
      style={{
        position:'absolute', top:0, right:0, bottom:0, width:18, zIndex:10,
        display:'flex', alignItems:'center', justifyContent:'center',
        background:'none', border:'none', padding:0,
        cursor:'pointer', lineHeight:0,
        color:'var(--fg-faint)', transition:'opacity 0.1s',
      }}>
      <Maximize2 size={12} />
    </button>
  ) : null;

  if (!files.length) return (
    <div {...wrapperProps} style={{ ...wrapperProps.style, ...(grow && emptyMinH ? { minHeight: emptyMinH } : {}) }}>
      <span className="text-xs" style={{ color:'var(--line-2)', padding:'0 6px' }} />
      {dragOver && <DropOverlay />}
      {previewModal}
    </div>
  );

  const mode = displayMode;
  const thumbSizePx = thumbPxProp ?? (rowPx - 8);
  // VALUE ALIGN -> flex justify for thumbnail rows (list mode is full-width, left only)
  const thumbJustify = valueAlign === 'center' ? 'center' : valueAlign === 'right' ? 'flex-end' : 'flex-start';

  // ── List mode ──────────────────────────────────────────────────
  if (mode === 'list') {
    // As many rows as fit: same line count as the row-height label / text columns.
    const maxVisible = multiRow ? files.length : Math.max(1, Math.floor((rowPx - 12) / 20));
    const visible    = files.slice(0, maxVisible);
    const overflow   = files.length - maxVisible;
    return (
      <div {...wrapperProps}>
        <div style={{
          display:'flex', flexDirection:'column', justifyContent:'flex-start',
          // T982: in a grid cell the vertical inset comes from cellBox() on the
          // wrapper, so adding it again here would double it and clip the last row.
          height: grow ? 'auto' : '100%', width:'100%', padding: grow ? '2px 0' : 0,
          overflow: grow ? 'visible' : 'hidden', boxSizing:'border-box', gap:1, fontFamily:'inherit',
        }}>
          {visible.map((f, i) => {
            const isLast = overflow > 0 && i === visible.length - 1;
            const cat    = catOf(f);
            const { fg } = CAT_COLOR[cat];
            const label  = f.visible_name || f.name || 'File';
            const size   = fmtSize(f.size);
            return (
              <div key={i} onClick={e => { e.stopPropagation(); setPreviewIdx(i); }}
                className="group/attfile"
                style={{ display:'flex', alignItems:'center', gap:5, minWidth:0, overflow:'hidden',
                         lineHeight:'18px', cursor:'pointer' }}>
                <span style={{ color:fg, flexShrink:0 }}><FileIcon cat={cat} size={12}/></span>
                <span title={label} className="text-xs" style={{ flex:1, minWidth:0, color:'var(--fg-2)',
                               overflow:'hidden', textOverflow:'ellipsis', whiteSpace:'nowrap' }}>
                  {label}
                </span>
                {isLast
                  ? <span className="text-2xs" style={{ color:'var(--fg-faint)', flexShrink:0, fontWeight:600 }}>+{overflow}</span>
                  : size && <span className="text-2xs" style={{ color:'var(--fg-faint)', flexShrink:0 }}>{size}</span>}
                  {/* T758: named group -- a bare `group-hover:` here had NO local
                      group at all, so the only ancestor carrying one was the canvas
                      <section>, and every Download in the sheet lit up together. */}
                  <button onMouseDown={e=>e.stopPropagation()} onClick={e=>{e.stopPropagation();doDownload(f);}} title="Download" className="opacity-0 pointer-events-none group-hover/attfile:opacity-100 group-hover/attfile:pointer-events-auto focus-visible:opacity-100 focus-visible:pointer-events-auto [@media(hover:none)]:opacity-100 [@media(hover:none)]:pointer-events-auto text-fg-faint hover:text-fg p-0.5 rounded-lg flex-shrink-0" style={{lineHeight:0}}><Download size={12}/></button>
              </div>
            );
          })}
        </div>
        {expandBtn}
        {dragOver && <DropOverlay />}
        {previewModal}
      </div>
    );
  }

  // ── Thumbnails mode ────────────────────────────────────────────
  if (multiRow) {
    return (
      <div {...wrapperProps}>
        <div style={{
          display:'flex', flexWrap:'wrap', alignContent:'flex-start', justifyContent:thumbJustify, gap:4,
          height: grow ? 'auto' : '100%', width:'100%', padding: grow ? '4px 0' : 0,   // T982: see the list-mode note
          overflowY: grow ? 'visible' : 'auto', boxSizing:'border-box', fontFamily:'inherit',
        }}>
          {files.map((f, i) => <ThumbLayout key={i} file={f} sizePx={thumbSizePx} showFileName={showFileName} onClick={e => { e.stopPropagation(); setPreviewIdx(i); }} readOnly={readOnly} onDelete={!readOnly && onDrop ? undefined : undefined} />)}
        </div>
        {expandBtn}
        {dragOver && <DropOverlay />}
        {previewModal}
      </div>
    );
  }
  const maxVisible = 4;
  const visible    = files.slice(0, maxVisible);
  const overflow   = files.length - maxVisible;
  return (
    <div {...wrapperProps}>
      <div style={{
        display:'flex', alignItems:'flex-start', justifyContent:thumbJustify, gap:4,
        height:'100%', width:'100%', padding: grow ? '4px 0' : 0,   // T982: see the list-mode note
        overflow:'hidden', boxSizing:'border-box', fontFamily:'inherit',
      }}>
        {visible.map((f, i) => <Thumb key={i} file={f} sizePx={thumbSizePx} onClick={e => { e.stopPropagation(); setPreviewIdx(i); }} />)}
        {overflow > 0 && <MoreBadge n={overflow} />}
      </div>
      {expandBtn}
      {dragOver && <DropOverlay />}
      {previewModal}
    </div>
  );
}
