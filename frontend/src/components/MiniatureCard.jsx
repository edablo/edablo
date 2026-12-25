// SPDX-License-Identifier: AGPL-3.0-or-later
// components/MiniatureCard.jsx
// One miniature card: optional square photo + configured text lines. SHARED
// single source of truth for the card across the Miniatures VIEW
// (widgets/Miniatures) and TABLE linked cells (LinkedRecordPicker), plus the
// vertical photo-top variant (photoSide:'top') used by the Kanban/Gallery
// views: full-width photo box on top (height def.photoHeight px, default 128),
// text below, content-driven card height; def.photoFit 'cover' fills the photo box and
// crops the edges (T2618; absent = the whole picture); the photo is OPTIONAL there
// (photoFieldId null -> text-only card). Pure: caller
// supplies `row` (keyed by field title), the `def` (photoFieldId/photoSide/
// cardHeight/lines) and the table's `schemaMap` (fieldId -> field). When a line
// has no fields the primary field is shown. `fallbackLabel` covers the
// not-yet-loaded row case (table cells fetch lazily). `as` picks the element
// ('div' default, 'button' for the clickable view card); `style` carries color
// rules; `dense` shrinks the main line (table cells).
import { Image as ImageIcon, Link2Off, FileWarning } from 'lucide-react';
import { fieldLabel } from '../utils/fieldMeta';   // T1347
import { FieldValue, fieldRendersBlank } from './FieldDisplay';   // T1466: a blank slot 1 needs something to fall back to
import { resolveProgressMode, placementProgress } from '../utils/progressColor';
import { useAttachmentThumb, fileTokenQS, thumbTooBigMb } from '../utils/attachmentThumb.js';
import { isPictureFile } from '../utils/pictureFile';   // T2536

function firstPhoto(value) {
  return (Array.isArray(value) ? value : [])[0] || null;
}

// Reactive photo <img>: reloads when a STEP client-capture for this file lands, so
// a just-previewed part shows its thumbnail without a manual refresh. [T116-S7]
function CardPhotoImg({ file, eager, fill = false }) {
  const isImage = isPictureFile(file);
  const stepThumb = useAttachmentThumb(file);
  // Over the render cap there is no thumbnail to wait for, and the raw fallback URL
  // below would be a guaranteed 404 whose failure is invisible (onError hides the img,
  // leaving a card that looks merely empty). Say it instead. [T1294]
  const tooBigMb = thumbTooBigMb(file);
  if (tooBigMb) return (
    <div className="w-full h-full flex flex-col items-center justify-center gap-1 px-2 text-center text-fg-faint"
      title={`${file.visible_name || file.name} — preview unavailable, file too big (limit ${tooBigMb} MB)`}>
      <FileWarning size={16} />
      <span className="text-2xs leading-tight">Preview unavailable<br />file too big</span>
    </div>
  );
  const src = isImage
    ? `/api/file?name=${encodeURIComponent(file.name)}&inline=true&mime_type=${encodeURIComponent(file.mime_type || 'image/jpeg')}${fileTokenQS(file)}`
    : (stepThumb || `/api/thumbnail?name=${encodeURIComponent(file.name)}&mime_type=${encodeURIComponent(file.mime_type || 'application/pdf')}${fileTokenQS(file)}`);
  return <img key={src} src={src} alt="" className={'w-full h-full dark:brightness-90 ' + (fill ? 'object-cover' : 'object-contain')} loading={eager ? 'eager' : 'lazy'} onError={(e) => { e.currentTarget.style.display = 'none'; }} />;
}

// Merge a card cell's per-placement progress-bar settings onto its field so
// FieldValue's existing number->progress branch renders a bar, without touching
// the field's global display. Same normalization as FieldWidget (look parity).
export function withProgress(f, cell) {
  if (!f) return f;
  const mode = resolveProgressMode(cell);   // tri-state; legacy shape tolerated
  if (mode === 'value') return f;           // plain number -> untouched field
  // COLOURS + MAX ride along on ...f (field_meta enrichment) as the DEFAULT.
  // T2264 (the maintainer 2026-11-22): the cell's own barColor / progressMax
  // (NumberProgressCfg) OVERRIDE them on this card -- placementProgress, the one
  // precedence every bar placement shares (FieldWidget, table columns).
  return { ...f, progressMode: mode, ...placementProgress(cell) };
}

// hideBody (additive, F17): vertical variant only -- skip the text block under
// the photo entirely (photo-only card; Gallery uses it when every configured
// line is hover-only). Default false keeps all existing surfaces unchanged.
// T1387: three OPTIONAL knobs, every default = the card as it rendered before.
//   rowPx      -> the photo box side (was a hard 64). A tree row that is 30 px
//                 tall gets a 30 px thumbnail; nothing else about the box moves.
//   showLabels -> false hides the slot-2 field labels. The same effect a
//                 whitespace-only label has had since T256, made a real switch.
//   inline     -> slot 1 and the slot-2 values share ONE line (the 1-line row).
export default function MiniatureCard({ def = {}, row = null, schemaMap = {}, fallbackLabel = '', onClick = undefined, title = undefined, as = 'div', className = '', style = null, dense = false, hideBody = false, onUnlink = undefined, eager = false, rowPx = 64, showLabels = true, inline = false }) {
  if (def == null) def = {};   // null (not just undefined) defeats the `def = {}` default param -> coerce so callers passing `?? null` never crash on def.photoSide
  const cardHeight = rowPx;   // T1387: was 64; default keeps every existing caller identical
  const photoSide = def.photoSide ?? 'left';
  // Fixed-height variant (left/right, cardHeight=64 below) needs single-line
  // truncation for every field value -- overflow-hidden + justify-center means
  // any wrapped 2nd line pushes content out of the box and gets clipped (looks
  // like a cut-off card title). The 'top' variant (Kanban/Gallery) grows with
  // content instead, so wrapping there is fine and left as the default.
  const singleLine = photoSide !== 'top';
  const photoField = (def.photoFieldId != null && def.photoFieldId !== '') ? schemaMap[def.photoFieldId] : null;
  const photo = photoField ? firstPhoto(row?.[photoField.title]) : null;
  const mainCls = dense ? 'text-xs' : 'text-sm';

  // v2 model: slot1FieldId (big row 1) + slot2Fields [{fieldId,label}] (rows 2+3)
  // Legacy fallback: lines array (old saved configs remain working)
  const hasV2 = def.slot1FieldId != null || (Array.isArray(def.slot2Fields) && def.slot2Fields.length > 0);
  const slot1Field = hasV2 ? (def.slot1FieldId ? schemaMap[def.slot1FieldId] : null) : null;
  const slot2 = hasV2 ? (Array.isArray(def.slot2Fields) ? def.slot2Fields.filter(c => schemaMap[c.fieldId]) : []) : [];
  const lines = !hasV2
    ? ((Array.isArray(def.lines) && def.lines.length)
        ? def.lines
        : (() => { const p = Object.values(schemaMap).find((f) => f.primary); return p ? [{ size: 'main', fields: [{ fieldId: p.id }] }] : [{ size: 'main', fields: [] }]; })())
    : [];

  const PhotoBox = photoField ? (
    photo
      ? <div className="shrink-0 bg-surface overflow-hidden flex items-center justify-center" style={{ width: cardHeight, height: cardHeight }}>
          <CardPhotoImg file={photo} eager={eager} />
        </div>
      : <div className="shrink-0 bg-surface flex items-center justify-center text-fg-faint" style={{ width: cardHeight, height: cardHeight }}><ImageIcon size={18} /></div>
  ) : null;

  const Tag = as === 'button' ? 'button' : 'div';
  const base = 'flex items-stretch rounded-lg border border-line bg-surface overflow-hidden ' + (as === 'button' ? 'w-full text-left ' : '') + className;

  // T1466: what to write in a card whose slot-1 field is empty. The caller's
  // fallbackLabel is the good answer when there is one (Tree passes labelOf(r),
  // the link pickers pass the link's own label), but five of the ten callers --
  // ListView, Gallery, Miniatures, LevelsTree, Kanban -- pass none, and those are
  // exactly the card surfaces the audit named. Deriving the last resort HERE
  // rather than asking five call sites to remember it is the same choice as
  // T1433's door: a caller added later cannot forget what it never had to pass.
  // "#id" is what the tree already shows for a nameless record outside card mode,
  // so the two modes now read the same instead of one of them reading blank.
  const _rid = row ? (row.Id ?? row.id) : null;
  const blankSlotLabel = fallbackLabel || (_rid != null ? '#' + _rid : '');

  // Shared text body (fallback / v2 slots / legacy lines) used by both layouts.
  const Body = !row ? (
    <div className={'min-w-0 truncate font-semibold text-fg ' + mainCls}>{fallbackLabel}</div>
  ) : hasV2 ? (
    // T1387: `contents` when stacked so the wrapper is invisible to layout and
    // the pre-existing look is byte-identical; a flex row only for inline.
    <div className={inline ? 'flex items-center gap-3 min-w-0 overflow-hidden' : 'contents'}>
      {slot1Field && (
        fieldRendersBlank(slot1Field, row[slot1Field.title]) && blankSlotLabel ? (
          // T1466: the card draws its fields in order, so an empty slot 1 left an
          // 80px bar with nothing in it -- a list of blank rectangles the user
          // cannot tell apart or name. `fallbackLabel` already reached here from
          // every caller (Tree passes labelOf(r), the pickers pass the link's own
          // label); it was simply unreachable while a row existed. Faint italic
          // says "this is a stand-in, not the field's value" -- the same thing the
          // designer would want to notice and fix in the card definition.
          <div className={'min-w-0 truncate font-semibold text-fg-faint italic leading-tight ' + mainCls} title={blankSlotLabel}>{blankSlotLabel}</div>
        ) : (
        <div className={'min-w-0 truncate font-semibold text-fg leading-tight ' + mainCls}>
          <FieldValue field={slot1Field} value={row[slot1Field.title]} checkboxStyle={slot1Field?.checkboxStyle} ratingStyle={slot1Field?.ratingStyle} textCls={mainCls} wrap={!singleLine} />
        </div>
        )
      )}
      {slot2.length > 0 && (
        <div className="flex items-start gap-3 min-w-0 overflow-hidden">
          {slot2.map((cell, i) => {
            const f = schemaMap[cell.fieldId];
            if (!f) return null;
            // T256: only an UNTOUCHED label ('') falls back to the field's title --
            // a whitespace-only label (designer's intentional "hide this" trick) must
            // render as-is (invisible), not get silently overridden back to the title.
            // T264: the untouched fallback honours the GLOBAL field_meta displayLabel
            // before the raw title (local > global > title, same chain everywhere).
            const lbl = cell.label ? cell.label : fieldLabel(f);   // T1347
            const isProg = resolveProgressMode(cell) !== 'value';
            const fEff = withProgress(f, cell);
            return (
              <div key={i} className={'flex flex-col min-w-0 gap-1 ' + (i === slot2.length - 1 ? 'shrink' : 'shrink-0')}>
                {showLabels && <span className="text-2xs text-fg-faint truncate leading-tight">{lbl}</span>}
                <div className={'min-w-0 text-2xs text-fg-muted flex items-center min-h-[18px] ' + (isProg ? 'w-24' : 'truncate')}>
                  <FieldValue field={fEff} value={row[f.title]} checkboxStyle={f?.checkboxStyle} ratingStyle={f?.ratingStyle} textCls="text-2xs" wrap={!singleLine} />
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  ) : lines.map((ln, li) => {
    const main = ln.size === 'main';
    return (
      <div key={li} className="flex items-center gap-2 min-w-0 overflow-hidden">
        {(ln.fields || []).map((cell, ci) => {
          const f = schemaMap[cell.fieldId];
          if (!f) return null;
          const isProg = resolveProgressMode(cell) !== 'value';
          const fEff = withProgress(f, cell);
          return (
            <div key={ci} className={'min-w-0 ' + (isProg ? 'w-24 ' : 'truncate ') + (main ? (mainCls + ' font-semibold text-fg') : 'text-2xs text-fg-muted')}>
              <FieldValue field={fEff} value={row[f.title]} checkboxStyle={f?.checkboxStyle} ratingStyle={f?.ratingStyle} textCls={main ? mainCls : 'text-2xs'} wrap={!singleLine} />
            </div>
          );
        })}
      </div>
    );
  });

  // Optional unlink affordance (opt-in: rendered ONLY when onUnlink is provided,
  // so every existing call site stays byte-identical). The card itself may be a
  // <button> (as='button'), so the unlink control is a SIBLING overlay inside a
  // relative wrapper -- never nested in the card-button. Shown on hover via a
  // NAMED group (group/unlink) so it can't clash with a parent's own `group`.
  // onPointerDown stopPropagation keeps it drag-safe inside dnd-kit cards
  // (Kanban): grabbing the unlink button must not start a drag.
  const unlinkBtn = onUnlink ? (
    <button type="button"
      onClick={(e) => { e.preventDefault(); e.stopPropagation(); onUnlink(); }}
      onPointerDown={(e) => e.stopPropagation()}
      title="Unlink" aria-label="Unlink"
      className="peer/unlink absolute top-1 right-1 z-10 flex items-center justify-center w-5 h-5 [@media(hover:none)]:w-8 [@media(hover:none)]:h-8 rounded-lg bg-surface/90 border border-line text-fg-faint shadow-sm opacity-0 group-hover/unlink:opacity-100 focus:opacity-100 [@media(hover:none)]:opacity-100 hover:text-danger hover:border-danger/60 transition-opacity">
      <Link2Off size={12} />
    </button>
  ) : null;
  // T1273: while the unlink button is hovered/focused the CARD itself dims and
  // takes a danger ring, so in a stack of cards it is unambiguous which one
  // detaches -- until now only the 20px button lit up. The button is rendered
  // BEFORE the card because a Tailwind peer only reaches LATER siblings; it is
  // absolutely positioned, so DOM order costs nothing visually.
  const withUnlink = (el) => (onUnlink
    ? <div className="relative group/unlink w-full">
        {unlinkBtn}
        <div className="rounded-lg transition-all peer-hover/unlink:opacity-70 peer-hover/unlink:ring-2 peer-hover/unlink:ring-danger peer-focus/unlink:opacity-70 peer-focus/unlink:ring-2 peer-focus/unlink:ring-danger">{el}</div>
      </div>
    : el);

  // Vertical variant (photoSide:'top'): full-width photo box on top (optional),
  // text below, content-driven height. Used by the Kanban/Gallery views.
  if (photoSide === 'top') {
    const photoH = def.photoHeight ?? 128;
    const TopPhoto = photoField ? (
      photo
        ? <div className="shrink-0 w-full bg-surface overflow-hidden flex items-center justify-center" style={{ height: photoH }}>
            <CardPhotoImg file={photo} eager={eager} fill={def.photoFit === 'cover'} />
          </div>
        : <div className="shrink-0 w-full bg-surface flex items-center justify-center text-fg-faint" style={{ height: photoH }}><ImageIcon size={22} /></div>
    ) : null;
    return withUnlink(
      <Tag onClick={onClick} title={title} className={'flex flex-col rounded-lg border border-line bg-surface overflow-hidden ' + (as === 'button' ? 'w-full text-left ' : '') + className} style={style || undefined}>
        {TopPhoto}
        {!hideBody && (
          <div className="min-w-0 flex flex-col gap-0.5 px-2.5 py-2 overflow-hidden">
            {Body}
          </div>
        )}
      </Tag>
    );
  }

  return withUnlink(
    <Tag onClick={onClick} title={title} className={base} style={{ height: cardHeight, ...(style || {}) }}>
      {photoSide === 'left' && PhotoBox}
      <div className="flex-1 min-w-0 flex flex-col justify-center gap-0.5 px-2.5 py-0.5 overflow-hidden">
        {Body}
      </div>
      {photoSide === 'right' && PhotoBox}
    </Tag>
  );
}
