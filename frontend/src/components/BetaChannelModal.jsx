// SPDX-License-Identifier: AGPL-3.0-or-later
// components/BetaChannelModal.jsx — T84-S1: the "BETA BUILD" confirmation popup.
//
// Opened by right-clicking the "Designer" segment of the mode pill (see ViewAsMenu /
// BetaChannelControls) —
// deliberately NOT a permanent button, so a client never drifts into routine beta
// use. Two modes depending on the channel that ACTUALLY served this page
// (DbHealthContext.channel, i.e. the serving process's PANEL_ENV — honest even if
// the cookie was set but Caddy didn't route):
//   • on LIVE  → "Enter beta build" (sets edablo_channel=beta, reloads onto :8083)
//   • on BETA  → "Exit to live build" (clears the cookie, reloads back onto :8082)
//
// Crossing the channel is a full reload onto a SEPARATE process (separate sessions)
// → a re-login on the other build. The copy says so up front (T84-S4 lean: accept
// re-login as the cost of a deliberate, temporary entry). Beta writes to the SAME
// real tenant data — this is for "reproduce the bug + confirm the fix on new code",
// not destructive testing.

import { useCallback } from 'react';
import portal from '../utils/portal';
import { FlaskConical, ShieldCheck, X, AlertTriangle } from 'lucide-react';
import { ACCENT } from '../constants';
import useEscapeKey from '../hooks/useEscapeKey';
import { enterBeta, exitBeta } from '../state/releaseChannel';

export default function BetaChannelModal({ channel, onClose }) {
  useEscapeKey(onClose);
  const onBeta = channel === 'beta';

  const confirm = useCallback(() => {
    if (onBeta) exitBeta(); else enterBeta();
    // Full reload so the next request is routed by Caddy onto the other build.
    // location.reload keeps the same URL (same tenant host) — only the code layer
    // changes — and lands on the other process's login (re-login is expected).
    try { window.location.reload(); } catch { /* noop */ }
  }, [onBeta]);

  return portal(
    <div className="fixed inset-0 z-[10000] flex items-center justify-center bg-backdrop"
         onMouseDown={onClose}>
      <div className="w-[440px] max-w-overlay rounded-2xl bg-surface shadow-modal overflow-hidden"
           onMouseDown={e => e.stopPropagation()}>

        {/* Header */}
        <div className="flex items-center justify-between px-5 py-4 border-b border-line">
          <div className="flex items-center gap-2">
            {onBeta
              ? <ShieldCheck size={18} stroke="#16a34a" />
              : <FlaskConical size={18} style={{ color: ACCENT }} />}
            <h2 className="text-sm font-semibold text-fg">
              {onBeta ? 'Exit to live build' : 'Switch to the beta build'}
            </h2>
          </div>
          <button onClick={onClose} className="text-fg-faint hover:text-fg-2">
            <X size={18} />
          </button>
        </div>

        {/* Body */}
        <div className="px-5 py-4 space-y-3 text-sm text-fg-2 leading-relaxed">
          {onBeta ? (
            <>
              <p>
                You're currently on the <strong className="text-fg">beta build</strong> (test
                code). Switching back puts this session on the stable <strong className="text-fg">live
                build</strong> again.
              </p>
              <p className="text-sm text-fg-faint">
                The page will reload and you'll sign in again on the live build.
              </p>
            </>
          ) : (
            <>
              <p>
                This switches your session to the <strong className="text-fg">beta build</strong> —
                newer, test code running against your <strong>real data</strong> on this same
                workspace. Use it to reproduce an issue and confirm a fix on the new code.
              </p>
              <div className="flex items-start gap-2 rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-800">
                <AlertTriangle size={14} className="mt-0.5 shrink-0" />
                <span>
                  Beta writes to your live data, so it isn't for large or destructive
                  test edits. The page will reload and you'll sign in again on the beta
                  build; close the tab or click the BETA badge to return to live.
                </span>
              </div>
            </>
          )}
        </div>

        {/* Footer */}
        <div className="flex justify-end gap-2 px-5 py-4 border-t border-line">
          <button onClick={onClose}
            className="px-3 py-1.5 text-sm rounded-lg text-fg-2 hover:bg-surface-2">
            Cancel
          </button>
          <button onClick={confirm}
            className="px-3 py-1.5 text-sm rounded-lg text-white flex items-center gap-1.5"
            style={{ background: onBeta ? '#16a34a' : ACCENT }}>
            {onBeta ? <ShieldCheck size={14} /> : <FlaskConical size={14} />}
            {onBeta ? 'Back to live build' : 'Enter beta build'}
          </button>
        </div>
      </div>
    </div>,
    document.body
  );
}
