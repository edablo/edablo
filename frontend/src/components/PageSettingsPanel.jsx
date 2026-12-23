// SPDX-License-Identifier: AGPL-3.0-or-later
// components/PageSettingsPanel.jsx -- settings that belong to the PAGE, not to a
// widget, a view or a section (T1534 S3).
//
// the maintainer's decision 2026-09-12, second question of the kiosk slice. He was offered
// three homes for the kiosk switch and chose a NEW panel over the two cheaper
// ones, and the reason matters more than the choice:
//   rejected -- a chapter in the existing config panel. Cheapest, and verified to
//               be buildable before it was offered (GuardedConfigPanel already
//               takes widgetType="view" and "section_header", i.e. subjects that
//               are not widgets). Still rejected.
//   rejected -- the navigation editor, where the page entry already lives next to
//               its icon, roles and the S1 thumb-bar flag. Least code of all, but
//               it mixes "where the page sits in the menu" with "how the page
//               behaves", and it would store the flag in sidebar_config -- the
//               very file rejected as storage when he chose a page flag over a
//               tenant switch.
// ⚠ So read this file as THE MISSING CONFIGURATION LAYER, arriving with kiosk as
// its first tenant -- not as "kiosk got its own window". The same panel is where
// the next page-level property goes, and that is why its one control is not
// hard-wired into the shell around it.
//
// The shell is SetupWindow (T309): one frame for every setup surface, so this
// inherits float/dock, geometry persistence and the click-away rules rather than
// growing a fourth copy of them. No ConfigNavRail yet -- a rail with one chapter
// is furniture. It goes in when there is a second chapter, and the shell offers
// it to any host that passes railContent.
import { useState } from 'react';
import SetupWindow from './SetupWindow';
import { SetupGroup, ToggleRow, F, FI } from './widgetConfig/PanelPrimitives';
import { normaliseKiosk, switchKiosk, MIN_INTERVAL_S, MAX_INTERVAL_S } from '../utils/kioskRefresh';

export default function PageSettingsPanel({ config, onPatchPage, onClose }) {
  const k = normaliseKiosk(config?.kiosk);
  // The interval is held as TEXT while it is being typed. Committing every
  // keystroke through normaliseKiosk would clamp "3" to the 15s floor the moment
  // the 3 of "300" arrived, and the field would fight the person using it.
  const [draftInterval, setDraftInterval] = useState(String(k.intervalS));

  const patch = (next) => onPatchPage({ kiosk: { ...k, ...next } });
  const commitInterval = () => {
    const n = Number(draftInterval);
    const clamped = normaliseKiosk({ ...k, enabled: true, intervalS: n }).intervalS;
    setDraftInterval(String(clamped));   // show what was actually stored, never a silent difference
    if (clamped !== k.intervalS) patch({ intervalS: clamped });
  };

  return (
    <SetupWindow
      storageKey="setupWin:pageSettings"
      defaultMode="float"
      zIndex={50}
      onClose={onClose}
      title={<span className="text-xs font-semibold text-fg-muted uppercase tracking-wide">page settings</span>}
    >
      <div className="p-3 space-y-3" data-page-settings>
        <SetupGroup label="Kiosk / TV">
          <ToggleRow
            label="Kiosk mode"
            on={k.enabled}
            set={(on) => patch(switchKiosk(k, on))}
            hint="Hides the sidebar, topbar and phone tab bar, and reloads the page on a timer. For a screen nobody is standing at."
          />
          {k.enabled && (
            <>
              <F label="Reload every (s)"
                 hint={`Between ${MIN_INTERVAL_S} and ${MAX_INTERVAL_S}. A value outside that is stored clamped, not refused.`}>
                <FI value={draftInterval} onChange={setDraftInterval} placeholder="120" />
              </F>
              {/* Commit on demand rather than on blur: FI's onChange fires per
                  keystroke, and a blur-commit would still clamp a half-typed
                  number if focus moved for any other reason. */}
              <button type="button" onClick={commitInterval}
                      className="text-2xs text-accent hover:text-accent-strong">
                Apply interval
              </button>
              <ToggleRow
                label="Keep the screen awake"
                on={k.keepAwake}
                set={(on) => patch({ keepAwake: on })}
                hint="Best effort — some browsers have no Wake Lock, and a wallboard that dims is a degraded kiosk, not a broken one."
              />
              {/* ⚠ Editing STAYS possible on a kiosk. The maintainer's answer to the second
                  question settles it: the reload HOLDS while a form has unsaved
                  changes and says so. Had kiosk been read-only, that question
                  would have had no subject. */}
              <p className="text-2xs text-fg-faint">
                Auto-reload pauses while a form on this page has unsaved changes, and says so on screen.
              </p>
            </>
          )}
        </SetupGroup>
      </div>
    </SetupWindow>
  );
}
