// SPDX-License-Identifier: AGPL-3.0-or-later
// api/auth.js — wywołania autentykacji
// getMe() nie przekierowuje przy 401 — AuthContext sam decyduje

import { apiFetch, apiGet, apiPut } from './client';
import { rememberSession } from '../state/sessionHint';   // T1783
import { uiLang } from '../i18n';

/**
 * Pobiera dane zalogowanego użytkownika.
 * Zwraca null jeśli nie zalogowany (401).
 */
export async function getMe() {
  // Raw fetch (NOT apiFetch): an auth network blip must not trigger the offline
  // overlay or a reload loop — it simply resolves to "not logged in".
  //
  // T1783: the answer is also remembered here, in ONE place, rather than at the
  // three call sites that consume it (AuthProvider's mount, refreshUser, and the
  // login page's own finishLogin — which runs WITHOUT remounting the provider, so
  // a fresh sign-in would otherwise never record anything). What is remembered is
  // a boolean: has this browser ever seen a logged-in answer. state/sessionHint.js
  // explains what it buys and the one way it can be wrong.
  //
  // ⚠ A NETWORK failure must not erase it. "I could not ask" is not "there is
  // nobody": clearing on a blip would send a signed-in user to the login form and
  // keep them there while the network was down.
  try {
    const res = await apiFetch("/api/auth/me", { noOfflineReport: true, timeoutMs: 0 });
    if (res.status === 401) { rememberSession(null); return null; }
    if (!res.ok) return null;
    const me = await res.json();
    rememberSession(me);
    return me;
  } catch {
    return null;
  }
}

/**
 * Loguje użytkownika. Zwraca {ok: true} lub {error: "..."}
 */
export async function loginUser(username, password, remember = false) {
  const form = new FormData();
  form.append("username", username);
  form.append("password", password);
  if (remember) form.append("remember", "on");

  try {
    const res = await apiFetch("/api/auth/login", {
      method: "POST",
      body: form,
      noOfflineReport: true,
      timeoutMs: 0,
    });
    return await res.json();
  } catch {
    return { error: "Network error — try again" };
  }
}

/**
 * Wylogowuje użytkownika.
 */
export async function logoutUser() {
  try {
    await apiFetch("/api/auth/logout", { method: "POST", noOfflineReport: true, timeoutMs: 0 });
  } catch {}
}

/**
 * Upload or replace own avatar (png/jpg/webp/gif, max 2 MB).
 * Returns { avatarUrl }.
 */
export async function uploadAvatar(file) {
  const fd = new FormData();
  fd.append("file", file);
  const res = await apiFetch("/api/auth/avatar", { method: "POST", body: fd, timeoutMs: 0 });
  if (!res.ok) {
    const msg = await res.text().catch(() => "Upload failed");
    throw new Error(msg);
  }
  return res.json();
}

/**
 * Delete own avatar.
 */
export async function deleteAvatar() {
  const res = await apiFetch("/api/auth/avatar", { method: "DELETE" });
  if (!res.ok) throw new Error("Delete failed");
  return res.json();
}

/**
 * Invite link: fetch the bound email for a token (prefill the set-password form).
 * Returns { email } or throws (invalid/expired).
 */
export async function getInvite(token) {
  const res = await apiFetch(`/api/auth/invite/${encodeURIComponent(token)}`, {
    noOfflineReport: true, timeoutMs: 0,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw Object.assign(new Error(data?.detail || "This invite link is invalid or has expired"),
                                   { status: res.status });
  return data;
}

/**
 * Invite link: set the password for the token's bound user and sign in.
 * Returns { ok, tenant_id } on success; throws on error.
 */
export async function acceptInvite(token, newPassword) {
  const res = await apiFetch(`/api/auth/invite/${encodeURIComponent(token)}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ new_password: newPassword }),
    noOfflineReport: true,
    timeoutMs: 0,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw Object.assign(new Error(data?.detail || data?.error || "Failed to set password"),
                                   { status: res.status });
  return data;
}

/**
 * T35-S2: self-service password reset. The server always answers {ok:true}
 * (unknown address, deactivated account and mail failure look identical — no user
 * enumeration), so the UI shows the same neutral confirmation either way.
 */
export async function requestPasswordReset(email) {
  const res = await apiFetch("/api/auth/forgot-password", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, lang: uiLang() }),
    noOfflineReport: true,
    timeoutMs: 0,
  });
  if (!res.ok) throw new Error("Server error — try again");
  return res.json().catch(() => ({ ok: true }));
}

/**
 * T2386: the public demo's shared sign-in for THIS host, printed on the login
 * page. {demo:false} everywhere else; any failure reads the same way.
 */
export async function getDemoLogin() {
  try {
    const res = await apiFetch("/api/auth/demo-login", { noOfflineReport: true });
    if (!res.ok) return { demo: false };
    return await res.json();
  } catch {
    return { demo: false };
  }
}

/* ── T33: two-factor authentication ──────────────────────────────────────────── */

/**
 * Second step of sign-in for TOTP-enabled accounts. Exchanges the short-lived
 * challenge minted by /login plus a 6-digit TOTP (or a one-time recovery code)
 * for a session cookie. Returns {ok, tenant_id} on success, {error, status}
 * otherwise — status 401 means the challenge expired or burned (too many tries)
 * and the user must start again from the password step.
 */
export async function login2fa(challenge, code) {
  try {
    const res = await apiFetch("/api/auth/login/2fa", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ challenge, code }),
      noOfflineReport: true,
      timeoutMs: 0,
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) return { error: data?.detail || "Invalid code", status: res.status };
    return data;
  } catch {
    return { error: "Network error — try again", status: 0 };
  }
}

/**
 * Current user's 2FA state: { enabled, recovery_left }.
 * Throws with e.status — 503 = not available for this account (legacy/config
 * users without a per-tenant row), which the UI treats as "hide the section".
 */
export async function twofaStatus() {
  const res = await apiFetch("/api/auth/2fa/status");
  if (!res.ok) {
    const e = new Error("2FA unavailable");
    e.status = res.status;
    throw e;
  }
  return res.json();
}

/**
 * Begin enrollment: returns { secret, otpauth_uri, qr_svg }. This mints a
 * PENDING secret only — nothing gates login until twofaEnable confirms it.
 */
export async function twofaSetup(password) {
  const res = await apiFetch("/api/auth/2fa/setup", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ password }),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const e = new Error(data?.detail || "Could not start 2FA setup");
    e.status = res.status;
    throw e;
  }
  return data;
}

/**
 * Confirm enrollment with a code from the app.
 * Returns { ok, recovery_codes } — plaintexts, shown exactly once.
 */
export async function twofaEnable(code) {
  const res = await apiFetch("/api/auth/2fa/enable", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ code }),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const e = new Error(data?.detail || "Invalid code");
    e.status = res.status;
    throw e;
  }
  return data;
}

/**
 * Turn 2FA off. While enabled this requires a valid current TOTP or recovery
 * code; with only a pending (unconfirmed) setup any value clears it.
 */
export async function twofaDisable(code) {
  const res = await apiFetch("/api/auth/2fa/disable", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ code: code || "" }),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const e = new Error(data?.detail || "Invalid code");
    e.status = res.status;
    throw e;
  }
  return data;
}

/* ── T83-S5: the platform-operator client API is GONE ──────────────────────────
 * operatorLogin / getOperatorTenants / enterTenant / setTenantMaxDatabases used
 * to wrap /api/auth/operator/*, i.e. the cross-tenant "enter as dev" god-mode.
 * Those endpoints no longer exist. Customer management now goes through the
 * Customers tab of the EDABLO tenant (api/customers.js): create, suspend/activate,
 * base limit, and a reset link MAILED to the customer — none of which can read a
 * customer's business data or become that customer.
 */

/** T2365 (owner): the company rule and the active accounts without 2FA. */
export const twofaPolicy = () => apiGet("/api/auth/2fa/policy");
export const saveTwofaPolicy = (roles) => apiPut("/api/auth/2fa/policy", { roles });
