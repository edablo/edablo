// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/useBuilderExcursionReturn.js — T1883: Back undoes the Start screen's
// mode switch.
//
// THE REPORT (tester #4): Home -> "Add your data" carries a Live reader into
// Designer in place, so the browser's Back returned to Home with the Designer
// chrome still up (lock/show layout in the Topbar). The mode lived in the tab,
// not in the history entry, so Back undid the URL and not the mode.
//
// THE RULE (the maintainer, T1883): going back to where the excursion started restores
// the mode it started from. Only on a POP -- a Back/Forward step -- and only onto
// the exact spot recorded in beginBuilderExcursion. A designer who later clicks
// their way to Home is making a new move, not undoing the old one, and keeps the
// mode they are in.
//
// In place, no reload, mirroring how the excursion began: the excursion flipped
// only the marker and the preview flag (never the read-draft flag), so flipping
// those two back restores exactly the state before it.
import { useEffect } from 'react';
import { useLocation, useNavigationType } from 'react-router-dom';
import { usePreview } from '../context/PreviewContext';
import { getBuilderExcursion, clearBuilderExcursion, setInterfaceMode } from '../state/interfaceView';

export default function useBuilderExcursionReturn() {
  const location = useLocation();
  const navType = useNavigationType();
  const { setPreviewMode } = usePreview() ?? {};
  useEffect(() => {
    if (navType !== 'POP') return;
    const exc = getBuilderExcursion();
    if (!exc || window.location.pathname + window.location.search !== exc.at) return;
    clearBuilderExcursion();
    setInterfaceMode(exc.from);
    setPreviewMode?.(exc.from !== 'design');
  }, [location.key, navType]);   // eslint-disable-line react-hooks/exhaustive-deps
}
