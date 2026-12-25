// SPDX-License-Identifier: AGPL-3.0-or-later
// components/DevicePreviewButton.jsx -- T2591: the device icon next to the mode
// pill. Opens the current page in a phone or tablet frame (DevicePreview.jsx).
// The Topbar mounts it for people who can design; a narrow screen is a phone
// already, and a preview never opens inside a preview.
import { Suspense, useState } from 'react';
import { MonitorSmartphone } from 'lucide-react';
import { useLocation } from 'react-router-dom';
import useNarrowViewport from '../hooks/useNarrowViewport';
import lazyWithReload from '../utils/lazyWithReload';
import { isDeviceFrame } from '../state/deviceFrame';
import { clearDeviceFrame, isDesignerOnlyPath, seedDeviceFrame } from '../state/interfaceView';
import { flushPendingPageSave } from '../state/pendingPageSave';

const DevicePreview = lazyWithReload(() => import('./DevicePreview'), 'device-preview');

export default function DevicePreviewButton() {
  const narrow = useNarrowViewport();
  const { pathname } = useLocation();
  const [open, setOpen] = useState(false);
  if (isDeviceFrame() || (narrow && !open)) return null;
  const builderPage = isDesignerOnlyPath(pathname);

  const show = async () => {
    await flushPendingPageSave();   // the last edit may still wait for its save
    seedDeviceFrame();
    setOpen(true);
  };
  const hide = () => { setOpen(false); clearDeviceFrame(); };
  return (
    <>
      <button onClick={show} disabled={builderPage} data-device-preview-open
        aria-label="Preview on a phone or tablet"
        title={builderPage ? 'Databases open only in Designer, so there is nothing to preview'
          : 'Preview this page on a phone or tablet'}
        className="p-1.5 rounded-lg flex-shrink-0 flex items-center justify-center text-fg-muted transition-colors hover:text-fg hover:bg-surface-2 disabled:opacity-40 disabled:cursor-default">
        <MonitorSmartphone size={16} />
      </button>
      {open && <Suspense fallback={null}><DevicePreview onClose={hide} /></Suspense>}
    </>
  );
}
