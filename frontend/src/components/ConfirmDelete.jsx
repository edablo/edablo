// SPDX-License-Identifier: AGPL-3.0-or-later
// components/ConfirmDelete.jsx — the ONE "click twice to delete" control.
//
// The pattern (first click arms, second click confirms, armed state paints the
// control red) had grown EIGHT hand-maintained copies across the app: widget
// menu, sidebar nav menu, widget inspector, section inspector, widget config
// panel, view tabs, view-tab menu, attachment modal. Each had its own wording
// ("Click again to confirm" / "…to delete" / "…to delete all"), its own timeout
// (some none, some 2.5 s) and its own idle colours. A user learns ONE gesture,
// so it must look and behave the same everywhere — that is what this file is.
//
// Two shapes, one behaviour:
//   variant="row"  — full-width menu row: icon + label, armed = filled red bar.
//   variant="icon" — icon-only button, armed = filled red square; the wording
//                    lives in the tooltip (there is no room for a label).
//
// State: owned here by default (arm, confirm, auto-disarm after `timeoutMs`,
// disarm on unmount or when `resetKey` changes). Pass `armed` + `onArmedChange`
// to drive it from outside instead — needed where an Escape cascade must disarm
// BEFORE closing the surface (WidgetConfigPanel, AttachmentModal), or where only
// one of many buttons may be armed at a time (ViewTabs).
import { useState, useEffect } from 'react';
import { Trash2 } from 'lucide-react';

export default function ConfirmDelete({
  variant = 'row',
  label = 'Delete',
  confirmLabel = 'Click again to confirm',
  title,                 // idle tooltip (icon variant); defaults to `label`
  disabledTitle,         // tooltip explaining WHY it is disabled
  icon: Icon = Trash2,
  size,
  onConfirm,
  disabled = false,
  armed: armedProp,      // controlled mode when defined
  onArmedChange,
  resetKey,
  timeoutMs = 3000,
  className = '',
  style,
}) {
  const [armedSelf, setArmedSelf] = useState(false);
  const controlled = armedProp !== undefined;
  const armed = controlled ? !!armedProp : armedSelf;

  // Retargeting the surface (another menu target, another widget) disarms.
  useEffect(() => { if (!controlled) setArmedSelf(false); }, [resetKey, controlled]);

  // An armed control that is walked away from must not stay armed.
  useEffect(() => {
    if (!armed) return undefined;
    const t = setTimeout(() => {
      if (!controlled) setArmedSelf(false);
      onArmedChange?.(false);
    }, timeoutMs);
    return () => clearTimeout(t);
  }, [armed, controlled, timeoutMs]); // eslint-disable-line react-hooks/exhaustive-deps

  const click = (e) => {
    e.stopPropagation();
    if (disabled) return;
    const next = !armed;
    if (!controlled) setArmedSelf(next);
    onArmedChange?.(next);
    if (!next) onConfirm?.();
  };

  if (variant === 'icon') {
    return (
      <button
        type="button"
        onClick={click}
        disabled={disabled}
        title={disabled ? (disabledTitle ?? title ?? label) : (armed ? confirmLabel : (title ?? label))}
        className={'rounded-lg p-0.5 transition-colors ' +
          (disabled
            ? 'text-fg-faint opacity-30 cursor-not-allowed'
            : armed
              ? 'bg-red-500 text-white hover:bg-red-600'
              : 'text-fg-faint hover:text-red-500 hover:bg-danger-bg') +
          (className ? ' ' + className : '')}
        style={style}
      >
        <Icon size={size ?? 14} />
      </button>
    );
  }

  return (
    <button
      type="button"
      onClick={click}
      title={armed ? confirmLabel : title}
      style={{ display: 'flex', alignItems: 'center', gap: 8, width: '100%', padding: '6px 12px', border: 'none', cursor: 'pointer', textAlign: 'left', ...style }}
      className={'text-xs ' + (armed ? 'bg-red-500 text-white hover:bg-red-600' : 'text-red-500 hover:bg-danger-bg') +
        (className ? ' ' + className : '')}
    >
      <Icon size={size ?? 13} /> {armed ? confirmLabel : label}
    </button>
  );
}
