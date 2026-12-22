// SPDX-License-Identifier: AGPL-3.0-or-later
// components/Spinner.jsx — wskaźnik ładowania

export default function Spinner({ fullscreen = false }) {
  const wrap = fullscreen
    ? "fixed inset-0 flex items-center justify-center bg-surface z-50"
    : "flex items-center justify-center py-16";

  return (
    <div className={wrap}>
      <div className="w-8 h-8 rounded-full border-4 border-line border-t-accent animate-spin" />
    </div>
  );
}
