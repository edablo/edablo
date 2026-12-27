// SPDX-License-Identifier: AGPL-3.0-or-later
// components/PageSettingsLauncher.jsx -- the button that opens the page's own
// settings, and the one line InterfacePage pays for having them (T1534 S3).
//
// ⚠ WHY THIS FILE EXISTS AT ALL, because "a button and a boolean" is normally not
// a component: `InterfacePage` sits at its FUNCTION cap (804 lines, re-cut to the
// measured size by T1678 -- extracting shrinks the file and re-cuts the baseline,
// it does not bank slack). Every line of open-state, panel render and button
// markup would have been a line the host cannot afford. Here they cost the host
// exactly one.
// That makes this a real seam rather than a dodge: what the host needs to know is
// "the page has settings and the designer can open them", and everything else --
// whether they are in a window, what is in them, when they are open -- is this
// file's business. The gate's own warning applies to me too ("a length cap cannot
// tell a real seam from lines moved next door"), so: the block reads TWO names
// from its host (`config`, `onPatchPage`) and gives nothing back.
//
// ⚠ It does NOT publish the kiosk flag to the store, and must never go back to
// doing so: this component is rendered `{editMode && ...}`, so anything it
// publishes exists in Designer only -- and a kiosk is a screen running in LIVE.
// That ownership sits in usePageEditor, which loads the config in every mode.
import { useState } from 'react';
import { Settings } from 'lucide-react';
import { lazyDialog } from './lazyPart';

const PageSettingsPanel = lazyDialog(() => import('./PageSettingsPanel'), 'pagesettings');   // T2647

export default function PageSettingsLauncher({ config, onPatchPage }) {
  const [open, setOpen] = useState(false);

  return (
    <>
      <button type="button" data-page-settings-open title="Page settings"
        onClick={() => setOpen(true)}
        className="flex-shrink-0 p-1.5 rounded-lg text-fg-muted hover:bg-surface-2 transition-colors">
        <Settings size={14} />
      </button>
      {open && (
        <PageSettingsPanel config={config} onPatchPage={onPatchPage} onClose={() => setOpen(false)} />
      )}
    </>
  );
}
