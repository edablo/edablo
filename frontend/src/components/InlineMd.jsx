// SPDX-License-Identifier: AGPL-3.0-or-later
// components/InlineMd.jsx
// Renders a short markdown string (bold / italic / code / strikethrough /
// link) as INLINE content -- the display half of utils/inlineMd.js.
//
// Polymorphic `as` because the tag is not ours to choose: descriptions sit in
// a <p> in WidgetHeader and FieldWidget, in a <span> in SectionHeader, and
// each of those already carries the truncate / flex / whitespace-pre-wrap
// rules that make the surrounding layout work. Callers keep their tag and
// their className; this component only replaces the text node.
import { useMemo } from 'react';
import { inlineMdToHtml } from '../utils/inlineMd';

export default function InlineMd({ value, as: Tag = 'span', className = '', ...rest }) {
  const html = useMemo(() => inlineMdToHtml(value), [value]);
  if (!html) return null;
  // T1991: Tailwind preflight resets <a> to the surrounding text colour with no
  // underline, so a link in a description looked like plain text. Style it here
  // once, for every surface that renders inline markdown.
  const linkCls = '[&_a]:text-accent [&_a]:underline [&_a]:underline-offset-2 [&_a]:break-all [&_a:hover]:opacity-80';
  return <Tag className={(className ? className + ' ' : '') + linkCls} dangerouslySetInnerHTML={{ __html: html }} {...rest} />;
}
