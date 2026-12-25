// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/deviceSizes.js -- T2591: sizes and scale of the device preview. Import-free.
// `radius`: the corner of the screen at 100 %, as on today's devices. A custom size
// names none and keeps the plain frame. A phone's stays under 35: from 36 on, the
// corner cuts the logo at the top of the open menu.
export const DEVICES = [
  { id: 'small',  label: 'Small phone', w: 360, h: 740,  radius: 34 },
  { id: 'phone',  label: 'Phone',       w: 390, h: 844,  radius: 34 },
  { id: 'tablet', label: 'Tablet',      w: 820, h: 1180, radius: 18 },
  { id: 'custom', label: 'Custom' },
];
export const SIZE_MIN = 240;
export const SIZE_MAX = 2560;

export function clampSize(value, fallback) {
  const n = Math.round(Number(value));
  return Number.isFinite(n) && n > 0 ? Math.min(SIZE_MAX, Math.max(SIZE_MIN, n)) : fallback;
}

/** What was chosen last time, or the phone; never trusts the stored value. */
export function readChoice(raw) {
  const id = DEVICES.some(d => d.id === raw?.id) ? raw.id : 'phone';
  return { id, landscape: raw?.landscape === true, w: clampSize(raw?.w, 412), h: clampSize(raw?.h, 915) };
}

export function frameSize(choice) {
  const d = choice.id === 'custom' ? choice : DEVICES.find(x => x.id === choice.id);
  return choice.landscape ? { w: d.h, h: d.w } : { w: d.w, h: d.h };
}

/** Radius of the screen as drawn, or null for a size with no device behind it. */
export function screenRadius(choice, scale) {
  const r = DEVICES.find(d => d.id === choice.id)?.radius;
  return r ? r * scale : null;
}

/** Never above 1: a phone is not blown up to fill a large screen. */
export function frameScale(size, box) {
  if (!box.w || !box.h) return 1;
  return Math.min(1, box.w / size.w, box.h / size.h);
}
