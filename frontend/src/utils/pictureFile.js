// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/pictureFile.js
// Is an attachment a picture the browser can draw? Not every image/* is: Linux gives a
// drawing the type image/vnd.dxf or image/vnd.dwg (T2536). Ask here, not the type.

const DRAWING_TYPES = new Set(['image/vnd.dxf', 'image/vnd.dwg', 'image/x-dwg', 'image/x-dxf']);

export function isDrawingType(mime, name) {
  return DRAWING_TYPES.has(String(mime || '').toLowerCase()) || /\.(dxf|dwg)$/i.test(String(name || ''));
}

export function isPictureFile(file) {
  if (!file || typeof file !== 'object') return false;
  if (isDrawingType(file.mime_type, file.visible_name || file.name)) return false;
  return file.is_image === true || /^image\//.test(String(file.mime_type || ''));
}
