// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/recordWidgets/SignatureWidget.jsx
// T1305: a signature drawn with a finger or the mouse, stored as a PNG in an
// attachment field of THIS record. A record widget, not a page widget: the
// record surface (drawer, modal, RecordDetailView, forms) already hands it
// the row, the schema and the write path (onCommitField), so it lands on
// every surface for free. Read-only shows the stored image; a viewer whose
// role may not edit the field sees the image only.
//
// The pad is a plain <canvas> with pointer events (pen/touch/mouse alike),
// strokes kept as points so a resize redraws instead of blurring. Save
// uploads the PNG through /api/upload-file (the same proxy the attachment
// modal uses) and commits [{name, visible_name}] through the engine, which
// registers the undo step and the optimistic record update.
//
// config keys: fieldId ("field_N" of an Attachment column), mode
//   'replace' | 'append' (replace = the field holds the latest signature only),
//   penWidth (px, default 2.2), label (caption under the pad), editable.

import { useEffect, useRef, useState, useMemo, useCallback } from 'react';
import { PenLine, Eraser, Check, RotateCcw, Loader2, AlertTriangle } from 'lucide-react';
import { apiFetch } from '../../api/client';
import { uploadFileUrl, uploadError } from '../../utils/uploadTarget.js';   // T1556
import { useAuth } from '../../context/AuthContext';
import { canEditByRoles, canSeeByPerms } from '../../utils/roles';
import { imageProxyUrl } from '../../utils/attachmentThumb';
import { useTranslation } from 'react-i18next';   // T1447
import { ViewState } from '../../components/WidgetStates';   // T1491: one empty/loading box, not twenty-two copies
import { btnCls } from '../../components/fieldDensity';   // T1491: the ghost button, from the same density map as the boxes beside it

// A file the engine has only just committed carries {name, visible_name} and
// nothing else (the enriched copy arrives with the next fetch), so the
// extension counts too -- otherwise a fresh signature read "No signature"
// until a reload (measured on the sandbox).
const isImage = f => !!f && typeof f === 'object' && (f.is_image === true || /^image\//.test(String(f.mime_type || '')) || /\.(png|jpe?g|webp|gif)$/i.test(String(f.visible_name || f.name || '')));

export default function SignatureWidget({ config = {}, record = null, schemaMap = {}, tableId = null, rowId = null, onCommitField = null }) {
  const { t } = useTranslation('common');   // T1447
  const { user } = useAuth();
  const field = schemaMap?.[config.fieldId] ?? null;
  const mode = config.mode === 'append' ? 'append' : 'replace';
  const penWidth = Number(config.penWidth) > 0 ? Number(config.penWidth) : 2.2;
  const files = useMemo(() => { const v = field?.title != null ? record?.[field.title] : null; return Array.isArray(v) ? v : []; }, [field, record]);
  const stored = useMemo(() => [...files].reverse().find(isImage) ?? null, [files]);
  // Signing is a deliberate act with its own Save button, so it does not wait
  // for the record's Edit mode (measured: the pad never appeared on a freshly
  // opened record, which starts read-only); the role gate still applies.
  // T1751: ...and the LOCAL role axis the field widget's twin toggle has had
  // since T1367. "Viewers may sign" answered "may anyone sign here", never "may
  // THIS role" -- the only gate was the field's GLOBAL editRoles, which is the
  // wrong instrument for a question asked per placement (the same column may be
  // signed on the technician's layout and read-only on the office one). AND-ed,
  // so it can only narrow; an absent `editablePerms` is not a restriction.
  const canEdit = !!field && !field._restricted && config.editable !== false
    && canEditByRoles(field?.editRoles, user) && canSeeByPerms(config.editablePerms, user)
    && typeof onCommitField === 'function';

  const [drawing, setDrawing] = useState(false);      // pad open (no stored signature, or "Sign again")
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState(null);
  const canvasRef = useRef(null);
  const wrapRef = useRef(null);
  const strokes = useRef([]);      // [[{x,y}], ...] in CSS px of the pad
  const live = useRef(null);       // the stroke in progress
  const [dirty, setDirty] = useState(false);

  const redraw = useCallback(() => {
    const c = canvasRef.current; if (!c) return;
    const dpr = window.devicePixelRatio || 1;
    const w = c.clientWidth, h = c.clientHeight;
    if (c.width !== Math.round(w * dpr) || c.height !== Math.round(h * dpr)) { c.width = Math.round(w * dpr); c.height = Math.round(h * dpr); }
    const ctx = c.getContext('2d');
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);
    ctx.lineCap = 'round'; ctx.lineJoin = 'round'; ctx.lineWidth = penWidth;
    ctx.strokeStyle = '#111827';   /* edablo-lint-allow-literal: ink on the exported PNG -- paper, not UI, so it must not follow the theme */
    for (const s of strokes.current) {
      if (s.length < 2) { ctx.beginPath(); ctx.arc(s[0].x, s[0].y, penWidth / 2, 0, Math.PI * 2); ctx.fillStyle = ctx.strokeStyle; ctx.fill(); continue; }
      ctx.beginPath(); ctx.moveTo(s[0].x, s[0].y);
      for (let i = 1; i < s.length; i++) ctx.lineTo(s[i].x, s[i].y);
      ctx.stroke();
    }
  }, [penWidth]);

  useEffect(() => {
    if (!drawing && stored) return undefined;
    redraw();
    const ro = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(() => redraw()) : null;
    if (ro && wrapRef.current) ro.observe(wrapRef.current);
    return () => ro?.disconnect();
  }, [drawing, stored, redraw]);

  const pt = e => { const r = canvasRef.current.getBoundingClientRect(); return { x: e.clientX - r.left, y: e.clientY - r.top }; };
  const down = e => {
    if (!canEdit) return;
    e.stopPropagation(); e.preventDefault();
    canvasRef.current.setPointerCapture?.(e.pointerId);
    live.current = [pt(e)]; strokes.current.push(live.current); setDirty(true); redraw();
  };
  const move = e => { if (!live.current) return; e.preventDefault(); live.current.push(pt(e)); redraw(); };
  const up = e => { if (!live.current) return; e.preventDefault(); live.current = null; };
  const clear = () => { strokes.current = []; live.current = null; setDirty(false); redraw(); };

  const save = async () => {
    if (!canEdit || !dirty || busy) return;
    setBusy(true); setErr(null);
    try {
      const c = canvasRef.current;
      // Flatten onto white: a transparent PNG prints as a black blob in some
      // PDF pipelines, and a signature is meant for paper.
      const off = document.createElement('canvas'); off.width = c.width; off.height = c.height;
      const octx = off.getContext('2d'); octx.fillStyle = '#ffffff'; octx.fillRect(0, 0, off.width, off.height); octx.drawImage(c, 0, 0);   /* edablo-lint-allow-literal: the PNG's paper */
      const blob = await new Promise(res => off.toBlob(res, 'image/png'));
      const name = 'signature-' + new Date().toISOString().slice(0, 19).replace(/[:T]/g, '-') + '.png';
      const fd = new FormData(); fd.append('file', blob, name);
      const res = await apiFetch(uploadFileUrl({ tableId, field: field.title }),   // T1556
        { method: 'POST', body: fd, timeoutMs: 0 });
      if (!res.ok) throw await uploadError(res);   // T1556: say WHY, not just the number
      const brFile = await res.json();
      const keep = mode === 'append' ? files.map(f => ({ name: f.name, visible_name: f.visible_name ?? f.name })) : files.filter(f => !isImage(f)).map(f => ({ name: f.name, visible_name: f.visible_name ?? f.name }));
      // T2494: the whole file object, as the attachment field does -- its token lets the new picture show at once
      await onCommitField(field.title, [...keep, { ...brFile, visible_name: name }]);
      clear(); setDrawing(false);
    } catch (e) {
      setErr(e?.message || t('signature.saveFailed'));
    } finally { setBusy(false); }
  };

  if (!field) return <ViewState className="italic px-2">{t('signature.pickField')}</ViewState>;
  if (field._restricted) return <div className="h-full" />;

  const showPad = drawing || (!stored && canEdit);
  return (
    <div className="h-full flex flex-col min-h-0" data-signature-widget="1">
      {showPad ? (
        <div ref={wrapRef} className="relative flex-1 min-h-[96px] rounded-lg border border-dashed border-line bg-surface overflow-hidden">
          <canvas ref={canvasRef} className="absolute inset-0 w-full h-full touch-none" style={{ cursor: canEdit ? 'crosshair' : 'default' }}
            data-signature-pad="1" onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={up} onPointerLeave={up} onMouseDown={e => e.stopPropagation()} />
          {!dirty && <div className="pointer-events-none absolute inset-0 flex items-center justify-center text-xs text-fg-faint"><PenLine size={14} className="mr-1.5" />{canEdit ? t('signature.signHere') : t('signature.none')}</div>}
        </div>
      ) : (
        <div className="flex-1 min-h-[96px] rounded-lg border border-line bg-surface flex items-center justify-center overflow-hidden"
          style={stored ? { background: '#ffffff' } : undefined /* T2396: ink is dark -- it needs paper in dark mode too; edablo-lint-allow-literal (the PNG's paper) */}>
          {stored
            ? <img src={imageProxyUrl(stored, 2000)} alt={t('signature.alt')} data-signature-image="1" className="max-h-full max-w-full object-contain" />
            : <span className="text-xs text-fg-faint">{t('signature.none')}</span>}
        </div>
      )}
      {/* T1457: data-toolbar. This widget is drawn ON with a finger, and its four
          controls (Clear / Cancel / Save / Sign again) were 28 px. */}
      <div data-toolbar className="mt-1.5 flex items-center gap-1.5 text-2xs shrink-0">
        <span className="text-fg-faint truncate flex-1">{config.label ?? (stored && !showPad ? (stored.visible_name || t('signature.signed')) : '')}</span>
        {err && <span className="inline-flex items-center gap-1 text-red-500"><AlertTriangle size={12} />{err}</span>}
        {canEdit && showPad && (<>
          <button type="button" onClick={clear} disabled={!dirty || busy} title={t('signature.clearTitle')} className={btnCls('inline', 'disabled:opacity-50')}><Eraser size={12} />{t('signature.clear')}</button>
          {stored && <button type="button" onClick={() => { clear(); setDrawing(false); }} disabled={busy} title={t('signature.cancelTitle')} className={btnCls()}><RotateCcw size={12} />{t('signature.cancel')}</button>}
          <button type="button" onClick={save} disabled={!dirty || busy || rowId == null && typeof onCommitField !== 'function'} title={t('signature.saveTitle')} data-signature-save="1"
            className="inline-flex items-center gap-1 rounded-lg bg-accent px-2.5 h-7 font-medium text-accent-fg hover:bg-accent-strong disabled:opacity-50">
            {busy ? <Loader2 size={12} className="animate-spin" /> : <Check size={12} />}{t('signature.save')}
          </button>
        </>)}
        {canEdit && !showPad && stored && (
          <button type="button" onClick={() => setDrawing(true)} title={t('signature.againTitle')} className={btnCls()}><PenLine size={12} />{t('signature.again')}</button>
        )}
      </div>
    </div>
  );
}
