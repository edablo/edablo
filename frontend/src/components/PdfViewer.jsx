// SPDX-License-Identifier: AGPL-3.0-or-later
import { freshFileUrl } from '../state/fileLinks';   // T2615: a document left open longer than its link
import { useState, useEffect, useLayoutEffect, useRef, useCallback, useMemo } from 'react';
import { attachPinch } from '../utils/pinchZoom.js';   // T1337
import { safePdfSrc } from '../utils/safeUrl';   // T2491
import { markMatches, findInPages } from '../utils/pdfText';
import { printPdf, downloadPdf } from '../utils/pdfOutput';
import usePdfText from '../hooks/usePdfText';
import LazySlot from './LazySlot';
import { Document, Page, Thumbnail, pdfjs } from 'react-pdf';
import 'react-pdf/dist/Page/TextLayer.css';
import 'react-pdf/dist/Page/AnnotationLayer.css';
import {
  PanelLeft, ChevronUp, ChevronDown, ZoomIn, ZoomOut, RotateCw,
  Printer, Download, Search, X, Maximize2, ArrowUp, ArrowDown,
  MoveHorizontal, MoveVertical,
} from 'lucide-react';

// pdf.js worker (Vite resolves the URL at build time).
pdfjs.GlobalWorkerOptions.workerSrc = new URL(
  'pdfjs-dist/build/pdf.worker.min.mjs', import.meta.url,
).toString();

const FIT_WIDTH = 'width';
const FIT_PAGE = 'page';
const MIN_SCALE = 0.1;
const MAX_SCALE = 6;
const clampScale = (s) => Math.min(MAX_SCALE, Math.max(MIN_SCALE, s));

// In-app PDF viewer (react-pdf / pdf.js). Replaces the native <iframe> so search,
// thumbnails, zoom/fit/rotate/print and text selection work uniformly in every
// browser, for PDFs and office->PDF previews alike. [T165]
export default function PdfViewer({ src: givenSrc, data = null, fileName = 'document.pdf', errorText = 'Failed to load PDF.' }) {
  const src = safePdfSrc(givenSrc);   // T2491: '' for anything but our own blob: or /api/ address
  const [numPages, setNumPages] = useState(0);
  const [page, setPage] = useState(1);
  const [pageInput, setPageInput] = useState('1');
  const [scale, setScale] = useState(1);            // absolute scale (used when fitMode === null)
  const [fitMode, setFitMode] = useState(FIT_PAGE);  // 'width' | 'page' | null
  const [rotation, setRotation] = useState(0);
  const [showThumbs, setShowThumbs] = useState(false);
  const [pdf, setPdf] = useState(null);
  const [aspects, setAspects] = useState({});       // T2491: height/width of each page, unrotated
  const [dims, setDims] = useState({ w: 0, h: 0 });  // native page size in px (viewport scale 1)
  const [box, setBox] = useState({ w: 800, h: 600 });
  const [zoomStr, setZoomStr] = useState('100');
  const [zoomEditing, setZoomEditing] = useState(false);

  const [findOpen, setFindOpen] = useState(false);
  const [searched, setSearched] = useState(false);  // T2491: the text is read from the first search on
  const pagesText = usePdfText(pdf, searched);
  const [query, setQuery] = useState('');
  const [matchCount, setMatchCount] = useState(0);
  const [activeMatch, setActiveMatch] = useState(0);

  const scrollRef = useRef(null);
  const thumbsRef = useRef(null);
  const stackRef = useRef(null);     // T1337: the page stack, scaled by CSS while pinching
  const pinchAnchor = useRef(null);  // T1337: where the pinch left the document, until the re-render lands
  const pinchDeadline = useRef(null);// T1358: last resort if the pages never resize (render failed)
  const renderWidthRef = useRef(1);  // T1358: the width the pages are heading for
  const pageEls = useRef({});
  const rootRef = useRef(null);
  const findInputRef = useRef(null);
  const marksRef = useRef([]);
  const effRef = useRef(1);
  // T1238: prefer the Blob ITSELF over its blob: URL. react-pdf reads a Blob
  // through FileReader (Document.js: isBlob -> loadFromFile), so pdf.js makes no
  // request at all; handed a `blob:` string it fetches, which goes through CSP
  // `connect-src` -- and that list has no `blob:` (T1227/T1230), so enforcing the
  // policy turned every generated PDF into "Failed to load PDF.". `src` is still
  // required and still used: Print renders it in an iframe (frame-src blob: is
  // allowed) and Save hands it to a download anchor (not subject to CSP).
  const fileProp = useMemo(() => data ?? src, [data, src]);

  const measure = useCallback(() => {
    const el = scrollRef.current;
    if (el) setBox({ w: el.clientWidth, h: el.clientHeight });
  }, []);
  useEffect(() => {
    const el = scrollRef.current;
    if (!el || typeof ResizeObserver === 'undefined') return undefined;
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    measure();
    return () => ro.disconnect();
  }, [measure]);
  useEffect(() => {
    const id = requestAnimationFrame(measure);
    return () => cancelAnimationFrame(id);
  }, [numPages, showThumbs, findOpen, measure]);

  // ---- effective scale (absolute) ----
  const rotated = rotation % 180 !== 0;
  const nativeW = dims.w || 600;
  const nativeH = dims.h || 848;
  const fitWRef = rotated ? nativeH : nativeW;
  const fitHRef = rotated ? nativeW : nativeH;
  let eff = scale;
  if (fitMode === FIT_WIDTH) eff = (box.w - 28) / fitWRef;
  else if (fitMode === FIT_PAGE) eff = (box.h - 32) / fitHRef;
  eff = clampScale(eff);
  effRef.current = eff;
  const renderWidth = Math.round(nativeW * eff);
  renderWidthRef.current = renderWidth;   // T1358: what settlePinch waits for the canvas to become
  const pageAspect = nativeH / nativeW;
  const pct = Math.round(eff * 100);

  // keep the zoom field in sync with the real % unless the user is typing
  useEffect(() => { if (findOpen) setSearched(true); }, [findOpen]);
  useEffect(() => { if (!zoomEditing) setZoomStr(String(pct)); }, [pct, zoomEditing]);

  const zoomBy = useCallback((f) => {
    setScale(clampScale(effRef.current * f));
    setFitMode(null);
  }, []);
  const applyZoom = useCallback(() => {
    const v = parseInt(zoomStr, 10);
    if (!Number.isNaN(v) && v > 0) { setScale(clampScale(v / 100)); setFitMode(null); }
    setZoomEditing(false);
  }, [zoomStr]);

  const onLoad = useCallback(async (doc) => {
    setNumPages(doc.numPages);
    setPdf(doc);
    try {
      const first = await doc.getPage(1);
      const vp = first.getViewport({ scale: 1 });
      setDims({ w: vp.width, h: vp.height });
      // T2491: the size of every page, so a page not drawn yet holds its real place.
      const sizes = {};
      for (let i = 1; i <= doc.numPages; i += 1) {
        const { width, height } = (await doc.getPage(i)).getViewport({ scale: 1, rotation: 0 });
        sizes[i] = height / width;
      }
      setAspects(sizes);
    } catch (e) { /* keep default dims */ }
  }, []);
  const slotHeight = (n, width) => {
    const a = aspects[n] || pageAspect;
    return Math.floor(width * (rotated ? 1 / a : a));
  };

  useEffect(() => {
    const el = scrollRef.current;
    if (!el || !numPages) return undefined;
    const io = new IntersectionObserver((entries) => {
      const vis = entries.filter((e) => e.isIntersecting)
        .sort((a, b) => b.intersectionRatio - a.intersectionRatio)[0];
      if (vis) {
        const n = Number(vis.target.getAttribute('data-page'));
        if (n) { setPage(n); setPageInput(String(n)); }
      }
    }, { root: el, threshold: [0.25, 0.5, 0.75] });
    Object.values(pageEls.current).forEach((n) => n && io.observe(n));
    return () => io.disconnect();
  }, [numPages, renderWidth, rotation]);

  const scrollToPage = useCallback((n, far) => {   // far: jump, or every page on the way is drawn (T2491)
    const t = pageEls.current[n];
    if (t && scrollRef.current) scrollRef.current.scrollTo({ top: t.offsetTop - 8, behavior: far ? 'auto' : 'smooth' });
  }, []);
  const goPage = (n) => {
    const c = Math.max(1, Math.min(numPages || 1, n));
    setPage(c); setPageInput(String(c)); scrollToPage(c, Math.abs(c - page) > 3);
  };
  // Jump to a page from the results list AND move the active match there, so the
  // counter and next/prev continue from the clicked occurrence.
  const goToPageMatch = (pageNum) => {
    goPage(pageNum);
    const marks = marksRef.current;
    const idx = marks.findIndex((m) => {
      const w = m.closest('[data-page]');
      return w && Number(w.getAttribute('data-page')) === pageNum;
    });
    if (idx >= 0) setActiveMatch(idx);
  };

  const collectMarks = useCallback(() => {
    const root = scrollRef.current;
    if (!root) return;
    const list = Array.from(root.querySelectorAll('mark.pdfhl'));
    const before = marksRef.current;
    marksRef.current = list;
    setMatchCount(list.length);
    setActiveMatch((prev) => {   // T2491: marks arrive page by page; stay on the same one
      const at = list.indexOf(before[prev]);
      return at >= 0 ? at : Math.max(0, Math.min(prev, list.length - 1));
    });
  }, []);
  // T2491: a page's text layer can be ready long after the query was typed.
  const collectTimer = useRef(null);
  const onTextLayer = useCallback(() => {
    clearTimeout(collectTimer.current);
    collectTimer.current = setTimeout(collectMarks, 120);
  }, [collectMarks]);
  useEffect(() => () => clearTimeout(collectTimer.current), []);
  useEffect(() => {
    if (!query) { marksRef.current = []; setMatchCount(0); setActiveMatch(0); return undefined; }
    const t = setTimeout(collectMarks, 300);
    return () => clearTimeout(t);
  }, [query, pagesText, renderWidth, collectMarks]);
  useEffect(() => {
    const list = marksRef.current;
    list.forEach((m, i) => m.classList.toggle('active', i === activeMatch));
    const cur = list[activeMatch];
    if (!cur) return;
    const away = Math.abs(cur.getBoundingClientRect().top - scrollRef.current.getBoundingClientRect().top);
    cur.scrollIntoView({ block: 'center', behavior: away > 3 * box.h ? 'auto' : 'smooth' });   // T2491: far = jump, as in goPage
    // eslint-disable-next-line react-hooks/exhaustive-deps -- a resize must not scroll
  }, [activeMatch, matchCount]);
  const nextMatch = () => { if (matchCount) setActiveMatch((i) => (i + 1) % matchCount); };
  const prevMatch = () => { if (matchCount) setActiveMatch((i) => (i - 1 + matchCount) % matchCount); };

  const customText = useCallback((textItem) => markMatches(textItem.str, query), [query]);
  const results = useMemo(() => findInPages(pagesText, query), [query, pagesText]);
  const hitPages = useMemo(() => new Set(results.map((r) => r.page)), [results]);

  // keyboard: Ctrl+F -> our find; arrows -> pages; +/- -> zoom
  useEffect(() => {
    const onKey = (e) => {
      const k = e.key;
      if ((e.ctrlKey || e.metaKey) && (k === 'f' || k === 'F')) {
        e.preventDefault(); e.stopPropagation();
        setFindOpen(true);
        setTimeout(() => findInputRef.current && findInputRef.current.focus(), 0);
        return;
      }
      const tag = (e.target && e.target.tagName) || '';
      if (tag === 'INPUT' || tag === 'TEXTAREA') return;
      if (k === 'ArrowRight' || k === 'PageDown') { e.preventDefault(); goPage(page + 1); }
      else if (k === 'ArrowLeft' || k === 'PageUp') { e.preventDefault(); goPage(page - 1); }
      else if (k === '+' || k === '=') { zoomBy(1.1); }
      else if (k === '-' || k === '_') { zoomBy(0.9); }
    };
    window.addEventListener('keydown', onKey, true);
    return () => window.removeEventListener('keydown', onKey, true);
  }, [page, numPages, zoomBy]);

  // Ctrl/Cmd + wheel -> zoom the document (not the browser). Bound to the always-
  // mounted root (the scroll container is hidden behind Document's loading state
  // at first mount, so binding there would miss). Non-passive so preventDefault works.
  useEffect(() => {
    const el = rootRef.current;
    if (!el) return undefined;
    const onWheel = (e) => {
      if (!(e.ctrlKey || e.metaKey)) return;
      e.preventDefault();
      zoomBy(e.deltaY > 0 ? 0.9 : 1.1);
    };
    el.addEventListener('wheel', onWheel, { passive: false });
    return () => el.removeEventListener('wheel', onWheel);
  }, [zoomBy]);

  // T1337: after the pinch commits, the document point that sat between the
  // fingers goes back to where the fingers left it.
  //
  // T1358 (the maintainer, phone): it went to the document's TOP-LEFT CORNER instead, and
  // the reason is WHEN this ran, not the arithmetic. react-pdf 10.4.1 gives the
  // canvas its size in a PASSIVE effect (Page/Canvas.js `drawPageOnCanvas` sets
  // style.width/height after `page.render` resolves) and the page element itself
  // declares no width at all (Page.js: `min-width: min-content`). So in the
  // commit that raises `renderWidth` the pages are still the OLD size, the scroll
  // container's extent with them -- and a scrollLeft/scrollTop assignment is
  // CLAMPED to the extent that exists at that moment. From Fit page (the default,
  // whole page visible) that maximum is 0 on both axes, so both landed on 0: the
  // corner. The correction therefore waits for the pages to actually take their
  // new size, which is what `settlePinch` checks -- and until it lands the pinch
  // PREVIEW stays on screen, so the zoom the fingers made never snaps back for
  // the frames pdf.js needs. The two states are the same picture by construction
  // (the preview scales about the very point the scroll then puts back), so the
  // handover is invisible.
  const settlePinch = useCallback((force = false) => {
    const a = pinchAnchor.current;
    const s = stackRef.current, sc = scrollRef.current;
    if (!a || !s || !sc) return;
    // "Has the page taken its new size?" is asked of the CANVAS, because the
    // stack passes through a size that is neither the old one nor the new one:
    // while pdf.js re-rasterises, react-pdf's canvas has no CSS width, and a
    // canvas without one falls back to its intrinsic 300x150 default. Measured
    // here on 2026-09-03: 361 -> 300 -> 1566, and a first cut of this fix took
    // the 300 for the new layout, corrected against a container that still had
    // no scroll extent, and left the corner bug exactly where it was.
    const cv = s.querySelector('canvas');
    const cw = cv ? parseFloat(cv.style.width) : NaN;   // '' while re-rasterising -> NaN -> wait
    if (!force && !(Math.abs(cw - renderWidthRef.current) <= 2)) return;
    // Past this point the pinch is settling: the preview comes down (so the
    // measurement is of the LAYOUT box, never of the transform) and the scroll
    // takes over in the same frame.
    s.style.transform = '';
    const r = s.getBoundingClientRect();
    pinchAnchor.current = null;
    if (pinchDeadline.current) { clearTimeout(pinchDeadline.current); pinchDeadline.current = null; }
    s.style.willChange = '';
    sc.scrollLeft += (r.left + a.ox * a.acc) - (a.cx + a.tx);
    sc.scrollTop += (r.top + a.oy * a.acc) - (a.cy + a.ty);
  }, []);

  // T1337: two-finger pinch zooms the document. pdf.js re-rasterises EVERY page
  // on a scale change (tens of ms each), so the gesture itself never touches
  // `scale` -- the first cut committed every 150 ms and the maintainer's phone showed it
  // as a stutter next to the canvas viewers. Instead the page stack is scaled
  // with a CSS transform about the point between the fingers (composited, so it
  // follows every pixel of travel) and the real re-render happens ONCE when the
  // fingers lift. The scroll container keeps `touch-action: pan-x pan-y`: one
  // finger still scrolls, only the browser's own pinch-zoom is taken away.
  useEffect(() => {
    const el = rootRef.current;
    if (!el) return undefined;
    let acc = 1, tx = 0, ty = 0, origin = null;
    const clearPreview = () => {
      const s = stackRef.current;
      if (s) { s.style.transform = ''; s.style.willChange = ''; }
    };
    const resetGesture = () => { acc = 1; tx = 0; ty = 0; origin = null; };
    const drop = () => {
      pinchAnchor.current = null;
      if (pinchDeadline.current) { clearTimeout(pinchDeadline.current); pinchDeadline.current = null; }
    };
    const pinch = attachPinch(el, {
      onStart: () => { drop(); clearPreview(); resetGesture(); },
      onPinch: ({ factor, cx, cy, dx, dy }) => {
        const s = stackRef.current;
        if (!s) return;
        if (!origin) {
          const r = s.getBoundingClientRect();
          origin = { ox: cx - r.left, oy: cy - r.top, cx, cy };
          s.style.transformOrigin = `${origin.ox}px ${origin.oy}px`;
          s.style.willChange = 'transform';
        }
        // the on-screen scale respects the same bounds as the real one
        const eff = effRef.current;
        acc = clampScale(eff * acc * factor) / eff;
        tx += dx; ty += dy;
        s.style.transform = `translate(${tx}px, ${ty}px) scale(${acc})`;
      },
      onEnd: () => {
        if (origin && Math.abs(acc - 1) > 0.02) {
          pinchAnchor.current = { ...origin, acc, tx, ty };
          // The preview stays up; settlePinch takes it down together with the
          // scroll fix. If the pages never resize (a render that failed, a zoom
          // the clamp swallowed) this releases the screen anyway.
          if (pinchDeadline.current) clearTimeout(pinchDeadline.current);
          pinchDeadline.current = setTimeout(() => { pinchDeadline.current = null; settlePinch(true); }, 1500);
          zoomBy(acc);
        } else {
          clearPreview();
        }
        resetGesture();
      },
    });
    return () => { pinch.detach(); drop(); clearPreview(); };
  }, [zoomBy, settlePinch]);

  // T1358: the pages taking their new size IS the trigger. ResizeObserver fires
  // before paint, so the swap from preview to settled scroll costs no frame.
  // The layout effect covers the case where the size is already there (a cached
  // page pdf.js hands back synchronously).
  useLayoutEffect(() => { settlePinch(); }, [renderWidth, settlePinch]);
  useEffect(() => {
    const s = stackRef.current;
    if (!s || typeof ResizeObserver === 'undefined') return undefined;
    const ro = new ResizeObserver(() => settlePinch());
    ro.observe(s);
    return () => ro.disconnect();
  }, [numPages, settlePinch]);

  const toggleFull = () => {
    const el = rootRef.current;
    if (!el) return;
    if (document.fullscreenElement) document.exitFullscreen();
    else if (el.requestFullscreen) el.requestFullscreen();
  };

  const btn = { display: 'inline-flex', alignItems: 'center', justifyContent: 'center', width: 30, height: 30, border: 'none', background: 'transparent', color: '#e5e7eb', borderRadius: 'calc(8px * var(--radius-factor, 1))', cursor: 'pointer' };
  const sep = { width: 1, height: 20, background: '#4b5563', margin: '0 4px' };

  return (
    <div ref={rootRef} style={{ display: 'flex', flexDirection: 'column', width: '100%', height: '100%', background: '#1f2430', borderRadius: 'calc(8px * var(--radius-factor, 1))', overflow: 'hidden' }}>
      <style>{`
        .pdfv-doc { display:flex; flex:1; min-height:0; width:100%; }
        mark.pdfhl { background:#fde047; color:#111; }
        mark.pdfhl.active { background:#fb923c; }
        .pdfv-thumb { cursor:pointer; border:2px solid transparent; border-radius:4px; margin:0 auto 8px; width:124px; }
        .pdfv-thumb.cur { border-color:#fb923c; }
        .pdfv-input { width:44px; text-align:center; background:#111827; color:#e5e7eb; border:1px solid #374151; border-radius:4px; height:24px; }
      `}</style>

      <div style={{ display: 'flex', alignItems: 'center', gap: 4, padding: '6px 8px', background: '#111827', color: '#e5e7eb', flexWrap: 'wrap' }}>
        <button title="Thumbnails" style={{ ...btn, background: showThumbs ? '#374151' : 'transparent' }} onClick={() => setShowThumbs((v) => !v)}><PanelLeft size={16} /></button>
        <span style={sep} />
        <input className="pdfv-input" value={pageInput}
          onChange={(e) => setPageInput(e.target.value.replace(/[^0-9]/g, ''))}
          onKeyDown={(e) => { if (e.key === 'Enter') goPage(Number(pageInput) || 1); }} />
        <span className="text-sm" style={{ opacity: 0.8 }}>/ {numPages || '\u2014'}</span>
        <button title="Previous page" style={btn} onClick={() => goPage(page - 1)}><ChevronUp size={16} /></button>
        <button title="Next page" style={btn} onClick={() => goPage(page + 1)}><ChevronDown size={16} /></button>
        <span style={sep} />
        <button title="Zoom out" style={btn} onClick={() => zoomBy(0.9)}><ZoomOut size={16} /></button>
        <input className="pdfv-input" style={{ width: 52 }} title="Zoom (type a % and press Enter)"
          value={zoomEditing ? zoomStr : pct + '%'}
          onFocus={() => { setZoomEditing(true); setZoomStr(String(pct)); }}
          onChange={(e) => setZoomStr(e.target.value.replace(/[^0-9]/g, ''))}
          onKeyDown={(e) => { if (e.key === 'Enter') { applyZoom(); e.target.blur(); } }}
          onBlur={applyZoom} />
        <button title="Zoom in" style={btn} onClick={() => zoomBy(1.1)}><ZoomIn size={16} /></button>
        <span style={sep} />
        <button title="Fit width" style={{ ...btn, background: fitMode === FIT_WIDTH ? '#374151' : 'transparent' }} onClick={() => setFitMode(FIT_WIDTH)}><MoveHorizontal size={16} /></button>
        <button title="Fit page" style={{ ...btn, background: fitMode === FIT_PAGE ? '#374151' : 'transparent' }} onClick={() => setFitMode(FIT_PAGE)}><MoveVertical size={16} /></button>
        <button title="Rotate" style={btn} onClick={() => setRotation((r) => (r + 90) % 360)}><RotateCw size={16} /></button>
        <span style={sep} />
        <button title="Search (Ctrl+F)" style={btn} onClick={() => { setFindOpen((v) => !v); setTimeout(() => findInputRef.current && findInputRef.current.focus(), 0); }}><Search size={16} /></button>
        <button title="Print" style={btn} onClick={() => printPdf(freshFileUrl(src))}><Printer size={16} /></button>
        <button title="Download" style={btn} onClick={() => downloadPdf(freshFileUrl(src), fileName)}><Download size={16} /></button>
        <button title="Fullscreen" style={btn} onClick={toggleFull}><Maximize2 size={16} /></button>

        {findOpen && (
          <div style={{ display: 'flex', alignItems: 'center', gap: 4, marginLeft: 'auto', background: '#0b0f19', padding: '3px 6px', borderRadius: 'calc(8px * var(--radius-factor, 1))' }}>
            <input ref={findInputRef} className="pdfv-input" style={{ width: 160, textAlign: 'left', padding: '0 6px' }}
              placeholder="" value={query} onChange={(e) => setQuery(e.target.value)}
              onKeyDown={(e) => { if (e.key === 'Enter') { if (e.shiftKey) prevMatch(); else nextMatch(); } if (e.key === 'Escape') { e.stopPropagation(); setFindOpen(false); } }} />
            <span className="text-xs" style={{ minWidth: 44, textAlign: 'center', opacity: 0.85 }}>{matchCount ? (activeMatch + 1) + '/' + matchCount : (query ? '0/0' : '')}</span>
            <button style={btn} onClick={prevMatch} title="Previous match"><ArrowUp size={14} /></button>
            <button style={btn} onClick={nextMatch} title="Next match"><ArrowDown size={14} /></button>
            <button style={btn} onClick={() => { setFindOpen(false); setQuery(''); }} title="Close"><X size={14} /></button>
          </div>
        )}
      </div>

      <div style={{ display: 'flex', flex: 1, minHeight: 0, position: 'relative' }}>
        <Document file={fileProp} onLoadSuccess={onLoad} className="pdfv-doc"
          externalLinkTarget="_blank" externalLinkRel="noopener noreferrer"
          loading={<div style={{ margin: 'auto', color: '#9ca3af', padding: 20 }}>Loading PDF...</div>}
          error={<div style={{ margin: 'auto', color: '#f87171', padding: 20 }}>{errorText}</div>}>

          {showThumbs && numPages > 0 && (
            <div ref={thumbsRef} style={{ width: 150, flex: '0 0 150px', overflowY: 'auto', background: '#171b26', padding: '10px 6px', borderRight: '1px solid #2b3240' }}>
              {Array.from({ length: numPages }, (_, i) => i + 1).map((n) => (
                <div key={n} className={'pdfv-thumb ' + (n === page ? 'cur' : '')} onClick={() => goPage(n)}>
                  <LazySlot rootRef={thumbsRef} width={120} height={slotHeight(n, 120)}>
                    {(near) => near && <Thumbnail pageNumber={n} width={120} onItemClick={({ pageNumber }) => goPage(pageNumber)} loading="" />}
                  </LazySlot>
                  <div className="text-2xs" style={{ textAlign: 'center', color: '#9ca3af' }}>{n}</div>
                </div>
              ))}
            </div>
          )}

          <div ref={scrollRef} style={{ flex: 1, minWidth: 0, overflow: 'auto', background: '#2b303c', padding: 14, textAlign: 'center', touchAction: 'pan-x pan-y' }}>
            <div ref={stackRef} style={{ width: 'fit-content', margin: '0 auto' }}>
            {Array.from({ length: numPages }, (_, i) => i + 1).map((n) => (
              <div key={n} data-page={n} ref={(el) => { pageEls.current[n] = el; }}
                style={{ margin: '0 auto 14px', width: 'fit-content', boxShadow: '0 1px 6px rgba(0,0,0,0.4)', background: '#fff' }}> {/* edablo-lint-allow-shadow (PDF paper page) */}
                {/* T2491: a page away from the screen is drawn when it comes near; one with a
                    match gets its text layer alone, so next/previous can count and reach it. */}
                <LazySlot rootRef={scrollRef} width={renderWidth} height={slotHeight(n, renderWidth)}>
                  {(near) => (near || hitPages.has(n)) && (
                    <Page pageNumber={n} width={renderWidth} rotate={rotation} renderMode={near ? 'canvas' : 'none'}
                      renderTextLayer renderAnnotationLayer customTextRenderer={customText} onRenderTextLayerSuccess={onTextLayer}
                      loading={<div style={{ width: renderWidth, height: slotHeight(n, renderWidth), background: '#fff' }} />} />
                  )}
                </LazySlot>
              </div>
            ))}
            </div>
          </div>

          {findOpen && query && (
            <div style={{ position: 'absolute', top: 0, right: 0, bottom: 0, width: 230, overflowY: 'auto', background: 'rgba(23,27,38,0.90)', backdropFilter: 'blur(2px)', WebkitBackdropFilter: 'blur(2px)', borderLeft: '1px solid #2b3240', boxShadow: '-6px 0 16px rgba(0,0,0,0.4)', color: '#e5e7eb', zIndex: 5 }}> {/* edablo-lint-allow-shadow (viewer drawer, directional) */}
              <div className="text-xs" style={{ padding: '8px 10px', color: '#9ca3af', borderBottom: '1px solid #2b3240' }}>
                {results.reduce((s, r) => s + r.count, 0)} matches / {results.length} pages
              </div>
              {results.map((r) => (
                <div key={r.page} onClick={() => goToPageMatch(r.page)} className="text-xs" style={{ padding: '8px 10px', cursor: 'pointer', borderBottom: '1px solid #222836' }}>
                  <div style={{ fontWeight: 600, marginBottom: 2 }}>Page {r.page} ({r.count})</div>
                  <div style={{ color: '#9ca3af', lineHeight: 1.3 }}>{r.snip}</div>
                </div>
              ))}
            </div>
          )}
        </Document>
      </div>
    </div>
  );
}
