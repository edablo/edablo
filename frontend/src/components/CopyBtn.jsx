// SPDX-License-Identifier: AGPL-3.0-or-later
// components/CopyBtn.jsx -- "Copy" that turns into "Copied". Moved out of ApiTokensPanel
// (T2357) when Workspace > Integrations needed the same button.
import { useState } from 'react';
import { Check, Copy } from 'lucide-react';
import { showToast } from '../utils/toast';

export default function CopyBtn({ value, title = 'Copy' }) {
  const [done, setDone] = useState(false);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(value || '');
      setDone(true);
      setTimeout(() => setDone(false), 1600);
    } catch {
      showToast('Could not copy — select and copy manually', 'error');
    }
  };
  return (
    <button type="button" onClick={copy} title={title}
      className="inline-flex items-center gap-1 px-2 py-1 text-xs rounded-lg border transition-colors shrink-0"
      style={{ borderColor: 'var(--line, #e5e7eb)', color: done ? 'var(--success)' : 'var(--fg-muted)' }}>
      {done ? <Check size={14} /> : <Copy size={14} />}
      {done ? 'Copied' : 'Copy'}
    </button>
  );
}
