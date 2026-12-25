// SPDX-License-Identifier: AGPL-3.0-or-later
// components/WidgetHeader.jsx
// Shared title/description header used by Table, StatTile, Text widgets.
// titleMode:       'visible' | 'tooltip' | 'off'
// descriptionMode: 'visible' | 'tooltip' | 'off'
// titleClassName:  full CSS for the title <p> (size + weight + color — set by each widget)
// descClassName:   full CSS for the description <p>

import { Info } from 'lucide-react';
import IconDisplay from './IconDisplay';
import InlineMd from './InlineMd';
import { useState, useRef, useEffect } from 'react';
import useEscapeKey from '../hooks/useEscapeKey';

export default function WidgetHeader({
  title = '',
  titleMode = 'visible',
  titleIcon = null,
  description = '',
  descriptionMode = 'visible',
  descriptionIcon = null,
  align = 'left',
  titleClassName = 'text-base font-semibold text-fg leading-tight',
  descClassName  = 'text-xs text-fg-faint mt-0.5',
  className = '',
  rootProps,   // T2614: extra attributes of the outer element (the stat tile finds its caption by one)
}) {
  const [titleTipOpen, setTitleTipOpen] = useState(false);
  const [descTipOpen,  setDescTipOpen]  = useState(false);
  const titleBtnRef = useRef(null);
  const titleTipRef = useRef(null);
  const descBtnRef  = useRef(null);
  const descTipRef  = useRef(null);

  useEffect(() => {
    if (!titleTipOpen && !descTipOpen) return;
    const close = (e) => {
      if (titleBtnRef.current?.contains(e.target)) return;
      if (titleTipRef.current?.contains(e.target)) return;
      if (descBtnRef.current?.contains(e.target))  return;
      if (descTipRef.current?.contains(e.target))  return;
      setTitleTipOpen(false);
      setDescTipOpen(false);
    };
    document.addEventListener('pointerdown', close);
    return () => document.removeEventListener('pointerdown', close);
  }, [titleTipOpen, descTipOpen]);

  // T1345: shared escape stack -- a private listener here also closed whatever the
  // tooltip was sitting on top of.
  useEscapeKey(() => { setTitleTipOpen(false); setDescTipOpen(false); }, titleTipOpen || descTipOpen);

  const showTitleText = !!(title       && titleMode       === 'visible');
  const showTitleTip  = !!(title       && titleMode       === 'tooltip');
  const showDescText  = !!(description && descriptionMode === 'visible');
  const showDescTip   = !!(description && descriptionMode === 'tooltip');
  const hasAny        = showTitleText || showTitleTip || showDescText || showDescTip;

  if (!hasAny) return null;

  const alignCls   = { left: 'text-left',    center: 'text-center',   right: 'text-right'  }[align] ?? 'text-left';
  const rowJustify = { left: 'justify-start', center: 'justify-center', right: 'justify-end' }[align] ?? 'justify-start';

  // whitespace-pre-wrap is not cosmetic here: InlineMd runs with breaks:false
  // (T269), so newlines typed into a description never become <br> -- pre-wrap
  // is the ONLY thing that keeps them. The 'visible' variant below has always
  // had it; the tooltip variant did not, so multi-line descriptions collapsed
  // into one run-on line. SectionHeader's own popovers already carry it.
  const Popover = ({ r, content, fontClass = '' }) => (
    <div
      ref={r}
      className={`absolute left-0 top-6 w-max min-w-[13rem] max-w-overlay break-words whitespace-pre-wrap bg-popover border border-line shadow-menu rounded-xl p-3 text-left text-xs text-fg-2 z-30 leading-relaxed ${fontClass}`}
    >
      {content}
    </div>
  );

  return (
    <div className={`${alignCls} ${className}`} {...rootProps}>
      {(showTitleText || showTitleTip || showDescTip) && (
        <div className={`flex items-center gap-1 min-w-0 ${rowJustify}`}>
          {showTitleText && (
            <p className={titleClassName + (titleIcon ? ' flex items-center gap-1.5' : '')}>
              {titleIcon && <IconDisplay iconName={titleIcon} size={16} className="shrink-0 opacity-80" />}
              {/* T2614: with an icon the <p> is a flex row, where a line clamp does nothing -- the text takes it over. */}
              {titleIcon && titleClassName.includes('line-clamp') ? <span className="min-w-0 line-clamp-[inherit]">{title}</span> : title}
            </p>
          )}
          {showTitleTip && (
            <div className="relative shrink-0">
              <button
                ref={titleBtnRef}
                onClick={e => { e.stopPropagation(); setTitleTipOpen(v => !v); setDescTipOpen(false); }}
                className="flex items-center justify-center w-4 h-4 rounded-full text-fg-faint hover:text-accent hover:bg-accent-bg transition-colors"
                aria-label="Show title"
              >
                <Info size={14} />
              </button>
              {titleTipOpen && <Popover r={titleTipRef} content={title} fontClass="font-semibold" />}
            </div>
          )}
          {showDescTip && (
            <div className="relative shrink-0">
              <button
                ref={descBtnRef}
                onClick={e => { e.stopPropagation(); setDescTipOpen(v => !v); setTitleTipOpen(false); }}
                data-tap=""
                className="flex items-center justify-center w-4 h-4 rounded-full text-fg-faint hover:text-accent hover:bg-accent-bg transition-colors"
                aria-label="Show description"
              >
                <Info size={14} />
              </button>
              {descTipOpen && <Popover r={descTipRef} content={<InlineMd value={description} />} />}
            </div>
          )}
        </div>
      )}
      {showDescText && (
        <p className={descClassName + ' whitespace-pre-wrap' + (descriptionIcon ? ' flex items-center gap-1' : '')}>
          {descriptionIcon && <IconDisplay iconName={descriptionIcon} size={14} className="shrink-0 opacity-70" />}
          {/* T269: inline markdown (bold/italic/link). whitespace-pre-wrap above
              stays the ONLY line-break mechanism -- inlineMd runs with
              breaks:false so newlines never double up as <br> as well. */}
          <InlineMd value={description} />
        </p>
      )}
    </div>
  );
}
