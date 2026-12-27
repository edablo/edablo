// SPDX-License-Identifier: AGPL-3.0-or-later
// components/WidgetErrorBoundary.jsx
// T61: per-widget render error boundary. Wraps each widget's content (inside
// WidgetWrapper) so a render crash in ONE widget shows a compact error card in
// its own cell instead of blanking the whole page through the root EB
// (main.jsx). The crash is still reported to GlitchTip, tagged with which
// widget threw. The root EB stays as the last line of defence for everything
// outside a widget boundary.
//
// Scope: error boundaries catch render/lifecycle errors only. Errors thrown in
// event handlers (onClick) or async/promise code do NOT pass through React
// boundaries -- those are caught by the global Sentry handlers (reported, but
// no inline card). That is intentional; the card is for render crashes.
//
// Reset: the boundary clears its error when `resetKeys` changes value (e.g. the
// widget config is edited/fixed in the designer, or edit mode is toggled) so a
// recovered widget drops its error card without a manual retry. The Retry
// button clears it on demand. resetKeys are compared element-wise by value, and
// the clear only runs while an error is held, so passing a fresh array every
// render is safe (no remount, no capture flood).
//
// T1433: `variant` picks the FALLBACK's geometry, nothing else -- catching,
// reporting and resetting are identical in both. 'cell' (default) is the T61
// card that fills a positioned widget cell. 'panel' is for a setup window
// (WidgetConfigPanel / WidgetInspector / SectionInspector): those are mounted
// as siblings of the page, not inside a cell, so `position:absolute; inset:0`
// would spread the card across the whole page -- the very failure mode the
// boundary exists to prevent. The panel fallback is its own small fixed frame,
// deliberately built from nothing but a div: the shell it replaces (SetupWindow
// + the config nav rail) is part of what may have just thrown, and a fallback
// that re-enters the crashed subsystem crashes again. It carries Close because
// wrapping from OUTSIDE removes the window's own close button with the window.
import { Component } from 'react';
import { TriangleAlert } from 'lucide-react';
import { ACCENT } from '../constants';
import { Sentry } from '../observability/report';
import { isDevHost } from '../utils/env';

// Mirrors SetupWindow's TOP (app topbar height): the fallback stands where the
// window it replaces stood, so the designer's eye does not have to hunt for it.
const PANEL_TOP = 52;

function sameKeys(a, b) {
  if (a === b) return true;
  if (!Array.isArray(a) || !Array.isArray(b) || a.length !== b.length) return false;
  for (let i = 0; i < a.length; i++) if (!Object.is(a[i], b[i])) return false;
  return true;
}

// T1433: build a guarded twin of a setup panel. `read` maps the inner panel's
// own props onto what the boundary needs: which panel this is (the GlitchTip
// tag), where to draw the fallback, and how the designer gets out of it -- Close
// matters because wrapping from outside removes the SetupWindow shell, its close
// button included.
//
// Call it at MODULE level, never inside a render: a component type created per
// render is a new type every pass, so React remounts the panel and the designer
// loses the chapter they were in.
//
// Each guarded panel lives in its own door file (GuardedConfigPanel.jsx,
// GuardedRecordInspectors.jsx) rather than one shared module. The first draft
// did use one, and check_import_cycles caught what that costs: a single door
// importing all three panels gave RecordLayoutDesigner an edge to
// WidgetConfigPanel and closed a 7-hop cycle through widgets/viewTypes.js --
// the T791 white-screen class, from a file that only meant to be convenient.
export function guardPanel(Inner, label, read) {
  function Guarded(props) {
    const { id, onClose } = read(props);
    return (
      <WidgetErrorBoundary
        variant="panel"
        widgetType="setup_panel"
        widgetId={id ?? 'setup'}
        label={label}
        zIndex={props.zIndex}
        onClose={onClose}
        resetKeys={[id]}
      >
        <Inner {...props} />
      </WidgetErrorBoundary>
    );
  }
  Guarded.displayName = 'Guarded(' + (Inner.displayName || Inner.name || 'Panel') + ')';
  return Guarded;
}

export default class WidgetErrorBoundary extends Component {
  constructor(props) {
    super(props);
    this.state = { error: null };
  }

  static getDerivedStateFromError(error) {
    return { error };
  }

  componentDidCatch(error, info) {
    // Mirror the root EB's capture shape, plus tags that identify the widget so
    // the GlitchTip issue points at exactly which widget crashed.
    try {
      Sentry.captureException(error, {
        contexts: { react: { componentStack: info?.componentStack } },
        tags: {
          widget_type: String(this.props.widgetType ?? 'unknown'),
          widget_id: String(this.props.widgetId ?? 'unknown'),
          ...(this.props.sectionId != null ? { section_id: String(this.props.sectionId) } : {}),
        },
      });
    } catch { /* never let reporting throw inside a boundary */ }
  }

  componentDidUpdate(prevProps) {
    if (this.state.error && !sameKeys(prevProps.resetKeys, this.props.resetKeys)) {
      this.setState({ error: null });
    }
  }

  _retry = () => this.setState({ error: null });

  render() {
    if (!this.state.error) return this.props.children;
    // T2150 (Ś-7): 'silent' is for a background mount with no UI of its own (the
    // proposal notifier) -- the capture above is the report; a card would have
    // nowhere to stand.
    if (this.props.variant === 'silent') return null;
    const dev = isDevHost();
    const msg = this.state.error?.message ? String(this.state.error.message) : '';
    if (this.props.variant === 'page') {
      return (
        <div className="p-6 flex justify-center" role="alert">
          <div className="bg-surface rounded-xl shadow-sm flex flex-col items-center gap-2 text-center" style={{ maxWidth: 360, padding: '20px 20px 16px', border: '1px solid #fecaca' }}>
            <TriangleAlert size={18} strokeWidth={2} style={{ color: ACCENT, flexShrink: 0 }} />
            <div className="text-sm" style={{ fontWeight: 500, color: 'var(--fg-2)' }}>This page crashed</div>
            <div className="text-xs" style={{ color: 'var(--fg-faint)', lineHeight: 1.4 }}>
              The rest of the app is fine. Your sidebar and other pages are untouched.
            </div>
            {dev && msg ? <div title={msg} className="text-2xs" style={{ color: 'var(--fg-faint)', maxWidth: '100%', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{msg}</div> : null}
            <div style={{ display: 'flex', gap: 8, marginTop: 2 }}>
              <button onClick={this._retry} data-tap className="text-xs" style={{ fontWeight: 500, color: ACCENT, background: 'none', border: '1px solid ' + ACCENT, borderRadius: 'calc(8px * var(--radius-factor, 1))', padding: '4px 14px', cursor: 'pointer' }}>Retry</button>
              <button onClick={() => window.history.back()} data-tap className="text-xs" style={{ fontWeight: 500, color: 'var(--fg-2)', background: 'none', border: '1px solid var(--line)', borderRadius: 'calc(8px * var(--radius-factor, 1))', padding: '4px 14px', cursor: 'pointer' }}>Back</button>
            </div>
          </div>
        </div>
      );
    }
    if (this.props.variant === 'panel') {
      const onClose = this.props.onClose;
      return (
        <div
          className="bg-surface rounded-xl shadow-modal print:hidden"
          style={{ position: 'fixed', right: 16, top: PANEL_TOP, width: 300, zIndex: this.props.zIndex ?? 50, border: '1px solid #fecaca', display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 8, padding: '16px 16px 14px', textAlign: 'center' }}
        >
          <TriangleAlert size={18} strokeWidth={2} style={{ color: ACCENT, flexShrink: 0 }} />
          <div className="text-xs" style={{ fontWeight: 500, color: 'var(--fg-2)', lineHeight: 1.35 }}>
            {this.props.label ? String(this.props.label) : "This settings panel couldn't load"}
          </div>
          <div className="text-2xs" style={{ color: 'var(--fg-faint)', lineHeight: 1.4 }}>
            {this.props.note || 'The page and your unsaved layout are untouched.'}
          </div>
          {dev && msg ? (
            <div title={msg} className="text-2xs" style={{ color: 'var(--fg-faint)', maxWidth: '100%', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{msg}</div>
          ) : null}
          <div style={{ display: 'flex', gap: 8, marginTop: 2 }}>
            <button
              onClick={this._retry}
              className="text-2xs" style={{ fontWeight: 500, color: ACCENT, background: 'none', border: '1px solid ' + ACCENT, borderRadius: 'calc(8px * var(--radius-factor, 1))', padding: '3px 12px', cursor: 'pointer' }}
            >
              {this.props.retryLabel ? this.props.retryLabel : <>Retry</>}
            </button>
            {onClose ? (
              <button
                onClick={() => { this.setState({ error: null }); onClose(); }}
                className="text-2xs" style={{ fontWeight: 500, color: 'var(--fg-2)', background: 'none', border: '1px solid var(--line)', borderRadius: 'calc(8px * var(--radius-factor, 1))', padding: '3px 12px', cursor: 'pointer' }}
              >
                Close
              </button>
            ) : null}
          </div>
        </div>
      );
    }
    return (
      <div style={{ position: 'absolute', inset: 0, overflow: 'hidden', display: 'flex', alignItems: 'center', justifyContent: 'center', padding: 10 }}>
        <div
          className="bg-surface rounded-xl"
          style={{ maxWidth: '100%', maxHeight: '100%', overflow: 'hidden', border: '1px solid #fecaca', display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: 6, padding: '12px 14px', textAlign: 'center' }}
        >
          <TriangleAlert size={18} strokeWidth={2} style={{ color: ACCENT, flexShrink: 0 }} />
          <div className="text-xs" style={{ fontWeight: 500, color: 'var(--fg-2)', lineHeight: 1.3 }}>This widget couldn&apos;t load</div>
          {dev && msg ? (
            <div
              title={msg}
              className="text-2xs" style={{ color: 'var(--fg-faint)', maxWidth: 240, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}
            >
              {msg}
            </div>
          ) : null}
          <button
            onClick={this._retry}
            className="text-2xs" style={{ marginTop: 2, fontWeight: 500, color: ACCENT, background: 'none', border: '1px solid ' + ACCENT, borderRadius: 'calc(8px * var(--radius-factor, 1))', padding: '3px 12px', cursor: 'pointer' }}
          >
            Retry
          </button>
        </div>
      </div>
    );
  }
}
