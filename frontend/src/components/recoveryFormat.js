// SPDX-License-Identifier: AGPL-3.0-or-later
// frontend/src/components/recoveryFormat.js -- formatters shared by the Recovery
// tab and its point-in-time picker (T1973: one copy, not two).
export function fmtDate(s) { if (!s) return ""; try { return new Date(s).toLocaleString(); } catch { return s; } }
// T1072-S4: say how long this will take BEFORE the click, and keep saying it
// while it runs. A point-in-time restore rebuilds the whole cluster at an exact
// second, so "a minute" was never true for it; the decision on this ticket was
// that duration is not a constraint but honesty about it is.
export function fmtDuration(sec) {
  if (!sec || sec < 0) return "";
  if (sec < 60) return `${Math.round(sec)}s`;
  const m = Math.round(sec / 60);
  if (m < 60) return `${m} min`;
  const h = Math.floor(m / 60);
  return `${h}h ${m % 60}m`;
}
export function fmtBytes(n) {
  if (!n || n <= 0) return "";
  const u = ["B", "KB", "MB", "GB", "TB"];
  let i = 0, v = n;
  while (v >= 1024 && i < u.length - 1) { v /= 1024; i += 1; }
  return `${i >= 2 ? v.toFixed(1) : Math.round(v)} ${u[i]}`;
}
