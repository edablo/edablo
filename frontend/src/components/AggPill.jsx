// SPDX-License-Identifier: AGPL-3.0-or-later
// components/AggPill.jsx
// T1244: one aggregate pill -- icon, optional label, a value, and the colour a
// rule assigned it. PRESENTATION ONLY: it neither fetches nor computes, and it
// knows nothing about where its number came from.
//
// Moved here verbatim from SectionBadge (widgets/SectionHeader/SectionBadges.jsx,
// T1047) when table group headers gained the same pill. The two live on opposite
// sides of the app and get their values by opposite routes -- a section badge asks
// the server, a group chip counts rows already in memory -- but they must LOOK the
// same and format the same, so the drawing is one component and the fetching is
// not. What is NOT shared: the config. A badge is a section setting
// (section.header.badges[]), a chip is a view setting (typeConfig.groupChips[]);
// two editors over one key is the shape that produced T1221 and T1242, so these
// stay separate keys with separate editors and share only the pixels.
import IconDisplay from './IconDisplay';
import { statLum } from '../widgets/StatTile/statValue';
import { categoricalText } from '../utils/categoricalColors';
import { useTheme } from '../context/ThemeContext';

/**
 * @param icon      lucide name, or null
 * @param label     the pill's name; may be present but hidden (showLabel=false),
 *                  in which case it still reaches the reader through the tooltip
 * @param showLabel render the label as text (default true)
 * @param value     the formatted value -- a string or a node (an inline
 *                  prefix/suffix run, e.g. renderNumberAffix output)
 * @param rule      matched colour rule {color, applyBg, blink} or null
 * @param title     tooltip text, or undefined for none
 * @param onClick   makes the pill a button (a badge on a collapsed section
 *                  expands it); omitted -> inert <span>
 */
export default function AggPill({ icon = null, label = '', showLabel = true,
                                  value, rule = null, title, onClick = null }) {
  const applyBg = rule ? (rule.applyBg ?? true) : false;
  const isDark = useTheme().theme === 'dark';
  const ink = rule && statLum(rule.color) <= 0.7 ? categoricalText(rule.color, isDark) : 'var(--fg-muted)';
  // T1047 S1c: the two-channel blink the tile uses (index.css edabloBlinkBg /
  // edabloBlinkInk). Channels are mutually exclusive by design: the rule paints a
  // background -> the background pulses; it does not -> the ink pulses. The
  // resting frame (0%/100%) is exactly the static colour below, so turning the
  // toggle off changes nothing about the pill. Both @keyframes are neutralised
  // under prefers-reduced-motion, which is why this rides the shared classes
  // rather than an inline animation.
  const blinkOn  = !!(rule && rule.blink);
  const blinkBg  = blinkOn && applyBg;
  const blinkInk = blinkOn && !applyBg;
  const style = {
    ...(applyBg ? { background: rule.color + '22', color: ink } : { color: ink }),
    ...(blinkBg  ? { '--edablo-blink-a': rule.color + '22', '--edablo-blink-b': rule.color + '66' } : {}),
    ...(blinkInk ? { '--edablo-blink-a': ink, '--edablo-blink-b': 'transparent' } : {}),
  };
  const blinkCls = blinkBg ? ' edablo-blink-bg' : (blinkInk ? ' edablo-blink-ink' : '');
  const cls = 'inline-flex items-center gap-1 shrink-0 px-2 py-0.5 rounded-lg text-xs leading-tight '
    + (applyBg ? '' : 'border border-line') + blinkCls;

  const body = (
    <>
      {/* 13 is sized to the LABEL beside it (text-xs = 12px), not to the chrome
          icon band; 16 here would tower over the number the pill exists to show. */}
      {icon && <IconDisplay iconName={icon} size={13} className="shrink-0" />}{/* edablo-lint-allow-icon-size */}
      {showLabel && label && <span className="truncate max-w-[9rem]">{label}</span>}
      <span className="font-semibold tabular-nums">{value}</span>
    </>
  );

  if (onClick) {
    return (
      <button type="button" onClick={onClick} title={title}
        className={cls + ' hover:brightness-95 transition-[filter] cursor-pointer'} style={style}>
        {body}
      </button>
    );
  }
  return <span title={title} className={cls} style={style}>{body}</span>;
}
