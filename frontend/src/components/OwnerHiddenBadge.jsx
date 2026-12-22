// SPDX-License-Identifier: AGPL-3.0-or-later
// components/OwnerHiddenBadge.jsx
// T697: the Designer-only marker of an item its owner will not see in Live.
// Without it the setting is invisible to its own author: Designer always draws
// the item, so nothing else on the canvas says why it is missing in Live.
import { EyeOff } from 'lucide-react';

export const OWNER_HIDDEN_TITLE = 'Hidden from the owner in Live — other roles see it as usual. Change it in the Access chapter.';

export default function OwnerHiddenBadge({ className = 'right-1' }) {
  return (
    <div data-owner-hidden="" title={OWNER_HIDDEN_TITLE}
      className={'absolute top-1 z-30 flex items-center justify-center w-5 h-5 rounded-full bg-surface-2 border border-line text-fg-muted shadow-sm cursor-help pointer-events-auto print:hidden ' + className}>
      <EyeOff size={12} className="shrink-0" />
    </div>
  );
}
