// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Text/index.jsx
// config: { title, description (or legacy: content), descriptionMode: 'visible'|'tooltip'|'off',
//           titleMode: 'visible'|'tooltip'|'off',
//           headingSize: 'sm'|'md'|'lg'|'xl', align: 'left'|'center'|'right' }

import WidgetHeader from '../../components/WidgetHeader';
import WidgetFrame from '../../components/WidgetFrame';
import RecordButtonStrip from '../../components/RecordButtonStrip';
import { useContext, useMemo, useRef, useEffect } from 'react';
import { PageIdContext } from '../../context/PageIdContext';
import { HEADING_SIZE, HEADING_WEIGHT, resolveFieldHeightMode } from '../../utils/textSizes';
import { ROW_HEIGHT, MARGIN } from '../../constants';
import { resolveTokens } from '../../utils/composeText';
import { makeRecordLookup } from '../../utils/fieldTokenFormat';
import { escapeInlineMd, stripInlineMd, inlineMdToHtml } from '../../utils/inlineMd';
import HoverCopyButton from '../../components/HoverCopyButton';   // T1962
import { cellText } from '../../utils/cellText';

export default function TextWidget({ config = {}, record, schemaMap = null, tableId, rowId, layoutId = null, recordWidgetId = null, widgetId = null, onAutoHeight = null }) {
  const {
    title: rawTitle = '',
    headingSize = 'lg',
    align = 'left',
  } = config;

  // Support legacy field name 'content' for existing widgets
  const titleIcon       = config.titleIcon ?? null;
  const descriptionIcon = config.descriptionIcon ?? null;
  const rawDescription  = config.description ?? config.content ?? '';

  // T1317: in a record layout the copy may carry field tokens
  // ({{field_12 | unique | sort}}). Resolved here, against the row the engine
  // mounted us on, BEFORE the markdown pass -- so a value like `R12*06` is
  // escaped and stays literal, while the designer's own **bold** still works.
  // On a page (no record) the text passes through untouched. The PDF resolves
  // the same tokens in backend/compose_text.py; the shared fixture keeps the
  // two in step.
  const lookup = useMemo(() => makeRecordLookup(record, schemaMap), [record, schemaMap]);
  const description = useMemo(
    () => (lookup ? resolveTokens(rawDescription, lookup, { escape: escapeInlineMd, scalarText: cellText }) : rawDescription),
    [lookup, rawDescription]);
  const title = useMemo(
    () => (lookup ? resolveTokens(rawTitle, lookup, { scalarText: cellText }) : rawTitle),   // plain text slot: no markdown escape
    [lookup, rawTitle]);
  // T1962: hover Copy copies the COMPOSED text as plain text -- tokens already
  // replaced, markdown rendered away (`**a**` -> `a`, `\*` -> `*`), line breaks
  // kept. The description is the copy; a title-only widget copies its title.
  const copyText = useMemo(() => {
    const body = stripInlineMd(description).trim();
    return body || String(title ?? '').trim();
  }, [description, title]);
  // T1992: text/html next to the plain text, so a link pastes into a mail
  // client as a link. Bare markup (no panel styles): the client keeps its own
  // font; newlines become <br> because the panel relies on pre-wrap for them.
  const copyComposed = () => {
    const clip = typeof navigator !== 'undefined' ? navigator.clipboard : null;
    if (!clip) return Promise.reject(new Error('clipboard unavailable'));
    const bodyHtml = stripInlineMd(description).trim() ? inlineMdToHtml(description.trim()).replace(/\n/g, '<br>') : '';
    if (bodyHtml && typeof ClipboardItem !== 'undefined' && clip.write) {
      const item = new ClipboardItem({
        'text/html': new Blob([bodyHtml], { type: 'text/html' }),
        'text/plain': new Blob([copyText], { type: 'text/plain' }),
      });
      return clip.write([item]).catch(() => clip.writeText(copyText));
    }
    return clip.writeText(copyText);
  };
  const descriptionMode = config.descriptionMode ?? (description ? 'visible' : 'off');
  const titleMode       = config.titleMode ?? 'visible';
  const pageId = useContext(PageIdContext);

  const sizeClass = HEADING_SIZE[headingSize]
    ? `${HEADING_SIZE[headingSize]} ${HEADING_WEIGHT[headingSize]}`
    : 'text-lg font-semibold';

  const alignClass = { left: 'text-left', center: 'text-center', right: 'text-right' }[align] ?? 'text-left';

  // T1330: Auto height in a RECORD layout. Composed copy grows with the row's
  // data, so the designer cannot know the height up front and a fixed grid h
  // clipped the address block in the maintainer's leave-request layout. Same contract
  // as every field widget (T267): config.heightMode 'auto' (default) | 'fixed',
  // T2188: Fixed height scrolls (overflow-y-auto) instead of clipping long copy; the
  // before/after flex-1 spacers keep short copy vertically centred without the
  // top of overflowing copy becoming unreachable (justify-center does that).
  // read by resolveFieldHeightMode; in Auto the root drops h-full/overflow and
  // reports its content rows through onAutoHeight -> ctx.setHeightOverride,
  // react-grid-layout reflows the widgets below; a height drag flips it to
  // Fixed (InterfaceCanvas). Pages (no record) keep their designer-set h --
  // an existing page must not reflow because its text widget learned a trick.
  const autoH = !!record && !!onAutoHeight && resolveFieldHeightMode(config) === 'auto';
  const rootRef = useRef(null);
  const autoHRef = useRef(onAutoHeight);
  useEffect(() => { autoHRef.current = onAutoHeight; });
  useEffect(() => {
    if (!autoH) { autoHRef.current?.(null); return; }
    const el = rootRef.current;
    if (!el) return;
    const report = () => {
      const rows = Math.max(2, Math.ceil((el.scrollHeight + MARGIN[1]) / (ROW_HEIGHT + MARGIN[1])));
      autoHRef.current?.(rows);
    };
    const ro = new ResizeObserver(report);
    ro.observe(el);
    report();
    return () => ro.disconnect();
  }, [autoH]);

  return (
    <WidgetFrame frameStyle={config.frameStyle} bgColor={config.bgColor}>
      <div ref={rootRef} className={`relative group/copy ${autoH ? 'h-auto' : 'h-full overflow-y-auto before:content-[\'\'] before:flex-1 after:content-[\'\'] after:flex-1'} flex flex-col px-2 py-1 gap-0.5 ${alignClass}`}>
        {copyText && <HoverCopyButton onCopy={copyComposed} />}
        <WidgetHeader
          title={title} titleMode={titleMode} titleIcon={titleIcon} descriptionIcon={descriptionIcon}
          description={description} descriptionMode={descriptionMode}
          align={align}
          titleClassName={`${sizeClass} text-fg leading-tight truncate`}
          descClassName="text-sm text-fg-muted leading-relaxed"
        />
        <RecordButtonStrip
          buttons={config.buttons} record={record} tableId={tableId} rowId={rowId}
          layoutId={layoutId} recordWidgetId={recordWidgetId}
          pageId={pageId} widgetId={widgetId}
          barLayout={config}
          className="mt-1"
        />
      </div>
    </WidgetFrame>
  );
}
