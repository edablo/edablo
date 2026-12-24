// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/toast.js — global toast helper
// Usage: showToast('message') or showToast('message', 'success')
// T2576: `action` = a button in the toast: {label, run} or {label, to: '/a/panel/path'}
// (`design: true`: shown only to people who may open the designer's pages).
// Toast.jsx must be mounted once (in Layout) to listen for these events.
export const showToast = (message, type = 'error', action = undefined) => {
  window.dispatchEvent(new CustomEvent('edablo:toast', { detail: { message, type, action } }));
};

// Persistent "loading" toast (spinner, no auto-dismiss). Returns an id; call
// dismissToast(id) when the operation finishes. Used for long async ops like
// table duplication where the user should see progress but keep working.
export const showLoadingToast = (message) => {
  const id = `load_${Date.now()}_${Math.random().toString(36).slice(2)}`;
  window.dispatchEvent(new CustomEvent('edablo:toast', { detail: { id, message, type: 'loading' } }));
  return id;
};

// Change the text of an already-visible toast (a loading pill counting up, say)
// WITHOUT stacking a second one. Re-dispatching `edablo:toast` with the same id
// would not work: the listener appends unconditionally, so the "update" would
// land as a duplicate pill under the original. No-ops on an unknown id.
export const updateToast = (id, message) => {
  if (!id) return;
  window.dispatchEvent(new CustomEvent('edablo:toast-update', { detail: { id, message } }));
};

export const dismissToast = (id) => {
  if (!id) return;
  window.dispatchEvent(new CustomEvent('edablo:toast-dismiss', { detail: { id } }));
};
