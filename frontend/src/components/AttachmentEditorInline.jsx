// SPDX-License-Identifier: AGPL-3.0-or-later
// components/AttachmentEditorInline.jsx v3
// Inline attachment editor for field widgets in the record layout (editable mode).
// Entire container = drop zone. No separate upload bar.
// Upload trigger exposed via ref.triggerUpload() so parent header can call it.
// Hover strip (thumbnails) and row actions (list): Download + Trash (w/ confirm) + Rename.
import { splitBySize, sizeNote, noRoom } from '../utils/fileSizeLimits.js';   // T2705
import { useState, useRef, forwardRef, useImperativeHandle } from 'react';
import { ACCENT } from '../constants';
import portal from '../utils/portal';
import { DndContext, closestCenter } from '@dnd-kit/core';
import useDndSensors from '../hooks/useDndSensors';
import { SortableContext, useSortable, verticalListSortingStrategy, rectSortingStrategy } from '@dnd-kit/sortable';
import { CSS } from '@dnd-kit/utilities';
import { GripVertical, Download, Trash2, Pencil, Loader2 } from 'lucide-react';
import FilePreviewModal from './FilePreviewModal';
import { useAttachmentThumb, imageProxyUrl, fileTokenQS } from '../utils/attachmentThumb.js';
import { apiFetch } from '../api/client';
import { loginHref } from '../state/loginReturn';   // T1957
import { uploadFileUrl, uploadFromUrlUrl, uploadError, uploadProgressText } from '../utils/uploadTarget.js';   // T1556
import { clipboardFilesWithTimestamp } from '../utils/clipboardFiles.js';
import AttachmentSourceModal from './AttachmentSourceModal';
import { useFlashCells } from '../hooks/useFlashCells';
import { failedUploadNote, FRESH_MS } from '../utils/uploadTarget.js';   // T1959
import { isPictureFile } from '../utils/pictureFile';   // T2536

const EXT_CAT = {
  jpg:'image',jpeg:'image',png:'image',gif:'image',
  webp:'image',svg:'image',heic:'image',bmp:'image',tiff:'image',
  pdf:'pdf',doc:'word',docx:'word',odt:'word',
  xls:'excel',xlsx:'excel',csv:'excel',ppt:'ppt',pptx:'ppt',
  zip:'archive',rar:'archive','7z':'archive',gz:'archive',
  mp4:'video',mov:'video',avi:'video',webm:'video',
  mp3:'audio',wav:'audio',ogg:'audio',
};
const CAT_COLOR = {
  image:{bg:'#e0f2fe',fg:'#0369a1'},pdf:{bg:'#fee2e2',fg:'#b91c1c'},
  word:{bg:'#dbeafe',fg:'#1d4ed8'},excel:{bg:'#dcfce7',fg:'#15803d'},
  ppt:{bg:'#ffedd5',fg:'#c2410c'},archive:{bg:'#fef9c3',fg:'#854d0e'},
  video:{bg:'#ede9fe',fg:'#7c3aed'},audio:{bg:'#fce7f3',fg:'#9d174d'},
  other:{bg:'var(--surface-2)',fg:'var(--fg-2)'},
};
function extOf(f) { return (f.visible_name||f.name||'').split('.').pop().toLowerCase(); }
function catOf(f) { return EXT_CAT[extOf(f)]||'other'; }
function fmtSize(b) {
  if(!b)return '';
  if(b<1024)return b+' B';
  if(b<1048576)return Math.round(b/1024)+' KB';
  return (b/1048576).toFixed(1)+' MB';
}
function doDownload(file) {
  // Route through /api/file proxy with explicit &filename so Content-Disposition
  // carries the visible name (not the hashed Baserow storage name). See AttachmentCell.
  const label=file.visible_name||file.name||'File';
  const url='/api/file?name='+encodeURIComponent(file.name)+'&filename='+encodeURIComponent(label)+'&mime_type='+encodeURIComponent(file.mime_type||'')+fileTokenQS(file);
  const a=document.createElement('a');
  a.href=url;a.download=label;a.target='_blank';
  document.body.appendChild(a);a.click();document.body.removeChild(a);
}

// ── List row ─────────────────────────────────────────────────────────
function SortableRow({file,id,fresh,onDelete,onPreview,onStartRename,renaming,renameDraft,onRenameChange,onRenameCommit,onRenameCancel,deleteConfirm,onDeleteConfirm,onDeleteCancel}) {
  const {attributes,listeners,setNodeRef,transform,transition,isDragging}=useSortable({id});
  const cat=catOf(file);const{fg}=CAT_COLOR[cat];
  const label=file.visible_name||file.name||'File';
  const size=fmtSize(file.size);
  return (
    <div ref={setNodeRef}
      style={{transform:CSS.Transform.toString(transform),transition,opacity:isDragging?0.4:1}}
      className={`flex items-center gap-1.5 px-1 py-1 rounded-lg hover:bg-surface-2 group/attrow min-w-0${fresh?' edablo-fresh':''}`}
      onMouseLeave={()=>{ if(deleteConfirm) onDeleteCancel(); }}
    >
      {/* T758: named group throughout this row -- the canvas <section> carries a bare
          `group`, so a bare `group-hover:` here revealed the handle and the actions on
          EVERY file at once. No pointer-events juggling on the drag handle: dnd-kit's
          listeners have to stay live for the pointer that is about to grab it. */}
      <span {...attributes} {...listeners} className="cursor-grab text-fg-faint opacity-0 group-hover/attrow:opacity-100 [@media(hover:none)]:opacity-100 flex-shrink-0"><GripVertical size={14}/></span>
      <span className="text-2xs" style={{color:fg,flexShrink:0,fontWeight:700,minWidth:22}}>{extOf(file).toUpperCase()}</span>
      {renaming ? (
        <input autoFocus className="flex-1 min-w-0 text-xs border border-accent rounded-lg px-1 py-0 outline-none bg-surface"
          value={renameDraft} onChange={e=>onRenameChange(e.target.value)}
          onBlur={onRenameCommit}
          onKeyDown={e=>{if(e.key==='Enter')onRenameCommit();if(e.key==='Escape')onRenameCancel();}}/>
      ) : (
        <>
          <span onClick={deleteConfirm?undefined:onPreview} className={`flex-1 min-w-0 text-xs truncate ${deleteConfirm?'text-fg-muted':'text-fg-2 cursor-pointer hover:text-accent'}`} title={label}>{label}</span>
          {size&&<span className="text-2xs text-fg-faint flex-shrink-0">{size}</span>}
          <div className={`flex items-center gap-0.5 flex-shrink-0 ${deleteConfirm?'opacity-100':'opacity-0 pointer-events-none group-hover/attrow:opacity-100 group-hover/attrow:pointer-events-auto focus-within:opacity-100 focus-within:pointer-events-auto [@media(hover:none)]:opacity-100 [@media(hover:none)]:pointer-events-auto'}`}>
            <button onMouseDown={e=>e.stopPropagation()} onClick={e=>{e.stopPropagation();doDownload(file);}} title="Download" className="p-0.5 rounded-lg hover:bg-surface-2 text-fg-faint hover:text-fg transition-colors"><Download size={12}/></button>
            <button onMouseDown={e=>e.stopPropagation()} onClick={e=>{e.stopPropagation();onStartRename();}} title="Rename" className="p-0.5 rounded-lg hover:bg-surface-2 text-fg-faint hover:text-fg transition-colors"><Pencil size={12}/></button>
            <button onMouseDown={e=>e.stopPropagation()} onClick={e=>{e.stopPropagation();deleteConfirm?onDelete():onDeleteConfirm();}} title={deleteConfirm?'Click again to delete':'Delete'} className={deleteConfirm?'p-0.5 rounded-lg bg-red-500 text-white hover:bg-red-600 transition-colors':'p-0.5 rounded-lg hover:bg-red-100 text-fg-faint hover:text-red-600 transition-colors'}><Trash2 size={12}/></button>
          </div>
        </>
      )}
    </div>
  );
}

// ── Thumbnail tile ─────────────────────────────────────────────────────────
function SortableThumb({file,id,fresh,thumbPx,showFileName,onDelete,onPreview,onStartRename,renaming,renameDraft,onRenameChange,onRenameCommit,onRenameCancel,deleteConfirm,onDeleteConfirm,onDeleteCancel}) {
  const [hov,setHov]=useState(false);
  const {attributes,listeners,setNodeRef,transform,transition,isDragging}=useSortable({id});
  const isImage=isPictureFile(file);
  const thumbUrl=useAttachmentThumb(file)
    || (isImage ? imageProxyUrl(file, thumbPx) : null);
  const cat=catOf(file);const{bg,fg}=CAT_COLOR[cat];
  // Natural-ratio tile: fixed height, width follows the image (AttachmentCell
  // parity). Icon placeholder keeps the A4 box (tW).
  const R=1/Math.sqrt(2);const tH=thumbPx;const tW=Math.round(tH*R);
  const showStrip=hov||renaming||deleteConfirm;
  return (
    <div ref={setNodeRef}
      style={{transform:CSS.Transform.toString(transform),transition,opacity:isDragging?0.4:1,flexShrink:0,maxWidth:'100%'}}
      className={`flex flex-col items-center gap-0.5${fresh?' edablo-fresh':''}`}
      onMouseEnter={()=>setHov(true)} onMouseLeave={()=>{setHov(false);if(deleteConfirm)onDeleteCancel();}}
    >
      <div {...attributes} {...listeners}
        className="edablo-thumb-box"
        onClick={()=>!renaming&&!deleteConfirm&&onPreview()}
        title={file.visible_name||file.name||''}
        style={{
          height:tH,maxWidth:'100%',borderRadius:'calc(8px * var(--radius-factor, 1))',cursor:renaming||deleteConfirm?'default':'pointer',
          border:'1px solid var(--line)',overflow:'hidden',position:'relative',flexShrink:0,
          ...(thumbUrl
            ? {width:'fit-content',minWidth:Math.round(tH*0.5),background:'var(--surface-2)',display:'flex',alignItems:'center',justifyContent:'center'}
            : {width:tW,background:bg,color:fg,display:'flex',flexDirection:'column',alignItems:'center',justifyContent:'center',gap:2}),
        }}
      >
        {thumbUrl&&<img key={thumbUrl} src={thumbUrl} alt="" loading="lazy" decoding="async" className="edablo-thumb-img" style={{height:'100%',width:'auto',maxWidth:Math.round(tH*10),objectFit:'contain',display:'block'}} onError={(e)=>{e.currentTarget.style.display='none';}} />}
        {!thumbUrl&&<span style={{fontSize:Math.max(9,tH*0.16), /* edablo-lint-allow-font (dynamic scale) */ fontWeight:700}}>.{extOf(file)}</span>}
        {showStrip&&(
          <div style={{
            position:'absolute',bottom:0,left:0,right:0,
            background:'rgba(0,0,0,0.65)',
            display:'flex',alignItems:'center',justifyContent:'center',
            gap:deleteConfirm?4:6,padding:'4px 4px',
          }}>
            {renaming ? (
              <input autoFocus
                className="text-2xs" style={{flex:1,padding:'1px 4px',borderRadius:'calc(3px * var(--radius-factor, 1))',border:'none',outline:'none',minWidth:0,background:'white',color:'#111'}} /* edablo-lint-allow-literal (white pill on the rgba(0,0,0,.65) caption bar, same in both themes) */ /* edablo-lint-allow-radius (micro element below the control step) */
                value={renameDraft} onChange={e=>onRenameChange(e.target.value)}
                onBlur={onRenameCommit}
                onKeyDown={e=>{if(e.key==='Enter')onRenameCommit();if(e.key==='Escape')onRenameCancel();}}
                onClick={e=>e.stopPropagation()}
              />
            ) : (
              <>
                <button onMouseDown={e=>e.stopPropagation()} onClick={e=>{e.stopPropagation();doDownload(file);}} title="Download" style={{color:'white',lineHeight:0,background:'none',border:'none',cursor:'pointer',padding:0}}><Download size={12}/></button>
                <button onMouseDown={e=>e.stopPropagation()} onClick={e=>{e.stopPropagation();deleteConfirm?onDelete():onDeleteConfirm();}} title={deleteConfirm?'Click again to delete':'Delete'} style={deleteConfirm?{color:'white',lineHeight:0,background:'#ef4444',border:'none',borderRadius:'calc(3px * var(--radius-factor, 1))',padding:'2px 4px',cursor:'pointer'}:{color:'#fca5a5',lineHeight:0,background:'none',border:'none',cursor:'pointer',padding:0}}><Trash2 size={12}/></button> {/* edablo-lint-allow-radius (micro element below the control step) */}
                <button onMouseDown={e=>e.stopPropagation()} onClick={e=>{e.stopPropagation();onStartRename();}} title="Rename" style={{color:'white',lineHeight:0,background:'none',border:'none',cursor:'pointer',padding:0}}><Pencil size={12}/></button>
              </>
            )}
          </div>
        )}
      </div>
      {showFileName&&(
        <span className="text-2xs" style={{color:'var(--fg-muted)',display:'block',width:0,minWidth:'100%',lineHeight:'12px',textAlign:'center',wordBreak:'break-all',overflowWrap:'break-word'}}>
          {file.visible_name||file.name||''}
        </span>
      )}
    </div>
  );
}

// ── Main (forwardRef exposes triggerUpload) ──────────────────────────────────────
const AttachmentEditorInline = forwardRef(function AttachmentEditorInline(
  // emptyMinH: height (px) of the "Drop, paste, or click to add files" row when the
  // field has no files. It matters only in grow (Auto height) mode: there the outer
  // box is h-auto, so the empty state's flex-1 has nothing to stretch into and the
  // drop zone collapsed to the 16px line-height of its own hint text -- a hairline
  // strip that read as a rendering glitch next to the other fields. Fed with the
  // shared FIELD_CONTROL_MIN_H so an empty attachment is exactly as tall as a
  // one-line text control at the same value size. Fixed height mode is unaffected
  // (flex-1 fills the designer-set cell there, which is already taller than this).
  {files=[],onFilesChange,displayMode='list',thumbPx=64,showFileName=false,valueAlign='left',grow=false,emptyMinH=0,uploadCtx=null,limits=null},   // T1556: uploadCtx = the field this upload is for
  ref
) {
  const [dragOver, setDragOver]   = useState(false);
  const [uploading,setUploading]  = useState(false);
  const [uploadProgress,setUploadProgress] = useState(null);   // T2322
  const [uploadErr,setUploadErr]  = useState(null);
  const [previewIdx,setPreviewIdx]= useState(null);
  const [renameIdx, setRenameIdx] = useState(null);
  const [renameDraft,setRenameDraft]=useState('');
  const [deleteConfirmIdx,setDeleteConfirmIdx]=useState(null);
  const [sourceOpen,setSourceOpen]=useState(false);
  const {flashed:fresh,flash:markFresh}=useFlashCells(FRESH_MS);   // T1959: what just went in
  const fileRef=useRef(null);
  const sensors=useDndSensors();
  const itemIds=files.map(f=>f.name||String(files.indexOf(f)));
  const thumbJustify = valueAlign === 'center' ? 'center' : valueAlign === 'right' ? 'flex-end' : 'flex-start';

  useImperativeHandle(ref,()=>({triggerUpload:()=>setSourceOpen(true)}));

  function startRename(i){setRenameIdx(i);setRenameDraft(files[i]?.visible_name||files[i]?.name||'');}
  function commitRename(){
    if(renameIdx===null)return;
    const next=files.map((f,i)=>i===renameIdx?{...f,visible_name:(renameDraft.trim()||f.name)}:f);
    onFilesChange(next);setRenameIdx(null);setRenameDraft('');
  }
  function cancelRename(){setRenameIdx(null);setRenameDraft('');}

  // T1959: returns {ok} for AttachmentSourceModal -- ok only when EVERY file went in.
  async function doUpload(fileList){
    const sel=Array.from(fileList||[]);if(!sel.length)return {ok:false};
    setUploading(true);setUploadErr(null);
    const done=[],failed=[];
    const sized=splitBySize(sel,limits,files);   // T2705
    for(const f of sized.keep){
      try{
        const fd=new FormData();fd.append('file',f);
        const res=await apiFetch(uploadFileUrl(uploadCtx),{method:'POST',body:fd,timeoutMs:0,
          onUploadProgress:(l,t)=>setUploadProgress(uploadProgressText(l,t))});   // T2322
        if(res.status===401){window.location.href=loginHref();return {ok:false};}
        if(!res.ok)throw await uploadError(res);   // T1556
        const bf=await res.json();bf.visible_name=f.name;done.push(bf);
      }catch(err){failed.push({name:f.name,message:err.message});}
      setUploadProgress(null);
    }
    if(failed.length||sized.refused.length)setUploadErr([sizeNote(sized.refused),failedUploadNote(failed)].filter(Boolean).join('\n'));
    if(done.length){onFilesChange([...files,...done]);markFresh(done.map(b=>b.name));}
    setUploading(false);
    if(fileRef.current)fileRef.current.value='';
    return {ok:!failed.length&&!sized.refused.length};
  }

  // Add from URL: Baserow fetches the remote file server-side via our proxy route.
  async function doUploadFromUrl(url){
    const full=noRoom(limits,files);   // T2713: said before the upload
    if(full){setUploadErr(sizeNote([full]));return {ok:false};}
    setUploading(true);setUploadErr(null);
    let ok=false;
    try{
      const res=await apiFetch(uploadFromUrlUrl(uploadCtx),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({url})});
      if(res.status===401){window.location.href=loginHref();return {ok:false};}
      if(!res.ok)throw await uploadError(res);   // T1556
      const bf=await res.json();
      bf.visible_name=bf.visible_name||bf.original_name||url.split('/').pop()||bf.name;
      const {refused}=splitBySize([bf],limits,files);   // T2705: the size is known only now
      if(refused.length){setUploadErr(sizeNote(refused));setUploading(false);return {ok:false};}
      onFilesChange([...files,bf]);markFresh([bf.name]);ok=true;
    }catch(err){setUploadErr(failedUploadNote([{name:url,message:err.message}]));}
    setUploading(false);
    return {ok};
  }

  // Ctrl+V: upload files/screenshots from the clipboard when this field is focused.
  function handlePaste(e){
    const picked=clipboardFilesWithTimestamp(e.clipboardData);
    if(!picked.length)return;
    e.preventDefault();
    doUpload(picked);
  }

  function handleDelete(i){
    onFilesChange(files.filter((_,j)=>j!==i));
    setDeleteConfirmIdx(null);
  }
  function handleDragEnd({active,over}){
    if(!over||active.id===over.id)return;
    const oi=itemIds.indexOf(active.id),ni=itemIds.indexOf(over.id);
    if(oi<0||ni<0)return;
    const next=[...files];const[m]=next.splice(oi,1);next.splice(ni,0,m);onFilesChange(next);
  }

  return (
    <div className={`relative flex flex-col ${grow ? 'h-auto' : 'h-full overflow-hidden'}`}
      onDragOver={e=>{e.preventDefault();setDragOver(true);}}
      onDragLeave={e=>{if(!e.currentTarget.contains(e.relatedTarget))setDragOver(false);}}
      onDrop={e=>{e.preventDefault();setDragOver(false);doUpload(e.dataTransfer.files);}}
      onPaste={handlePaste}
      tabIndex={0}
      style={{outline:'none'}}
    >
      <input ref={fileRef} type="file" multiple style={{display:'none'}} onChange={e=>doUpload(e.target.files)}/>

      {dragOver&&(
        <div style={{position:'absolute',inset:0,zIndex:20,borderRadius:'calc(8px * var(--radius-factor, 1))',pointerEvents:'none',
          background:'rgb(var(--accent-tint-rgb) / 0.07)',border:'2px dashed '+ACCENT,
          display:'flex',alignItems:'center',justifyContent:'center'}}>
          <span className="text-2xs" style={{fontWeight:600,color:ACCENT}}>Drop to upload</span>
        </div>
      )}

      {uploading&&(
        <div className="flex items-center gap-1 px-2 py-0.5 text-2xs text-accent">
          <Loader2 size={12} className="animate-spin"/> Uploading…{uploadProgress&&<span style={{fontVariantNumeric:'tabular-nums'}}> {uploadProgress}</span>}
        </div>
      )}
      {uploadErr&&<p className="text-2xs" style={{color:'#b91c1c',padding:'1px 8px',whiteSpace:'pre-line'}}>{uploadErr}</p>}

      {files.length===0&&!uploading&&(
        <div className="flex-1 flex items-center justify-center cursor-pointer select-none"
          style={grow && emptyMinH ? {minHeight:emptyMinH} : undefined}
          onClick={()=>setSourceOpen(true)}>
          <span className="text-2xs text-fg-faint opacity-50">Drop, paste, or click to add files</span>
        </div>
      )}

      {files.length>0&&(
        <div className={grow ? 'pt-1' : 'flex-1 min-h-0 overflow-auto pt-1'}>
          <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={handleDragEnd}>
            {displayMode==='list' ? (
              <SortableContext items={itemIds} strategy={verticalListSortingStrategy}>
                <div className="flex flex-col gap-0.5 pb-1">
                  {files.map((f,i)=>(
                    <SortableRow key={itemIds[i]} id={itemIds[i]} file={f} fresh={!!fresh[f.name]}
                      onDelete={()=>handleDelete(i)}
                      onPreview={()=>setPreviewIdx(i)}
                      onStartRename={()=>startRename(i)}
                      renaming={renameIdx===i}
                      renameDraft={renameDraft}
                      onRenameChange={setRenameDraft}
                      onRenameCommit={commitRename}
                      onRenameCancel={cancelRename}
                      deleteConfirm={deleteConfirmIdx===i}
                      onDeleteConfirm={()=>setDeleteConfirmIdx(i)}
                      onDeleteCancel={()=>setDeleteConfirmIdx(null)}
                    />
                  ))}
                </div>
              </SortableContext>
            ) : (
              <SortableContext items={itemIds} strategy={rectSortingStrategy}>
                <div style={{display:'flex',flexWrap:'wrap',gap:6,alignContent:'flex-start',justifyContent:thumbJustify,padding:'2px 4px 4px'}}>
                  {files.map((f,i)=>(
                    <SortableThumb key={itemIds[i]} id={itemIds[i]} file={f} fresh={!!fresh[f.name]}
                      thumbPx={thumbPx||64}
                      showFileName={showFileName}
                      onDelete={()=>handleDelete(i)}
                      onPreview={()=>setPreviewIdx(i)}
                      onStartRename={()=>startRename(i)}
                      renaming={renameIdx===i}
                      renameDraft={renameDraft}
                      onRenameChange={setRenameDraft}
                      onRenameCommit={commitRename}
                      onRenameCancel={cancelRename}
                      deleteConfirm={deleteConfirmIdx===i}
                      onDeleteConfirm={()=>setDeleteConfirmIdx(i)}
                      onDeleteCancel={()=>setDeleteConfirmIdx(null)}
                    />
                  ))}
                </div>
              </SortableContext>
            )}
          </DndContext>
        </div>
      )}

      {previewIdx!==null&&portal(
        <FilePreviewModal files={files} initialIndex={previewIdx} onClose={()=>setPreviewIdx(null)}/>,
        document.body
      )}

      {sourceOpen&&(
        <AttachmentSourceModal
          onClose={()=>setSourceOpen(false)}
          onFiles={doUpload}
          onUrl={doUploadFromUrl}
          uploading={uploading}
          progress={uploadProgress}
          error={uploadErr}
        />
      )}
    </div>
  );
});

export default AttachmentEditorInline;
