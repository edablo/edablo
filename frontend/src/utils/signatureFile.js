// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/signatureFile.js
// T2503: which file of an attachment field IS a signature drawn on the pad.
//
// "Replaces the previous one" used to drop every picture of the field, photos
// too. Only a file that is a signature FOR SURE may go, and a name alone proves
// nothing: anybody can upload a photo called signature-1.png. So the pad puts a
// mark into the name that is taken from the stored file: Baserow keeps a file as
// `<unique>_<sha256 of its bytes>.png`, and the mark is the start of that hash.
// Another file under the same name has another hash, so it is not a signature.
// A duplicated record keeps the mark, because the bytes are the same.
//
// Signatures from before T2503 carry no mark. They are kept, not removed.
// Printed twin: backend/pdf_images.py::pick_signature.

import { isPictureFile, isDrawingType } from './pictureFile.js';   // T2536

const MARK = 12;
const shaOf = f => /_([0-9a-f]{64})\.[a-z0-9]+$/i.exec(String(f?.name || ''))?.[1]?.toLowerCase() ?? null;

/** The name a new signature is stored under; without a readable hash it gets no mark. */
export function signatureName(file, when = new Date()) {
  const sha = shaOf(file);
  const two = n => String(n).padStart(2, '0');   // T2523: the clock of the person who signs, not UTC
  const stamp = [when.getFullYear(), ...[when.getMonth() + 1, when.getDate(), when.getHours(), when.getMinutes(), when.getSeconds()].map(two)].join('-');
  return `signature-${stamp}${sha ? '-' + sha.slice(0, MARK) : ''}.png`;
}

/** True only for a file the pad saved: the mark in its name matches its content. */
export function isPadSignature(f) {
  const mark = /^signature-\d{4}(?:-\d\d){5}-([0-9a-f]{12})\.png$/.exec(String(f?.visible_name || ''))?.[1];
  return !!mark && mark === shaOf(f)?.slice(0, MARK);
}

const isImage = f => !!f && typeof f === 'object' && !isDrawingType(f.mime_type, f.visible_name || f.name) && (isPictureFile(f) || /\.(png|jpe?g|webp|gif)$/i.test(String(f.visible_name || f.name || '')));

/** The picture the pad shows: the newest sure signature, then the newest named
 *  like one (before T2503), then the newest picture, as it always was. */
export function pickSignature(files) {
  const imgs = (files || []).filter(isImage).reverse();
  return imgs.find(isPadSignature) ?? imgs.find(f => /^signature-/i.test(String(f.visible_name || ''))) ?? imgs[0] ?? null;
}

/** What stays in the field when a new signature is saved. T2545: the whole file objects -- the
 *  card shows this list at once, and without sig/exp every other file of the field answered 403. */
export function keptFiles(files, mode) {
  return (files || []).filter(f => mode === 'append' || !isPadSignature(f))
    .map(f => ({ ...f, visible_name: f.visible_name ?? f.name }));
}

/** The name to show under the picture: without the mark. */
export const signatureCaption = f => isPadSignature(f) ? f.visible_name.replace(/-[0-9a-f]{12}\.png$/, '.png') : (f?.visible_name || '');
