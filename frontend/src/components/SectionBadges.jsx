// SPDX-License-Identifier: AGPL-3.0-or-later
// components/SectionBadges.jsx
// The Designer-only corner markers of a section (page or record layout): a
// visibility rule (T1073) and "hidden from the owner in Live" (T697). At runtime
// the settings ANSWER instead of announcing themselves, so the canvas mounts this
// in edit mode only. It sits on the <section> and not inside either header branch,
// because a section shows one of two headers in edit mode -- the real one, or the
// dashed "click to configure" strip when it has no title -- and a setting is worth
// seeing in both.
import { EyeDashed } from 'lucide-react';
import OwnerHiddenBadge from './OwnerHiddenBadge';

export default function SectionBadges({ header }) {
  const conditional = header.visibleWhen?.conditions?.length > 0;
  return (
    <>
      {conditional && (
        <div className="absolute top-1 right-1 z-30 flex items-center justify-center w-5 h-5 rounded-full bg-surface-2 border border-line text-fg-muted shadow-sm cursor-help pointer-events-auto print:hidden"
          title={header.visibleWhenMode === 'collapse'
            ? 'Conditional visibility — this section starts collapsed when the rule does not match'
            : 'Conditional visibility — this section is hidden when the rule does not match'}>
          <EyeDashed size={14} className="shrink-0" />
        </div>
      )}
      {header.hideForOwner && !header.ownerOnly && <OwnerHiddenBadge className={conditional ? 'right-7' : 'right-1'} />}
    </>
  );
}
