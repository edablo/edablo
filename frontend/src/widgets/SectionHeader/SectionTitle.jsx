// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/SectionHeader/SectionTitle.jsx
// The title column of a section header: title, description, their tooltip
// variants, and -- when the header stacks them (T1964) -- the filter pills
// passed in as children, under the title. Split out of SectionHeader/index.jsx
// when T1964 pushed that function past the size cap; it owns everything the
// tooltips need (open state, refs, outside-click, Escape), which nothing else
// in the header reads.
//
// data-toolbar on the root: this column always renders INSIDE the header's
// toolbar, so it gets the same touch sizing (index.css) its tooltip buttons had
// when they were written inline there -- and check_tap_targets reads the
// ancestor from the JSX, which a separate component no longer shows it.
import { Info } from 'lucide-react';
import { useState, useRef, useEffect } from 'react';
import IconDisplay from '../../components/IconDisplay';
import InlineMd from '../../components/InlineMd';
import { HEADING_SIZE, HEADING_ICON_PX } from '../../utils/textSizes';
import useEscapeKey from '../../hooks/useEscapeKey';

const al = { left: 'text-left', center: 'text-center', right: 'text-right' };
const fl = { left: 'items-start', center: 'items-center', right: 'items-end' };

export default function SectionTitle({
  title, description, align = 'left', headingSize = 'sm', titleIcon = null, descriptionIcon = null,
  showTitleText, showTitleTip, showDescText, showDescTip, fill = false, children = null, onOpen,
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

  // T1345: shared escape stack (see WidgetHeader, same tooltip pair).
  useEscapeKey(() => { setTitleTipOpen(false); setDescTipOpen(false); }, titleTipOpen || descTipOpen);

  return (
    <div data-toolbar className={`${fill ? 'flex-1' : 'shrink'} flex flex-col min-w-0 ${fl[align] ?? 'items-start'}`}>
      <div className="flex items-center gap-1">
        {showTitleText && (
          // T2507: the title of a folded section opens it (onOpen comes only then); the
          // chevron beside it stays the control for the keyboard and for folding.
          <span onClick={onOpen ? (e => { e.stopPropagation(); onOpen(); }) : undefined}
            className={`${onOpen ? 'cursor-pointer ' : ''}font-semibold text-fg leading-tight whitespace-pre-wrap ${HEADING_SIZE[headingSize] ?? 'text-lg'} ${al[align] ?? 'text-left'} ${titleIcon ? 'flex items-center gap-1.5' : '' }`}>
            {titleIcon && <IconDisplay iconName={titleIcon} size={HEADING_ICON_PX[headingSize] ?? 16} className="shrink-0 opacity-80" />}
            {title || 'Section'}
          </span>
        )}
        {showTitleTip && (
          <div className="relative shrink-0">
            <button
              ref={titleBtnRef}
              onClick={e => { e.stopPropagation(); setTitleTipOpen(v => !v); setDescTipOpen(false); }}
              className="flex items-center justify-center w-4 h-4 rounded-full text-fg-muted hover:text-accent hover:bg-accent-bg transition-colors"
              aria-label="Show title"
            >
              <Info size={14} />
            </button>
            {titleTipOpen && (
              <div ref={titleTipRef} className="absolute left-0 top-6 w-max min-w-[13rem] max-w-overlay break-words bg-popover border border-line shadow-menu rounded-xl p-3 text-left text-xs text-fg z-30 leading-relaxed font-semibold whitespace-pre-wrap">
                {title}
              </div>
            )}
          </div>
        )}
        {showDescTip && (
          <div className="relative shrink-0">
            <button
              ref={descBtnRef}
              onClick={e => { e.stopPropagation(); setDescTipOpen(v => !v); setTitleTipOpen(false); }}
              className="flex items-center justify-center w-4 h-4 rounded-full text-fg-muted hover:text-accent hover:bg-accent-bg transition-colors"
              aria-label="Show description"
            >
              <Info size={14} />
            </button>
            {descTipOpen && (
              <div ref={descTipRef} className="absolute left-0 top-6 w-max min-w-[13rem] max-w-overlay break-words bg-popover border border-line shadow-menu rounded-xl p-3 text-left text-xs text-fg-muted z-30 leading-relaxed whitespace-pre-wrap">
                <InlineMd value={description} />
              </div>
            )}
          </div>
        )}
      </div>
      {showDescText && (
        <span className={`text-xs text-fg-muted mt-0.5 leading-tight whitespace-pre-wrap ${al[align] ?? 'text-left'} ${descriptionIcon ? 'flex items-center gap-1' : '' }`}>
          {descriptionIcon && <IconDisplay iconName={descriptionIcon} size={14} className="shrink-0 opacity-70" />}
          {/* T269: inline markdown; whitespace-pre-wrap above still owns newlines. */}
          <InlineMd value={description} />
        </span>
      )}
      {children}
    </div>
  );
}
