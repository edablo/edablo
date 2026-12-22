// SPDX-License-Identifier: AGPL-3.0-or-later
import portal from '../../utils/portal';
import { useState, useEffect, useRef } from 'react';
import { useTranslation } from 'react-i18next';
import { X, Search, Copy, Database, Loader2, AlertTriangle } from 'lucide-react';
import { ACCENT, Z } from '../../constants';
import { getLinkUsage } from '../../api/baserow';
import { RichTextPreview } from '../RichTextCell';
import useEscapeKey from '../../hooks/useEscapeKey';

// T252: all four overlays in this file (RtPreviewModal, DuplicateFieldModal,
// LinkContextDeleteModal, and the inline confirmDeleteState modal below) render
// via createPortal to document.body -- i.e. OUTSIDE any record-modal panelRef.
// RecordLayoutModal's click-away-to-close guard reads any mousedown it doesn't
// contain as "navigate away" and closes the whole record; without data-portal on
// BOTH the backdrop and the panel, opening one of these overlays from inside a
// record (e.g. expanding a cell, deleting a linked row) and then dismissing it
// closed the record modal underneath too. Same data-portal marker/guard as
// SmartPortal / FieldEditorModal / RecordFieldPicker.
function RtPreviewModal({ value, onClose }) {
  // T159: rtPreview now carries { value, mode } so the explicit per-field
  // render_mode reaches the preview; a bare string (legacy caller) stays 'auto'.
  const _val  = value && typeof value === 'object' && 'value' in value ? value.value : value;
  const _mode = (value && typeof value === 'object' && value.mode) ? value.mode : 'auto';
  const [searchOpen, setSearchOpen] = useState(false);
  const [q, setQ] = useState('');
  const [matchCount, setMatchCount] = useState(0);
  const contentRef = useRef(null);
  const inputRef = useRef(null);
  const { t } = useTranslation('table');

  useEffect(() => { setSearchOpen(false); setQ(''); }, [_val]);

  // Ctrl/Cmd+F stays a raw shortcut -- it OPENS this overlay's find bar and has no
  // stack semantics. Escape does: T1345 moves it to the shared stack so it closes only
  // the topmost layer. The inner branch is unchanged (find bar first, then the overlay).
  useEffect(() => {
    const fn = e => {
      if ((e.ctrlKey || e.metaKey) && e.key === 'f') {
        e.preventDefault(); e.stopPropagation();
        setSearchOpen(true);
        setTimeout(() => inputRef.current?.focus(), 30);
      }
    };
    window.addEventListener('keydown', fn, true);
    return () => window.removeEventListener('keydown', fn, true);
  }, []);
  useEscapeKey(() => {
    if (searchOpen) { setSearchOpen(false); setQ(''); }
    else onClose();
  });

  useEffect(() => {
    if (searchOpen) setTimeout(() => inputRef.current?.focus(), 30);
  }, [searchOpen]);

  useEffect(() => {
    const el = contentRef.current;
    if (!el) return;
    el.querySelectorAll('mark[data-s]').forEach(m => { m.replaceWith(...m.childNodes); });
    el.normalize();
    if (!q || q.length < 2) { setMatchCount(0); return; }
    const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    const nodes = []; let n;
    while ((n = walker.nextNode())) nodes.push(n);
    let count = 0;
    const lc = q.toLowerCase();
    nodes.forEach(tn => {
      const txt = tn.textContent; const lcTxt = txt.toLowerCase();
      let pos = 0; const frag = document.createDocumentFragment(); let found = false;
      while (true) {
        const i = lcTxt.indexOf(lc, pos);
        if (i === -1) { frag.appendChild(document.createTextNode(txt.slice(pos))); break; }
        found = true;
        if (i > pos) frag.appendChild(document.createTextNode(txt.slice(pos, i)));
        const mark = document.createElement('mark');
        mark.setAttribute('data-s', '');
        mark.style.cssText = 'background:#fef08a;color:var(--fg);border-radius:2px;';
        mark.textContent = txt.slice(i, i + q.length);
        frag.appendChild(mark); count++; pos = i + q.length;
      }
      if (found) tn.parentNode?.replaceChild(frag, tn);
    });
    setMatchCount(count);
  }, [q]);

  return portal(
    <>
      <div data-portal="" style={{ position:'fixed', inset:0, zIndex:9998, background:'var(--backdrop)' }}
        onClick={() => { if (searchOpen) { setSearchOpen(false); setQ(''); } else onClose(); }} />
      <div data-portal="" style={{ position:'fixed', top:'50%', left:'50%', transform:'translate(-50%,-50%)', zIndex:9999, background:'var(--popover)', borderRadius:'calc(12px * var(--radius-factor, 1))', boxShadow:'var(--shadow-modal)', width:560, maxWidth:'var(--overlay-max-w)', maxHeight:'80vh', display:'flex', flexDirection:'column', overflow:'hidden' }}>
        <div style={{ display:'flex', alignItems:'center', gap:8, padding:'12px 16px', borderBottom:'1px solid var(--surface-2)' }}>
          <span className="text-sm" style={{ fontWeight:600, color:'var(--fg)', flex:1 }}>{t('cellPreview.title')}</span>
          <button onClick={() => setSearchOpen(s => !s)} title={t('cellPreview.searchTitle')}
            style={{ background:'none', border:'none', cursor:'pointer', color: searchOpen ? ACCENT : 'var(--fg-faint)', padding:4, lineHeight:0, borderRadius:'calc(8px * var(--radius-factor, 1))' }}>
            <Search size={14} />
          </button>
          <button onClick={onClose} style={{ background:'none', border:'none', cursor:'pointer', color:'var(--fg-faint)', padding:4, lineHeight:0, borderRadius:'calc(8px * var(--radius-factor, 1))' }}>
            <X size={16} />
          </button>
        </div>
        {searchOpen && (
          <div style={{ padding:'8px 16px', borderBottom:'1px solid var(--surface-2)', display:'flex', alignItems:'center', gap:8 }}>
            <input ref={inputRef} value={q} onChange={e => setQ(e.target.value)}
              placeholder={t('cellPreview.searchPlaceholder')}
              onKeyDown={e => { if (e.key === 'Escape') { setSearchOpen(false); setQ(''); } }}
              className="text-sm" style={{ flex:1, border:'1px solid var(--line)', borderRadius:'calc(8px * var(--radius-factor, 1))', padding:'4px 8px', outline:'none' }} />
            <span className="text-xs" style={{ color:'var(--fg-faint)', flexShrink:0, minWidth:72, textAlign:'right' }}>
              {q.length >= 2 ? (matchCount > 0 ? t('cellPreview.matches', { count: matchCount }) : t('cellPreview.noMatches')) : ''}
            </span>
            <button onClick={() => { setSearchOpen(false); setQ(''); }}
              style={{ background:'none', border:'none', cursor:'pointer', color:'var(--fg-faint)', padding:2, lineHeight:0 }}>
              <X size={14} />
            </button>
          </div>
        )}
        <div ref={contentRef} style={{ padding:'16px 20px', overflowY:'auto', flex:1 }}>
          <RichTextPreview value={_val} mode={_mode} />
        </div>
      </div>
    </>,
    document.body
  );
}

// Sub-component so it owns its own useState for the name input and loading state
function DuplicateFieldModal({ prompt, onClose, onDuplicate }) {
  const [nameVal, setNameVal] = useState(prompt.suggestedName || (prompt.fieldName + ' copy'));
  const [loading, setLoading] = useState(false);
  const [loadingType, setLoadingType] = useState(null); // 'structure' | 'data'
  const nameRef = useRef(null);

  // Focus name input on mount
  useEffect(() => { setTimeout(() => nameRef.current?.focus(), 30); }, []);

  // Escape closes the modal (unless loading). T1345: on the shared stack -- a window
  // listener here also reached whatever this modal was covering.
  useEscapeKey(onClose, !loading);

  const submit = async (duplicateData) => {
    const name = nameVal.trim();
    if (!name || loading) return;
    setLoading(true);
    setLoadingType(duplicateData ? 'data' : 'structure');
    const ok = await onDuplicate(duplicateData, name);
    if (!ok) {
      // Error — stay open, reset loading so user can retry / fix name
      setLoading(false);
      setLoadingType(null);
    }
    // ok=true → parent closes modal (duplicateFieldPrompt → null → unmounts)
  };

  const btnBase = {
    flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 7,
    padding: '9px 12px', borderRadius: 'calc(8px * var(--radius-factor, 1))', border: '1px solid var(--line)',
    background: 'var(--canvas)', color: 'var(--fg)', textAlign: 'left',
    transition: 'opacity .15s, background .15s',
  };

  return portal(
    <>
      <div data-portal="" style={{position:'fixed',inset:0,zIndex:Z.dialog,background:'var(--backdrop)'}}
        onMouseDown={loading ? undefined : onClose}/>
      <div data-portal="" style={{position:'fixed',top:'50%',left:'50%',transform:'translate(-50%,-50%)',zIndex:Z.dialog + 1,
        background:'var(--popover)',borderRadius:'calc(12px * var(--radius-factor, 1))',boxShadow:'var(--shadow-modal)',
        padding:'24px',width:360,display:'flex',flexDirection:'column',gap:14}}
        onMouseDown={e => e.stopPropagation()}>
        {/* Header */}
        <div style={{display:'flex',alignItems:'center',gap:10}}>
          <Copy size={16} style={{color:ACCENT,flexShrink:0}}/>
          <span className="text-sm" style={{fontWeight:600,color:'var(--fg)',flex:1,
            overflow:'hidden',textOverflow:'ellipsis',whiteSpace:'nowrap'}}>
            Duplicate &ldquo;{prompt.fieldName}&rdquo;
          </span>
          <button onClick={loading ? undefined : onClose} disabled={loading}
            style={{background:'none',border:'none',cursor:loading?'default':'pointer',
              color:'var(--fg-faint)',padding:2,lineHeight:0,flexShrink:0,opacity:loading?.4:1}}>
            <X size={16}/>
          </button>
        </div>
        {/* Name input */}
        <div style={{display:'flex',flexDirection:'column',gap:5}}>
          <label className="text-2xs" style={{fontWeight:600,color:'var(--fg-muted)',textTransform:'uppercase',letterSpacing:'0.04em'}}>
            New field name
          </label>
          <input
            ref={nameRef}
            value={nameVal}
            onChange={e => setNameVal(e.target.value)}
            onKeyDown={e => { if (e.key === 'Enter') { e.preventDefault(); submit(false); } }}
            disabled={loading}
            placeholder="Field name…"
            className="text-sm" style={{border:'1px solid var(--line)',borderRadius:'calc(8px * var(--radius-factor, 1))',padding:'7px 10px',
              outline:'none',color:'var(--fg)',background:loading?'var(--surface-2)':'var(--canvas)',
              width:'100%',boxSizing:'border-box',opacity:loading?.6:1}}
          />
        </div>
        {/* Mode buttons */}
        <div style={{display:'flex',flexDirection:'column',gap:6}}>
          <p className="text-xs" style={{margin:0,color:'var(--fg-muted)'}}>Copy field values?</p>
          <div style={{display:'flex',gap:8}}>
            {/* Structure only */}
            <button onClick={() => submit(false)}
              disabled={!nameVal.trim() || loading}
              className="text-sm" style={{...btnBase,
                cursor: (!nameVal.trim() || loading) ? 'not-allowed' : 'pointer',
                opacity: (!nameVal.trim() || loading) ? 0.55 : 1,
                background: loadingType === 'structure' ? 'var(--surface-2)' : 'var(--canvas)',
              }}>
              {loadingType === 'structure'
                ? <Loader2 size={14} className="animate-spin" style={{color:'var(--fg-faint)',flexShrink:0}}/>
                : <Copy size={14} style={{color:'var(--fg-faint)',flexShrink:0}}/>}
              <div style={{textAlign:'left'}}>
                <div className="text-xs" style={{fontWeight:500 }}>
                  {loadingType === 'structure' ? 'Duplicating…' : 'Structure only'}
                </div>
                <div className="text-2xs" style={{color:'var(--fg-muted)'}}>Cells empty</div>
              </div>
            </button>
            {/* With data */}
            <button onClick={() => submit(true)}
              disabled={!nameVal.trim() || loading}
              className="text-sm" style={{...btnBase,
                cursor: (!nameVal.trim() || loading) ? 'not-allowed' : 'pointer',
                opacity: (!nameVal.trim() || loading) ? 0.55 : 1,
                background: loadingType === 'data' ? 'var(--surface-2)' : 'var(--canvas)',
              }}>
              {loadingType === 'data'
                ? <Loader2 size={14} className="animate-spin" style={{color:'var(--fg-faint)',flexShrink:0}}/>
                : <Database size={14} style={{color:'var(--fg-faint)',flexShrink:0}}/>}
              <div style={{textAlign:'left'}}>
                <div className="text-xs" style={{fontWeight:500 }}>
                  {loadingType === 'data' ? 'Duplicating…' : 'With data'}
                </div>
                <div className="text-2xs" style={{color:'var(--fg-muted)'}}>Copy values</div>
              </div>
            </button>
          </div>
        </div>
        {/* Cancel */}
        <div style={{display:'flex',justifyContent:'flex-end',marginTop:-2}}>
          <button onClick={onClose} disabled={loading}
            style={{padding:'6px 14px',borderRadius:'calc(8px * var(--radius-factor, 1))',background:'var(--canvas)',
              border:'1px solid var(--line)',cursor:loading?'not-allowed':'pointer',
              color:'var(--fg-2)',opacity:loading?.5:1}}
            className="text-sm hover:bg-surface-2 transition-colors">Cancel</button>
        </div>
      </div>
    </>,
    document.body
  );
}

// T92 S2: link-context delete confirm. The embedded "Linked records" table shows
// rows of the RELATED table; deleting them is a REAL destroy (not an unlink), so
// the record vanishes from every field that links to it across the app. This
// modal makes that explicit -- a blast-radius count (fetched from .../link-usage)
// plus a required "I understand" checkbox before the destructive button enables.
// Delete itself is unchanged (execDelete) and still undoable via the global Undo.
function LinkContextDeleteModal({ state, tableId, onCancel, onConfirm }) {
  const { t } = useTranslation(['table', 'common']);
  const [ack, setAck] = useState(false);
  const [usage, setUsage] = useState(null);   // { links, hidden } | null (T2512: null = could not be checked)
  const [loading, setLoading] = useState(true);
  const count = state.ids.length;

  useEffect(() => {
    let alive = true;
    setLoading(true); setUsage(null);
    getLinkUsage(tableId, state.ids)
      .then((d) => { if (alive) setUsage(d); })
      .catch(() => { if (alive) setUsage(null); })
      .finally(() => { if (alive) setLoading(false); });
    return () => { alive = false; };
  }, [tableId, state]);

  useEscapeKey(onCancel);   // T1345: shared stack, not a private window listener

  return portal(
    <>
      <div data-portal="" style={{ position:'fixed', inset:0, zIndex:Z.dialog, background:'var(--backdrop)' }} onMouseDown={onCancel} />
      <div data-portal="" style={{ position:'fixed', top:'50%', left:'50%', transform:'translate(-50%,-50%)', zIndex:Z.dialog + 1, background:'var(--popover)', borderRadius:'calc(12px * var(--radius-factor, 1))', boxShadow:'var(--shadow-modal)', padding:'24px', width:390, maxWidth:'calc(100vw - 24px)', display:'flex', flexDirection:'column', gap:13 }}
        onMouseDown={(e) => e.stopPropagation()}>
        <div style={{ display:'flex', alignItems:'center', gap:10 }}>
          <AlertTriangle size={18} style={{ color:'#dc2626', flexShrink:0 }} />
          <span className="text-sm" style={{ fontWeight:600, color:'var(--fg)' }}>{t('confirmDelete.linkedTitle', { count })}</span>
        </div>
        <p className="text-sm" style={{ margin:0, color:'var(--fg-2)', lineHeight:1.5 }}>{t('confirmDelete.linkedWarning', { count })}</p>
        <div className="text-sm" style={{ display:'flex', alignItems:'center', gap:6, minHeight:18 }}>
          {loading
            ? <span style={{ color:'var(--fg-muted)', display:'flex', alignItems:'center', gap:6 }}><Loader2 size={14} className="animate-spin" style={{ flexShrink:0 }} />{t('confirmDelete.linkedChecking')}</span>
            // T2512: "no links" only when the server looked and found none at all.
            : (usage && !usage.links && !usage.hidden
                ? <span style={{ color:'var(--fg-muted)' }}>{t('confirmDelete.linkedNoOther')}</span>
                : <span style={{ color:'#b45309', fontWeight:500 }}>
                    {!usage ? t('confirmDelete.linkedUnknown') : [
                      usage.links > 0 && t('confirmDelete.linkedUsage', { count: usage.links }),
                      usage.hidden && t('confirmDelete.linkedHidden'),
                    ].filter(Boolean).join(' ')}
                  </span>)}
        </div>
        <label className="text-sm" style={{ display:'flex', alignItems:'flex-start', gap:8, color:'var(--fg-2)', cursor:'pointer' }}>
          <input type="checkbox" checked={ack} onChange={(e) => setAck(e.target.checked)} style={{ marginTop:2, cursor:'pointer' }} />
          <span>{t('confirmDelete.linkedAck', { count })}</span>
        </label>
        <span className="text-xs" style={{ color:'var(--fg-faint)' }}>{t('confirmDelete.undoHint')}</span>
        <div style={{ display:'flex', gap:8, justifyContent:'flex-end', marginTop:4 }}>
          <button onClick={onCancel} style={{ padding:'7px 16px', borderRadius:'calc(8px * var(--radius-factor, 1))', background:'var(--canvas)', border:'1px solid var(--line)', cursor:'pointer', color:'var(--fg-2)' }} className="text-sm hover:bg-surface-2 transition-colors">{t('common:cancel')}</button>
          <button disabled={!ack} onClick={onConfirm}
            className={'text-sm ' + (ack ? 'hover:bg-red-700 transition-colors' : '')}
            style={{ padding:'7px 16px', borderRadius:'calc(8px * var(--radius-factor, 1))', background: ack ? '#dc2626' : 'var(--surface-2)', border:'none', cursor: ack ? 'pointer' : 'not-allowed', color: ack ? 'white' : 'var(--fg-faint)', fontWeight:600 }}>{t('common:delete')}</button>
        </div>
      </div>
    </>,
    document.body
  );
}

export default function TableOverlays({
  rtPreview, setRtPreview,
  confirmDeleteState, setConfirmDeleteState, execDelete,
  duplicateFieldPrompt, setDuplicateFieldPrompt, doFieldDuplicate,
  linkedDelete = false, linkedTableId = null,
}) {
  const { t } = useTranslation(['table', 'common']);
  return (
    <>
      {rtPreview !== null && <RtPreviewModal value={rtPreview} onClose={() => setRtPreview(null)} />}
      {confirmDeleteState && linkedDelete && (
        <LinkContextDeleteModal
          state={confirmDeleteState}
          tableId={linkedTableId}
          onCancel={() => setConfirmDeleteState(null)}
          onConfirm={() => { const s = confirmDeleteState; setConfirmDeleteState(null); execDelete(s.ids); }}
        />
      )}
      {confirmDeleteState && !linkedDelete && portal(
        <>
          <div data-portal="" style={{position:'fixed',inset:0,zIndex:Z.dialog,background:'var(--backdrop)'}} onMouseDown={() => setConfirmDeleteState(null)}/>
          <div data-portal="" style={{position:'fixed',top:'50%',left:'50%',transform:'translate(-50%,-50%)',zIndex:Z.dialog + 1,background:'var(--popover)',borderRadius:'calc(12px * var(--radius-factor, 1))',boxShadow:'var(--shadow-modal)',padding:'24px',width:320,maxWidth:'calc(100vw - 24px)',display:'flex',flexDirection:'column',gap:12}}>
            <span className="text-sm" style={{fontWeight:600,color:'var(--fg)'}}>{t('confirmDelete.title', { count: confirmDeleteState.ids.length })}</span>
            <span className="text-sm" style={{color:'var(--fg-muted)'}}>{t('confirmDelete.undoHint')}</span>
            <div style={{display:'flex',gap:8,justifyContent:'flex-end',marginTop:4}}>
              <button onClick={() => setConfirmDeleteState(null)} style={{padding:'7px 16px',borderRadius:'calc(8px * var(--radius-factor, 1))',background:'var(--canvas)',border:'1px solid var(--line)',cursor:'pointer',color:'var(--fg-2)'}} className="text-sm hover:bg-surface-2 transition-colors">{t('common:cancel')}</button>
              <button onClick={() => { const s=confirmDeleteState; setConfirmDeleteState(null); execDelete(s.ids); }} style={{padding:'7px 16px',borderRadius:'calc(8px * var(--radius-factor, 1))',background:'#dc2626',border:'none',cursor:'pointer',color:'white',fontWeight:600}} className="text-sm hover:bg-red-700 transition-colors">{t('common:delete')}</button>
            </div>
          </div>
        </>,
        document.body
      )}
      {duplicateFieldPrompt && (
        <DuplicateFieldModal
          prompt={duplicateFieldPrompt}
          onClose={() => setDuplicateFieldPrompt(null)}
          onDuplicate={doFieldDuplicate}
        />
      )}
    </>
  );
}
