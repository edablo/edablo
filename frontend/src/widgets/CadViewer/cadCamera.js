// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/CadViewer/cadCamera.js
// T2222: perspective + orthographic camera rig for StepView ("variant B", the maintainer 2026-11-13).
// Perspective stays the default; the standard side views (Front/Back/Left/Right/Top/Bottom)
// end in an orthographic projection like a drawing; a ROTATE gesture from an ortho view
// drops back to perspective. T2222 variant A (the maintainer 2026-11-14): the toolbar toggle shows and
// sets the CURRENT projection (no "always ortho" lock any more).
// One OrbitControls instance — in three 0.171 `controls.object` is a plain property, so the
// rig swaps it. Both switches keep the apparent size of the model on screen:
//   persp → ortho: frustum height = 2·dist·tan(fov/2)
//   ortho → persp: dist = (frustum height / zoom) / (2·tan(fov/2))
// The seam: StepView hands in its perspective camera, controls, headlight and scene; nothing
// here reads StepView state. onChange(cam) tells it which camera to render with.
import * as THREE from 'three';

// OrbitControls _STATE values (three 0.171): ROTATE 0, TOUCH_ROTATE 3, TOUCH_DOLLY_ROTATE 6.
const ROTATE_STATES = new Set([0, 3, 6]);

export function createCameraRig({ persp, controls, light, scene, onChange }) {
  const ortho = new THREE.OrthographicCamera(-1, 1, 1, -1, -1, 1);
  ortho.up.copy(persp.up);
  scene.add(ortho);
  const halfTan = () => Math.tan(THREE.MathUtils.degToRad(persp.fov) / 2);
  let aspect = 1;
  const frame = (h) => {
    ortho.top = h / 2; ortho.bottom = -h / 2;
    ortho.left = (-h * aspect) / 2; ortho.right = (h * aspect) / 2;
  };
  const rig = { persp, ortho, active: persp };
  const activate = (cam) => {
    rig.active = cam;
    controls.object = cam;
    cam.add(light);            // Object3D.add re-parents: the headlight follows the active camera
    cam.updateMatrixWorld();
    onChange?.(cam);
  };
  rig.setAspect = (a) => {
    aspect = a;
    persp.aspect = a; persp.updateProjectionMatrix();
    frame(ortho.top - ortho.bottom); ortho.updateProjectionMatrix();
  };
  // Fit the ortho frustum to what a perspective camera at `dist` would show; clip range spans
  // the model (ortho near may be negative).
  rig.frameOrtho = (dist, radius) => {
    frame(2 * dist * halfTan());
    ortho.zoom = 1;
    ortho.near = dist - radius * 4;
    ortho.far = dist + radius * 4;
    ortho.updateProjectionMatrix();
  };
  rig.toOrtho = (radius) => {
    if (rig.active === ortho) return false;
    const dist = persp.position.distanceTo(controls.target);
    ortho.position.copy(persp.position);
    ortho.quaternion.copy(persp.quaternion);
    rig.frameOrtho(dist, radius);
    activate(ortho);
    return true;
  };
  rig.toPersp = (radius) => {
    if (rig.active === persp) return false;
    const h = (ortho.top - ortho.bottom) / ortho.zoom;
    const dist = h / (2 * halfTan());
    const dir = ortho.position.clone().sub(controls.target).normalize();
    persp.position.copy(controls.target).addScaledVector(dir, dist);
    persp.quaternion.copy(ortho.quaternion);
    persp.near = Math.max(radius / 1000, 0.001);
    persp.far = dist + radius * 4;
    persp.updateProjectionMatrix();
    activate(persp);
    return true;
  };
  // Call on a pointer drag past the click threshold: a ROTATE gesture (not pan/zoom) out of an
  // ortho view returns to perspective.
  rig.followGesture = (radius) => {
    if (rig.active !== ortho || !ROTATE_STATES.has(controls.state)) return false;
    return rig.toPersp(radius);
  };
  // World units per screen pixel at a hit distance — the edge-snap threshold for the measure.
  rig.unitsPerPx = (hitDistance, rectHeight) => (rig.active === ortho
    ? (ortho.top - ortho.bottom) / ortho.zoom / rectHeight
    : (2 * hitDistance * halfTan()) / rectHeight);
  // Wiring for the view chips and the projection toggle (tween = stdViews createViewTween).
  // Variant A: a side view switches to ortho AT THE CLICK (the toggle lights up at once) and
  // the tween turns the ortho camera; Iso switches to perspective. The toggle flips the
  // projection of the current view direction.
  rig.viewModes = ({ tween, getRadius, render }) => ({
    setView(v) {
      if (v.id === 'iso') rig.toPersp(getRadius()); else rig.toOrtho(getRadius());
      tween.setView(v.dir, render);
    },
    toggleOrtho() {
      tween.stop();
      if (rig.active === ortho) rig.toPersp(getRadius()); else rig.toOrtho(getRadius());
      render();
    },
  });
  return rig;
}

// T2236: zoom to the point under the cursor (CAD-style), for perspective and ortho alike.
// OrbitControls' zoomToCursor moves the camera down the pointer ray by a fraction of the TARGET
// distance, so with the target at the model centre a wheel over a near surface flies through it.
// Before OrbitControls sees the wheel (capture on the mount, an ancestor of its canvas), slide the
// target along the view axis to the depth of the surface under the cursor: the view does not
// change (the target stays on the view axis) and each step is a fraction of the distance to what
// the user points at. Ortho zooms by frustum, so it needs no anchor. Returns the teardown.
export function attachZoomToCursor({ mount, canvas, controls, getCamera, modelGroup, isClipped }) {
  controls.zoomToCursor = true;
  const ray = new THREE.Raycaster();
  const ndc = new THREE.Vector2();
  const onWheel = (e) => {
    const camera = getCamera();
    if (e.target !== canvas || !camera.isPerspectiveCamera || !modelGroup.children.length) return;
    const rect = canvas.getBoundingClientRect();
    ndc.set(((e.clientX - rect.left) / rect.width) * 2 - 1, -((e.clientY - rect.top) / rect.height) * 2 + 1);
    ray.setFromCamera(ndc, camera);
    const hit = ray.intersectObjects(modelGroup.children, false).find((h) => !isClipped?.(h.point));   // skip what a section hides
    if (!hit) return;
    const fwd = camera.getWorldDirection(new THREE.Vector3());
    const depth = hit.point.clone().sub(camera.position).dot(fwd);
    if (depth > camera.near) controls.target.copy(camera.position).addScaledVector(fwd, depth);
  };
  mount.addEventListener('wheel', onWheel, { capture: true, passive: true });
  return () => mount.removeEventListener('wheel', onWheel, { capture: true });
}
