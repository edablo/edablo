// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/CadViewer/stdViews.jsx
// T2220: standard-view chips (Front/Back/Left/Right/Top/Bottom/Iso) for StepView, oriented
// exactly as in SolidWorks (Y up, Front looks from +Z) — the maintainer's call, so the views match
// what the designers see in SW. Camera only: measure/section/edges untouched.
// Split out of StepView.jsx (file-size cap). The seam: StepView hands in its camera,
// controls and a place(dir) callback (fit distance + near/far + render); nothing here reads
// StepView's state.
import * as THREE from 'three';

// dir = target → camera. Top/Bottom carry a tiny +Z tilt so OrbitControls (Y-up, polar angle
// clamped off the pole) and lookAt stay defined; it also yields SW's screen orientation:
// Top → -Z up (front edge at the bottom), Bottom → +Z up. X stays screen-right in
// Front/Top/Bottom.
const VIEW_TILT = 1e-4;
export const STD_VIEWS = [
  { id: 'front', label: 'Front', dir: [0, 0, 1] },
  { id: 'back', label: 'Back', dir: [0, 0, -1] },
  { id: 'left', label: 'Left', dir: [-1, 0, 0] },
  { id: 'right', label: 'Right', dir: [1, 0, 0] },
  { id: 'top', label: 'Top', dir: [0, 1, VIEW_TILT] },
  { id: 'bottom', label: 'Bottom', dir: [0, -1, VIEW_TILT] },
  { id: 'iso', label: 'Iso', dir: [1, 1, 1] },
];
const VIEW_ANIM_MS = 300;

// ~300 ms tween from the current viewing direction to a standard one. A quaternion slerp
// (setFromUnitVectors) also handles the antiparallel case (Front → Back).
// T2222: getCamera() — the active camera can switch (perspective/ortho rig); onDone runs only
// when the tween finishes (not when the user grabs the model and stop() cancels it).
export function createViewTween(getCamera, controls, place) {
  let animId = 0;
  const stop = () => { if (animId) { cancelAnimationFrame(animId); animId = 0; } };
  const setView = (dirArr, onDone) => {
    stop();
    const to = new THREE.Vector3(...dirArr).normalize();
    const from = getCamera().position.clone().sub(controls.target);
    if (from.lengthSq() < 1e-12) { place(to); onDone?.(); return; }
    from.normalize();
    const q = new THREE.Quaternion().setFromUnitVectors(from, to);
    const qt = new THREE.Quaternion();
    const t0 = performance.now();
    const step = (now) => {
      const t = Math.min(1, (now - t0) / VIEW_ANIM_MS);
      const e = t < 0.5 ? 2 * t * t : 1 - ((-2 * t + 2) ** 2) / 2;   // easeInOutQuad
      qt.identity().slerp(q, e);
      place(t < 1 ? from.clone().applyQuaternion(qt) : to);
      animId = t < 1 ? requestAnimationFrame(step) : 0;
      if (t >= 1) onDone?.();
    };
    animId = requestAnimationFrame(step);
  };
  return { setView, stop };
}

export function StdViewBar({ onView }) {
  return (
    <div data-testid="cad-std-views" style={{
      position: 'absolute', top: 10, left: 10, zIndex: 2, maxWidth: 'calc(100% - 220px)',
      display: 'flex', flexWrap: 'wrap', gap: 4,
      background: 'rgba(17,24,39,0.85)', border: '1px solid #374151', borderRadius: 'calc(8px * var(--radius-factor, 1))', padding: 4,
    }}>
      {STD_VIEWS.map((v) => (
        <button key={v.id} data-view={v.id} title={`${v.label} view`} onClick={() => onView(v)}
          style={{
            height: 24, padding: '0 8px', borderRadius: 'calc(8px * var(--radius-factor, 1))', cursor: 'pointer',
            fontSize: 11, fontWeight: 600, background: 'transparent', border: '1px solid #374151', color: '#d1d5db',
          }}>{v.label}</button>
      ))}
    </div>
  );
}
