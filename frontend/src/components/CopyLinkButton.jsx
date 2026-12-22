// SPDX-License-Identifier: AGPL-3.0-or-later
// components/CopyLinkButton.jsx
// Reusable "copy link" action (T113 S2). Copies a deep-link URL to the clipboard
// and briefly flips to a check. Default target = current URL — for the
// record-detail modal that is the record deep-link (`/r/{tid}/{rid}`, RecordHostStack
// is URL-authoritative). Reused by page-level settings in S4.
//
// Share == copy-link (decyzja the maintainer 2026-07-03): no public link, this button is
// the whole "share" story.
import { useState } from 'react';
import { Link2, Check } from 'lucide-react';

export default function CopyLinkButton({
  url = null,                 // explicit URL, else current href
  size = 14,
  className = '',
  title = 'Copy link',
}) {
  const [copied, setCopied] = useState(false);

  const copy = async () => {
    const href = url || window.location.href;
    try {
      await navigator.clipboard.writeText(href);
    } catch {
      // Fallback for blocked clipboard API (older / permission-denied).
      const ta = document.createElement('textarea');
      ta.value = href;
      ta.style.position = 'fixed';
      ta.style.opacity = '0';
      document.body.appendChild(ta);
      ta.select();
      try { document.execCommand('copy'); } catch { /* give up silently */ }
      document.body.removeChild(ta);
    }
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  };

  return (
    <button
      onClick={copy}
      title={copied ? 'Copied!' : title}
      className={className}
    >
      {copied ? <Check size={size} /> : <Link2 size={size} />}
    </button>
  );
}
