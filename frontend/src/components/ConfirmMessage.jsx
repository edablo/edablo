// SPDX-License-Identifier: AGPL-3.0-or-later
// components/ConfirmMessage.jsx -- T1927: renders a button's confirm message
// from the markup parsed in utils/confirmMarkup.js: optional headline, then
// paragraphs at NORMAL weight with **bold** runs as <strong>. Text nodes only --
// no dangerouslySetInnerHTML anywhere, so HTML in the config shows as text.
// `fallback` is what an empty message says (today: "Are you sure?").
import { parseConfirmMessage } from '../utils/confirmMarkup';

export default function ConfirmMessage({ message, fallback }) {
  const { title, paragraphs } = parseConfirmMessage(message);
  if (!title && !paragraphs.length) {
    return <div data-confirm-title="1" className="text-sm" style={{ fontWeight: 600, color: 'var(--fg)' }}>{fallback}</div>;
  }
  return (
    <>
      {title && (
        <div data-confirm-title="1" className="text-sm" style={{ fontWeight: 600, color: 'var(--fg)' }}>{title}</div>
      )}
      {paragraphs.map((runs, i) => (
        <p key={i} data-confirm-para="1" className="text-sm" style={{ margin: 0, fontWeight: 400, color: 'var(--fg-2)', whiteSpace: 'pre-line' }}>
          {runs.map((r, j) => (r.bold
            ? <strong key={j} style={{ fontWeight: 600, color: 'var(--fg)' }}>{r.text}</strong>
            : <span key={j}>{r.text}</span>))}
        </p>
      ))}
    </>
  );
}
