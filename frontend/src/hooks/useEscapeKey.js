// SPDX-License-Identifier: AGPL-3.0-or-later
import { useEffect, useRef, useCallback } from 'react';

// Global escape stack — topmost handler wins.
// Each call to useEscapeKey pushes/pops from this stack.
const _stack = [];

// T2589: an Escape belongs to the layer that was on top when the key went DOWN. A cell
// editor cancels from its own input, React unmounts it before the event gets here, and the
// layer under it (the cell selection) used to take the same Escape as well.
let _topAtPress = null;
document.addEventListener('keydown', e => {
  if (e.key === 'Escape') _topAtPress = _stack[_stack.length - 1] ?? null;
}, true);

document.addEventListener('keydown', e => {
  if (e.key === 'Escape' && _stack.length > 0) {
    if (_topAtPress && !_stack.includes(_topAtPress)) return;   // it has closed itself on this key
    _stack[_stack.length - 1]();
  }
});

/**
 * Registers onClose on the global escape stack while active=true.
 * Pressing Escape invokes only the topmost (most-nested) handler.
 * @param {Function} onClose  - called when Escape is pressed
 * @param {boolean}  active   - false to temporarily deactivate (default true)
 */
export default function useEscapeKey(onClose, active = true) {
  const ref = useRef(onClose);
  const fnRef = useRef(null);
  useEffect(() => { ref.current = onClose; });

  useEffect(() => {
    if (!active || !onClose) return;
    const fn = () => ref.current?.();
    fnRef.current = fn;
    _stack.push(fn);
    return () => {
      const i = _stack.lastIndexOf(fn);
      if (i !== -1) _stack.splice(i, 1);
      if (fnRef.current === fn) fnRef.current = null;
    };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [active, !!onClose]);

  // T988: the precise version of "is an overlay open on top of me?", for handlers
  // that are NOT Escape and therefore cannot ride the stack itself — the grid's
  // arrows and Enter. First attempt asked the DOM for any [data-portal] element,
  // which in a full app screen is essentially always true (95 components can mount
  // one), so the arrows went dead everywhere. This registrant is topmost or it is
  // not; that is the whole question, and the stack already knows the answer.
  // Reads the LIVE stack on every call, never a snapshot.
  return useCallback(() => !fnRef.current || _stack[_stack.length - 1] === fnRef.current, []);
}
