// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/ButtonRightNote.jsx -- T2700: under Roles, what this button lets
// people change although the field is locked for them. The sentence comes from the server
// (backend/button_notes.py), from the same answer the press is judged by. Plain information:
// there is nothing to confirm.
import { useEffect, useState } from 'react';
import { KeyRound } from 'lucide-react';
import { apiPost } from '../../api/client';

export default function ButtonRightNote({ btn, tableId }) {
  const [lines, setLines] = useState([]);
  const ask = ['setValues', 'form'].includes(btn?.action?.kind)
    ? JSON.stringify({ tableId, button: { buttonId: btn.buttonId || btn.id, label: btn.label, roles: btn.roles, ownerOnly: btn.ownerOnly, action: btn.action } })
    : null;
  useEffect(() => {
    let alive = true;
    const timer = setTimeout(() => {
      if (!ask) { setLines([]); return; }
      apiPost('/api/actions/rights', JSON.parse(ask))
        .then((r) => { if (alive) setLines(r?.rights || []); })
        .catch(() => { if (alive) setLines(['It could not be checked what this button lets people change.']); });
    }, 300);
    return () => { alive = false; clearTimeout(timer); };
  }, [ask]);
  return lines.map((line) => (
    <p key={line} data-button-right className="flex items-start gap-1.5 text-2xs text-fg-2 px-0.5">
      <KeyRound size={12} className="shrink-0 mt-0.5 text-fg-muted" /><span>{line}</span>
    </p>
  ));
}
