// SPDX-License-Identifier: AGPL-3.0-or-later
// components/Toast.jsx
import { useState, useEffect, useRef } from 'react';
import { useNavigate, useLocation } from 'react-router-dom';
import { Loader2 } from 'lucide-react';

import { useAuth } from '../context/AuthContext';
import { canDesign } from '../utils/roles';
import { useToastsHeld } from '../state/toastHold';   // T2591
import { Z } from '../constants';   // T1598: the layer scale

// loading toasts persist until dismissToast(id); others auto-expire.
// An actionable toast gets longer: 2.5s is enough to READ a message but
// not to decide to click one. T2591: so does one that had to wait, it may come with others.
const lifeOf = (t) => (t.action || t.waited ? 8000 : (t.type === 'error' ? 4000 : 2500));

export default function Toast() {
  const [toasts, setToasts] = useState([]);
  const navigate = useNavigate();
  const { user } = useAuth();
  // T2576: a button is there only when it does something for this person.
  const usable = (a) => !!a && (typeof a.run === 'function' || !!a.to) && (!a.design || canDesign(user));

  useEffect(() => {
    const handler = e => {
      const { id, message, type = 'error', action, group } = e.detail;
      const tid = id ?? (Date.now() + Math.random());
      // T2742: one offer to undo at a time. An older one is still a step of Ctrl+Z.
      setToasts(prev => [...(group ? prev.filter(t => t.group !== group) : prev), { id: tid, message, type, action, group }]);
    };
    const dismiss = e => {
      const { id, group } = e.detail;
      setToasts(prev => prev.filter(t => (group ? t.group !== group : t.id !== id)));
    };
    // Text swap in place (progress counters). Deliberately does NOT create the
    // toast when the id is unknown: an update arriving after its pill was
    // dismissed must stay silent, not resurrect it.
    const update = e => {
      const { id, message } = e.detail;
      setToasts(prev => prev.map(t => (t.id === id ? { ...t, message } : t)));
    };
    window.addEventListener('edablo:toast', handler);
    window.addEventListener('edablo:toast-dismiss', dismiss);
    window.addEventListener('edablo:toast-update', update);
    return () => {
      window.removeEventListener('edablo:toast', handler);
      window.removeEventListener('edablo:toast-dismiss', dismiss);
      window.removeEventListener('edablo:toast-update', update);
    };
  }, []);

  // T2742: the offer belongs to the page where the press was made.
  const { pathname } = useLocation();
  useEffect(() => { setToasts(prev => (prev.some(t => t.group === 'undo') ? prev.filter(t => t.group !== 'undo') : prev)); }, [pathname]);

  // The time of a toast runs only while it can be seen: a held one (T2591) starts again on release.
  const held = useToastsHeld();
  const timers = useRef(new Map());
  useEffect(() => {
    const running = timers.current;
    for (const [id, timer] of running) {
      if (held || !toasts.some(t => t.id === id)) { clearTimeout(timer); running.delete(id); }
    }
    if (held) {
      if (toasts.some(t => !t.waited)) setToasts(prev => prev.map(t => (t.waited ? t : { ...t, waited: true })));
      return;
    }
    for (const t of toasts) {
      if (t.type === 'loading' || running.has(t.id)) continue;
      running.set(t.id, setTimeout(() => setToasts(prev => prev.filter(x => x.id !== t.id)), lifeOf(t)));
    }
  }, [toasts, held]);
  useEffect(() => { const running = timers.current; return () => { running.forEach(clearTimeout); running.clear(); }; }, []);

  // T1469: the container is rendered ALWAYS, empty or not. A live region has to
  // be in the document BEFORE the text lands in it -- a region that appears
  // together with its first message is commonly not announced at all, which is
  // the whole failure this is meant to fix. Empty it costs one fixed, click-through
  // div; `role="status"` implies aria-live="polite", and both are spelled out
  // because the pair is what readers actually key off.
  return (
    <div role="status" aria-live="polite" aria-atomic="false"
      style={{ position:'fixed', bottom:24, left:'50%', transform:'translateX(-50%)', zIndex:Z.toast, display:'flex', flexDirection:'column', gap:6, alignItems:'center', pointerEvents:'none' }}>
      {!held && toasts.map(t => (
        <div key={t.id} className={(t.type === 'error' || t.type === 'success' || t.type === 'info') ? 'text-sm' : 'text-xs'} style={{
          background: t.type === 'error' ? 'rgba(239,68,68,0.92)'
            : (t.type === 'success' || t.type === 'info') ? 'rgb(var(--accent-rgb) / 0.92)'
            : 'rgba(55,65,81,0.82)',
          color: 'white',
          padding: (t.type === 'error' || t.type === 'success' || t.type === 'info') ? '8px 16px' : (t.type === 'loading' ? '7px 14px' : '5px 12px'),
          borderRadius: 'calc(8px * var(--radius-factor, 1))',
          fontWeight: (t.type === 'error' || t.type === 'success' || t.type === 'info') ? 500 : 400,
          boxShadow: (t.type === 'error' || t.type === 'success' || t.type === 'info') ? 'var(--shadow-menu)' : 'var(--shadow-menu)',
          backdropFilter: 'blur(4px)',
          // T1193: a pill that cannot wrap is a pill that can only carry a
          // slogan. Once an error carries the upstream service's own words
          // ("...not registered for POST requests. Did you mean to make a GET
          // request?"), 'nowrap' with no width bound lays it out as one line
          // far wider than the viewport and centres it, so BOTH ends fall off
          // screen -- the diagnosis is present and unreadable. Short toasts are
          // unaffected: wrapping only engages past maxWidth.
          whiteSpace: 'pre-wrap',
          overflowWrap: 'anywhere',
          maxWidth: 'min(680px, calc(100vw - 32px))',
          display: 'flex', alignItems: 'center', gap: 8,
          pointerEvents: usable(t.action) ? 'auto' : 'none',
        }}>
          {t.type === 'loading' && (
            <Loader2 size={14} className="animate-spin" style={{ flexShrink: 0 }} />
          )}
          {t.message}
          {usable(t.action) && (
            <button
              onClick={() => {
                setToasts(prev => prev.filter(x => x.id !== t.id));
                if (t.action.to) { navigate(t.action.to); return; }
                Promise.resolve(t.action.run()).catch(() => {
                  window.dispatchEvent(new CustomEvent('edablo:toast', {
                    detail: { message: t.action.failMessage || 'Could not undo', type: 'error' },
                  }));
                });
              }}
              style={{
                marginLeft: 4, padding: '2px 8px', fontWeight: 600,
                flexShrink: 0, whiteSpace: 'nowrap',   // T2494: a two-line message squeezed "Review" into "Rev / iew"
                borderRadius: 'calc(8px * var(--radius-factor, 1))',
                background: 'rgba(255,255,255,0.22)', color: 'white',
                border: 'none', cursor: 'pointer',
              }}>
              {t.action.label || 'Undo'}
            </button>
          )}
        </div>
      ))}
    </div>
  );
}
