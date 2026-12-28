// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Scanner/index.jsx
// T1303: Barcode / QR scanner -- a code read by the phone camera (or typed by a
// USB scanner, which is a keyboard that presses Enter) finds the matching row
// of one table, or appends a row carrying the code.
//
// Two decoders, one code path: the browser's own BarcodeDetector where it
// exists and works (Android Chrome, ChromeOS, macOS Chrome), and ZXing
// (@zxing/browser, loaded on first use so it never touches the initial
// bundle) everywhere else -- Safari, Firefox, desktop Linux Chromium. The
// widget does not know which one fired; both hand back a string.
//
// Lookup = one filtered row fetch through the widget context (the same gates
// and developer filter every data widget honours), keyed on the configured
// code field with the FilterControl "equal" operator. Append = addBrRow with
// the code in that field, registered on the global undo stack (T136).
//
// config keys: tableId, codeFieldId ("field_N"), labelFieldId ("field_N" | ''),
//   onHit 'open' | 'card' (open the record at once, or show a card with an Open
//   button), hitFields ([{fieldId, label}] shown under the label of a hit, T2311),
//   allowAppend (offer "Add a row with this code" on a miss),
//   startOnLoad (camera starts with the page), plus the CommonFields chrome.

import { useState, useEffect, useMemo, useRef, useCallback, useContext } from 'react';
import { useTranslation } from 'react-i18next';   // T1447: worker-facing chrome goes through t()
import { ScanLine, Camera, CameraOff, Search, Loader2, AlertTriangle } from 'lucide-react';
import { getBrFields, getBrTableData, addBrRow, deleteBrRow, restoreBrRows } from '../../api/baserow';
import { undoStore } from '../../state/undoStore';   // T136: the append registers its inverse
import { toWhereString, andWhereStrings } from '../../components/FilterControl/utils';
import { scanWhere, appendValue, codeFitsField } from './scanMatch';   // T1569: the two data-changing pieces, testable
import { PageIdContext } from '../../context/PageIdContext';
import { useAuth } from '../../context/AuthContext';   // T1404: Open record is per ROLE
import { canSeeByPerms } from '../../utils/roles';
import WidgetHeader from '../../components/WidgetHeader';
import { HEADING_SIZE } from '../../utils/textSizes';
import useOpenRecord from '../../hooks/useOpenRecord';   // T1484: the hook is the only sender -- it stamps the record-nesting depth
import usePrintState from '../../hooks/usePrintState';   // T1397: the hit log is what this widget shows
import { cellText } from '../../utils/cellText';   // T1567: the one projection the table shows -- the maintainer 2026-09-06
import { rowFieldsParam } from '../../utils/rowFieldsParam';   // T1449
import { isTouchUI } from '../../utils/touchUI';   // T1470: a desktop scans with USB, a tablet with the camera
import { SetupIssueStrip } from '../../components/WidgetStates';   // T1491: four copies of this strip appeared in one week
import { getFieldMeta } from '../../api/builder';
import { applyFieldMeta } from '../../utils/fieldMeta';   // T2311: a value on the card is formatted like the table's cell
import { hitCells, scanPrintState } from './scanHit';   // T2311: the picked fields of a hit
import { useHeightCap } from '../useHeightCap';   // T2663
import ScanHitCard from './ScanHitCard';   // T2308: the result card, out of the widget for the size cap

const rid = row => row?.Id ?? row?.id;
const DUP_WINDOW_MS = 2500;   // a code counts again only after it has been OUT of the picture this long
const MAX_RECENT = 20;

// Native detector, or null when the browser lacks it. Linux desktop Chromium
// exposes the constructor and then rejects every detect(); that surfaces as a
// caught error below and flips the widget to ZXing for the rest of the session.
function nativeDetector() {
  try {
    if (typeof window === 'undefined' || !('BarcodeDetector' in window)) return null;
    return new window.BarcodeDetector();
  } catch { return null; }
}

export default function ScannerWidget({ config = {}, widgetId = null, actionWidgetId = null, extraFilters = '', onHeightChange = null }) {
  const { t } = useTranslation('common');   // T1447
  const {
    tableId, codeFieldId = '', labelFieldId = '', hitFields = null, filters,
    onHit = 'card', allowAppend = true, startOnLoad = false,
    allowOpenRecord = true, allowOpenRecordPerms = null,   // T1404: Interactions chapter, per role
    title = '', titleMode = 'visible', titleIcon = null, headingSize = 'sm', align = 'left',
    description = '', descriptionMode = 'visible', descriptionIcon = null,
  } = config;
  const pageId = useContext(PageIdContext);
  const { user } = useAuth();
  const canOpen = allowOpenRecord !== false && canSeeByPerms(allowOpenRecordPerms, user)   // T1404
    && !!config.recordLayoutId;
   // T1464: and a layout must be PICKED. Without this the widget still showed the
   // affordance, and the click ended on a modal written for the designer --
   // "No record layout selected. Pick one in the widget setup." -- shown to a user
   // who has no way into the setup. An affordance leading nowhere is worse than
   // none (the widget's own T1372 rule); the designer gets a rail dot instead.
  // T1404: a role that may not open records still scans -- 'open' on a hit degrades to the card, never to silence,
  // and the card SAYS so, so a designer who set 'open' can tell the override from a plain 'card' setting.
  const roleOverridesOpen = onHit === 'open' && !canOpen;
  const effOnHit = roleOverridesOpen ? 'card' : onHit;
  const wid = actionWidgetId || widgetId;

  const [schema, setSchema] = useState([]);
  const [typed, setTyped] = useState('');
  const [busy, setBusy] = useState(false);
  const [hit, setHit] = useState(null);        // {code, rows:[...]} | null
  const [err, setErr] = useState(null);
  const [recent, setRecent] = useState([]);    // [{code, status:'found'|'added'|'missing'|'many', rowId, label, at}]
  const [camOn, setCamOn] = useState(false);
  const [camErr, setCamErr] = useState(null);
  const [engine, setEngine] = useState(null);  // 'native' | 'zxing' | null
  const inputRef = useRef(null), rootRef = useRef(null), bodyRef = useRef(null);
  const grow = !!onHeightChange;   // T2663: stacked on a phone, as tall as its content
  useHeightCap({ config, onHeightChange, rootRef, scrollRef: bodyRef, contentKey: 1, defaultAuto: true });
  const videoRef = useRef(null);
  const streamRef = useRef(null);
  const loopRef = useRef(null);
  const zxingRef = useRef(null);
  // T1431: a generation counter for the CAMERA, the same device the lookups
  // already use (`gen` below). startCamera has three awaits; an unmount landing
  // between any two of them ran the cleanup while `streamRef` was still null, so
  // stopCamera had nothing to stop -- and the code after the await then assigned
  // the stream and started the decode loop with nobody left to turn them off.
  // Measured shape: startOnLoad under StrictMode does it on every dev mount; in
  // production a navigation within ~300 ms of opening the page is enough. A live
  // camera light after leaving the page is a privacy problem, not a tidiness one.
  const camGen = useRef(0);
  const lastRef = useRef({ code: '', at: 0 });
  const handleRef = useRef(null);

  useEffect(() => {
    if (!tableId) { setSchema([]); return; }
    Promise.all([getBrFields(tableId, pageId, wid), getFieldMeta(tableId).catch(() => ({}))])
      .then(([r, m]) => setSchema((r?.fields ?? []).map(f => applyFieldMeta(f, m?.fields?.[f.id] ?? {})))).catch(() => setSchema([]));
  }, [tableId, pageId, wid]);

  const codeField = useMemo(() => schema.find(f => String(f.id) === String(codeFieldId)) ?? null, [schema, codeFieldId]);
  const labelField = useMemo(() => (labelFieldId && schema.find(f => String(f.id) === String(labelFieldId))) || schema.find(f => f.primary) || null, [schema, labelFieldId]);
  const cells = useMemo(() => hitCells(hitFields, schema), [hitFields, schema]);   // T2311
  const setupIssue = !tableId ? t('scanner.setupTable') : !codeField ? t('scanner.setupCodeField') : null;
  // T1470: read at render, like every other isTouchUI() caller -- the marker and
  // the media query settle before first paint and do not flip mid-session (T1514).
  const usbFirst = !isTouchUI();
  const devWhere = useMemo(() => andWhereStrings([toWhereString(filters || null), extraFilters]), [filters, extraFilters]);

  const openRec = useOpenRecord();
  const openRecord = useCallback((rowId) => {
    if (!canOpen) return;   // T1404
    openRec({ tableId, rowId, pageId, widgetId: wid, layoutId: config.recordLayoutId || null });
  }, [openRec, tableId, pageId, wid, config.recordLayoutId, canOpen]);

  // T1470: a USB scanner IS a keyboard -- it types the code and sends Enter, so
  // the code field must already hold focus or the scan lands nowhere. Nothing on
  // screen says otherwise: the field looks ready, and Help promises the scanner
  // "needs no camera at all", so the first scan of every shift was swallowed and
  // the operator learned to click the field first, with a scanner in one hand.
  //
  // Focus is taken back at every point a scan cycle ENDS (lookup, append,
  // dismiss), never when the cycle ended by opening a record -- the record modal
  // is where the viewer is looking, and yanking focus out of it would trade one
  // annoyance for a worse one.
  const focusInput = useCallback((force = false) => {
    const el = inputRef.current;
    if (!el || el.disabled) return;
    // On mount, take focus only if nobody holds it: a page can carry two Scanners,
    // and a viewer typing in another widget must not have the caret stolen.
    // `force` is for the moments the viewer just finished a scan in THIS widget.
    const held = document.activeElement;
    if (!force && held && held !== document.body && held !== el) return;
    // preventScroll: a Scanner below the fold must not scroll the page on load.
    try { el.focus({ preventScroll: true }); } catch { el.focus(); }
  }, []);

  const remember = (entry) => setRecent(r => [{ ...entry, at: Date.now() }, ...r].slice(0, MAX_RECENT));

  usePrintState(wid, () => scanPrintState({ hit, recent, codeField, cells }));   // T1397 / T2311: scanHit.js says why this state is the object itself

  const lookup = useCallback(async (raw) => {
    const code = String(raw ?? '').trim();
    if (!code || !codeField || busy) return;
    const now = Date.now();
    // A label that stays in front of the lens is decoded on every frame. The
    // timestamp is refreshed on each sighting, so the code fires once and then
    // only after it has been out of the picture for DUP_WINDOW_MS -- not every
    // 2.5 s while it sits there (measured on the sandbox: four "scans" of one QR).
    if (code === lastRef.current.code && now - lastRef.current.at < DUP_WINDOW_MS) { lastRef.current.at = now; return; }
    lastRef.current = { code, at: now };
    setBusy(true); setErr(null); setHit(null);
    let openedRecord = false;   // T1470: the one ending that must NOT pull focus back
    try {
      // T2308: a text code against a NUMBER code field cannot match anything --
      // say which field is wrong instead of asking the server a question with no answer.
      if (!codeFitsField(codeField, code)) {
        remember({ code, status: 'missing', rowId: null, label: '' });
        setHit({ code, rows: [], notNumber: true });
        return;
      }
      const where = scanWhere(codeField, code, devWhere);   // T1569
      // T1449: ask for the two columns this widget reads, not for every column of
      // every hit. The schema is already in hand here, so there is no extra
      // round-trip to pay for it -- and a scan on a wide table was fetching 234
      // columns to render a label (utils/rowFieldsParam.js: 141 MB / 28.4 s vs
      // 2.6 MB / 0.59 s on the same table).
      const cols = rowFieldsParam(schema, [codeFieldId, labelField?.id, ...cells.map(c => c.field.id)]);
      const res = await getBrTableData(tableId, 50, cols, where, pageId, wid);
      const rows = (res?.list ?? []).map(r => ({ id: rid(r), label: cellText(labelField ? r[labelField.title] : '') || ('#' + rid(r)), row: r }));
      if (rows.length === 1 && effOnHit === 'open') {
        openRecord(rows[0].id);
        openedRecord = true;
        remember({ code, status: 'found', rowId: rows[0].id, label: rows[0].label });
        setHit({ code, rows, opened: true });
      } else {
        remember({ code, status: rows.length === 0 ? 'missing' : rows.length === 1 ? 'found' : 'many', rowId: rows[0]?.id ?? null, label: rows[0]?.label ?? '' });
        setHit({ code, rows });
      }
    } catch (e) {
      setErr(e?.message || t('scanner.lookupFailed'));
    } finally {
      setBusy(false);
      setTyped('');
      if (!openedRecord) focusInput(true);   // T1470: ready for the next scan
    }
  }, [codeField, busy, devWhere, tableId, pageId, wid, labelField, effOnHit, openRecord, schema, codeFieldId, cells, focusInput, t]);
  handleRef.current = lookup;

  // Append a row that carries the code. T136: one undo step -- undo deletes
  // the row, redo restores it from Baserow's trash.
  const append = async () => {
    if (!hit?.code || !codeField || busy) return;
    setBusy(true); setErr(null);
    let openedRecord = false;
    try {
      const row = await addBrRow(tableId, { [codeField.title]: appendValue(codeField, hit.code) }, null, pageId, wid);   // T1569
      const id = rid(row);
      if (id != null) {
        undoStore.recordAction({
          label: t('scanner.undoAddedRow', { code: hit.code }), op: 'row-add',
          undo: () => deleteBrRow(tableId, id, pageId, wid),
          redo: () => restoreBrRows(tableId, [id]),
        });
        remember({ code: hit.code, status: 'added', rowId: id, label: hit.code });
        setHit({ code: hit.code, rows: [{ id, label: hit.code }], added: true });
        if (effOnHit === 'open') { openRecord(id); openedRecord = true; }
      }
    } catch (e) {
      setErr(e?.message || t('scanner.addFailed'));
    } finally {
      setBusy(false);
      if (!openedRecord) focusInput(true);   // T1470: the hands are still on the scanner
    }
  };

  // ── Camera ────────────────────────────────────────────────────────────────
  const stopCamera = useCallback(() => {
    camGen.current += 1;   // T1431: anything still awaiting a start is now stale
    if (loopRef.current) { clearTimeout(loopRef.current); loopRef.current = null; }
    try { zxingRef.current?.stop?.(); } catch { /* reader already stopped */ }
    zxingRef.current = null;
    streamRef.current?.getTracks?.().forEach(t => t.stop());
    streamRef.current = null;
    if (videoRef.current) videoRef.current.srcObject = null;
    setCamOn(false);
  }, []);

  const startZxing = useCallback(async (video, gen) => {
    const mod = await import('@zxing/browser');
    if (gen !== camGen.current) return;        // T1431: stopped while the module loaded
    const reader = new mod.BrowserMultiFormatReader();
    setEngine('zxing');
    // decodeFromVideoElement keeps our stream and calls back on every frame it
    // decodes; the controls object is what stops it.
    const controls = await reader.decodeFromVideoElement(video, (result) => {
      if (result?.getText) handleRef.current?.(result.getText());
    });
    // T1431: and stopped while it was attaching -- the controls object is the only
    // handle on that decoder, so it is stopped here rather than stored where
    // nothing will read it again.
    if (gen !== camGen.current) { try { controls?.stop?.(); } catch { /* already stopped */ } return; }
    zxingRef.current = controls;
  }, []);

  const startCamera = useCallback(async () => {
    setCamErr(null);
    if (!navigator.mediaDevices?.getUserMedia) { setCamErr(t('scanner.noCamera')); return; }
    const gen = camGen.current;   // T1431: the generation this start belongs to
    const stale = () => gen !== camGen.current;
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: { ideal: 'environment' } }, audio: false });
      // The check goes BEFORE the assignment: a stream handed to a widget that no
      // longer exists is stopped here, because after `streamRef.current = stream`
      // the only thing that would have stopped it is a cleanup that already ran.
      if (stale()) { stream.getTracks().forEach(t => t.stop()); return; }
      streamRef.current = stream;
      const video = videoRef.current;
      if (!video) { stream.getTracks().forEach(t => t.stop()); streamRef.current = null; return; }
      video.srcObject = stream;
      await video.play();
      if (stale()) { stream.getTracks().forEach(t => t.stop()); return; }
      setCamOn(true);
      const det = nativeDetector();
      if (det) {
        setEngine('native');
        let failed = false;
        const tick = async () => {
          if (!streamRef.current || stale()) return;   // T1431
          try {
            const codes = await det.detect(video);
            const c = codes?.[0]?.rawValue;
            if (c) handleRef.current?.(c);
          } catch {
            // The constructor exists but detect() is not implemented here (Linux
            // desktop Chromium): hand the same video to ZXing and stop ticking.
            if (!failed) { failed = true; startZxing(video, gen).catch(e => setCamErr(t('scanner.decoderFailed', { msg: e?.message || e }))); return; }
          }
          loopRef.current = setTimeout(tick, 180);
        };
        loopRef.current = setTimeout(tick, 300);
      } else {
        await startZxing(video, gen);
      }
    } catch (e) {
      // T1431: read staleness BEFORE stopCamera, which bumps the generation itself.
      // Asking afterwards would call every genuine camera failure 'stale' and
      // swallow the message the user needs ('Camera access was refused.').
      const gone = stale();
      stopCamera();
      if (gone) return;      // the widget is unmounted; nobody is reading this
      setCamErr(e?.name === 'NotAllowedError' ? t('scanner.cameraRefused') : (e?.message || t('scanner.cameraUnavailable')));
    }
  }, [startZxing, stopCamera, t]);

  useEffect(() => () => stopCamera(), [stopCamera]);
  useEffect(() => { if (startOnLoad && !setupIssue) startCamera(); }, [startOnLoad, setupIssue]);   // eslint-disable-line react-hooks/exhaustive-deps
  // T1470: with no camera to start, the code field is the way in -- so it holds
  // focus from the first frame and a USB scan works without a click.
  useEffect(() => { if (!startOnLoad && !setupIssue) focusInput(); }, [startOnLoad, setupIssue, focusInput]);

  // ── Render ─────────────────────────────────────────────────────────────────
  const hasHeader = (titleMode !== 'off' && title) || (descriptionMode !== 'off' && description);
  const statusOf = s => s === 'found' ? 'text-fg-2' : s === 'added' ? 'text-accent' : s === 'many' ? 'text-fg-2' : 'text-fg-faint';

  return (
    <div ref={rootRef} className="h-full flex flex-col overflow-hidden bg-surface">
      {hasHeader && (
        <div className="px-2.5 pt-2 shrink-0">
          <WidgetHeader title={title} titleMode={titleMode} titleIcon={titleIcon}
            description={description} descriptionMode={descriptionMode} descriptionIcon={descriptionIcon}
            align={align} titleClassName={'font-semibold text-fg leading-tight whitespace-pre-wrap ' + (HEADING_SIZE[headingSize] ?? 'text-sm')} />
        </div>
      )}
      <div data-toolbar className="flex flex-wrap items-center gap-2 px-2 py-1.5 border-b border-line shrink-0 text-xs">
        {/* T1470: the toolbar leads with whatever this device actually scans WITH.
            A tablet has a camera and no USB port, so the camera keeps the accent
            and the first slot. A desktop is the opposite: the code field is the
            way in (it also holds focus from mount), so it goes first and the
            camera steps back to a secondary button. Help says as much already --
            "a USB scanner types like a keyboard ... needs no camera at all" --
            while the screen was pointing at the camera on every device. */}
        <button type="button" onClick={camOn ? stopCamera : startCamera} disabled={!!setupIssue}
          title={camOn ? t('scanner.stopCameraTitle') : t('scanner.startCameraTitle')}
          className={'inline-flex items-center gap-1.5 rounded-lg px-2.5 h-7 font-medium whitespace-nowrap shrink-0 disabled:opacity-50 ' + (usbFirst ? 'order-last ' : '') + (camOn || usbFirst ? 'border border-line text-fg-2 hover:bg-surface-2' : 'bg-accent text-accent-fg hover:bg-accent-strong')}>
          {camOn ? <CameraOff size={14} /> : <Camera size={14} />}{camOn ? t('scanner.stopCamera') : t('scanner.scanWithCamera')}
        </button>
        <form className={'relative flex-1 min-w-[220px] ' + (usbFirst ? 'order-first' : '')} onSubmit={e => { e.preventDefault(); lookup(typed); }}>
          <Search size={14} className="pointer-events-none absolute left-2 top-1/2 -translate-y-1/2 text-fg-faint" />
          <input ref={inputRef} value={typed} onChange={e => setTyped(e.target.value)} disabled={!!setupIssue}
            placeholder={t('scanner.placeholder')} autoComplete="off" autoCapitalize="off" autoCorrect="off" spellCheck={false} enterKeyHint="search" data-scanner-input="1"
            className="w-full h-7 rounded-lg border border-line bg-surface pl-7 pr-2 text-xs text-fg placeholder:text-fg-faint focus:border-accent focus:outline-none disabled:opacity-50" />
        </form>
        {busy && <Loader2 size={14} className="animate-spin text-fg-faint" />}
        {engine && camOn && <span className="text-2xs text-fg-faint" title={t('scanner.decoderTitle')}>{engine === 'native' ? t('scanner.browserDecoder') : 'ZXing'}</span>}
      </div>
      {(setupIssue || err || camErr) && (
        <SetupIssueStrip issue={setupIssue} error={err ?? camErr} icon={AlertTriangle} />
      )}
      <div ref={bodyRef} className="flex-1 min-h-0 flex flex-col md:flex-row">
        <div className={'relative bg-canvas flex items-center justify-center ' + (camOn ? (grow ? 'h-64 shrink-0' : 'flex-1 min-h-[160px]') : 'hidden')}>
          <video ref={videoRef} muted playsInline className="max-h-full max-w-full object-contain" />
          <div className="pointer-events-none absolute inset-6 rounded-xl border-2 border-accent/70" />
        </div>
        <div className={'min-h-0 text-xs ' + (grow ? 'shrink-0' : 'overflow-auto ') + (grow ? '' : camOn ? 'md:w-72 md:border-l border-line' : 'flex-1')}>
          {hit && (
            <ScanHitCard hit={hit} cells={cells} codeField={codeField} canOpen={canOpen} roleOverridesOpen={roleOverridesOpen}
              openRecord={openRecord} allowAppend={allowAppend} append={append} busy={busy}
              onDismiss={() => { setHit(null); focusInput(true); }} />
          )}
          {recent.length > 0 && (
            <div className="border-t border-line">
              <div className="px-2 pt-2 pb-1 text-2xs font-medium text-fg-muted uppercase tracking-wide">{t('scanner.recentScans')}</div>
              {recent.map((r, k) => (
                <div key={k} role={r.rowId != null ? 'button' : undefined} tabIndex={r.rowId != null ? 0 : undefined}
                  onClick={() => r.rowId != null && openRecord(r.rowId)}
                  className={'flex items-center gap-2 px-2 py-1 border-b border-line ' + (r.rowId != null ? 'cursor-pointer hover:bg-surface-2' : '')}>
                  <span className="font-mono truncate flex-1 text-fg-2">{r.code}</span>
                  <span className={'text-2xs shrink-0 ' + statusOf(r.status)}>{r.status === 'found' ? r.label : r.status === 'added' ? 'added' : r.status === 'many' ? 'several' : 'not found'}</span>
                </div>
              ))}
            </div>
          )}
          {!hit && recent.length === 0 && !setupIssue && (
            <div className="px-3 py-6 text-center text-fg-faint">
              <ScanLine size={26} className="mx-auto mb-2 text-fg-faint" />
              {t('scanner.cameraHint')}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
