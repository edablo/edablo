// SPDX-License-Identifier: AGPL-3.0-or-later
// pages/Login.jsx — strona logowania EDABLO
// If the server reports requires_password_reset, we don't set a password here —
// the user must use their one-time invite link. T1620: this used to name the
// owner's force-reset endpoint as the cause; that endpoint is gone, and the flag
// now comes from the two paths that still write it — a cross-tenant reset
// (router_customers) and an invite sent as a link (router_provision).
// If it reports requires_2fa (T33), the password checked out but the account has
// an authenticator: we hold the short-lived challenge and ask for the one-time
// code, exchanging both at /api/auth/login/2fa for the session cookie.

import { useEffect, useState } from "react";
import { ACCENT } from "../constants";
import { Eye, EyeOff } from "lucide-react";
import { useNavigate, useLocation } from "react-router-dom";
import { loginUser, login2fa, getMe, requestPasswordReset, getDemoLogin } from "../api/auth";
import { getMenu } from "../api/system";
import { useAuth } from "../context/AuthContext";
import { usePreview } from "../context/PreviewContext";
import { clearInterfaceMode, syncInterfaceMode } from "../state/interfaceView";
import { setRolesConfig } from "../utils/roles";
import BrandLogo from "../components/BrandLogo";
import Attribution from "../components/Attribution";
import { safeNext } from "../state/loginReturn";

const inputCls = `w-full border border-line bg-surface text-fg rounded-xl px-4 py-3 text-base sm:text-sm
                  focus:outline-none focus:border-edablo focus:ring-edablo`;

async function resolveFirstPage() {
  try {
    const menuData = await getMenu();
    for (const sec of (menuData?.menu ?? [])) {
      const firstSub = sec.subsections?.[0];
      if (firstSub?.url) {
        return firstSub.url.startsWith("/panel") ? (firstSub.url.slice(6) || "/") : firstSub.url;
      }
    }
  } catch { /* ignore */ }
  return "/home";
}

export default function Login() {
  const handed = useLocation().state;               // T2399: set by InvitePage
  const [form, setForm]       = useState(() => ({
    username: handed?.email || "", password: "", remember: false }));
  const [error, setError]     = useState("");
  const [notice, setNotice]   = useState("");   // requires_password_reset hint
  const [loading, setLoading] = useState(false);
  const [showPw, setShowPw]   = useState(false);
  const [mode, setMode]       = useState("login");   // "login" | "forgot" (T35-S2)
  const [sent, setSent]       = useState(false);     // reset link requested
  // T33: {challenge} — password OK, code pending. T2399: an invite / reset link on
  // an account with 2FA sets the password and hands its challenge over in the
  // router state, so the code step opens straight away.
  const [twofa, setTwofa]     = useState(() => {
    const ch = handed?.twofaChallenge;
    return ch ? { challenge: ch } : null;
  });
  const [code, setCode]       = useState("");        // T33: TOTP / recovery code input
  const [demo, setDemo]       = useState(null);      // T2386: public demo sign-in, if this host has one
  const { setUser } = useAuth();
  const { setPreviewMode } = usePreview() ?? {};
  const navigate    = useNavigate();
  const location    = useLocation();

  const set = (field, val) => setForm(p => ({ ...p, [field]: val }));

  // T2386: the public demo prints its shared sign-in here; every other host answers
  // {demo:false} and nothing is shown.
  useEffect(() => {
    let alive = true;
    getDemoLogin().then(d => { if (alive && d?.demo) setDemo(d); });
    return () => { alive = false; };
  }, []);
  const useDemo = () => setForm(p => ({ ...p, username: demo.login, password: demo.password }));

  // Shared tail of a successful sign-in — the cookie is already set (by /login
  // or by /login/2fa; both mint the identical session).
  const finishLogin = async () => {
    const user   = await getMe();
    // Establish the documented "fresh entry = LIVE" default for this new
    // session, mirroring AuthContext.refreshUser. A prior session that ended
    // via a 401 (expired/revoked cookie) rather than an explicit logout leaves
    // stale interface-mode markers in sessionStorage (notably _preview='0' =
    // Designer); logout() is the ONLY caller of clearInterfaceMode, so without
    // this an owner/designer would land back in Designer (editMode + Publish
    // on) on the next sign-in. setPreviewMode(true) also resets the
    // PreviewContext React state, which an in-SPA login (no reload) leaves
    // stale on its own.
    clearInterfaceMode();
    setRolesConfig(user?.roles_config);
    syncInterfaceMode(user);
    setPreviewMode?.(true);
    setUser(user);
    // T851 + T1957: ?next= carries the URL the user asked for before signing in
    // (a require-login public form, or any panel page/record behind Protected).
    // safeNext() accepts only a same-origin in-router path (no open redirect);
    // anything else falls back to the usual first page.
    const target = safeNext(new URLSearchParams(location.search).get("next"))
      ?? await resolveFirstPage();
    navigate(target, { replace: true });
  };

  const submit = async e => {
    e.preventDefault();
    setLoading(true);
    setError("");
    setNotice("");
    try {
      const res = await loginUser(form.username, form.password, form.remember);
      if (res?.requires_password_reset) {
        setNotice("Your account needs a new password. Use the link we e-mailed you, or request a new one below.");
      } else if (res?.requires_2fa && res?.challenge) {
        // T33: swap the password form for the one-time-code step. The challenge
        // is single-use and lives 5 minutes server-side.
        setCode("");
        setTwofa({ challenge: res.challenge });
      } else if (res?.ok) {
        await finishLogin();
      } else {
        setError(res?.error || "Login failed");
      }
    } catch {
      setError("Server error — try again");
    } finally {
      setLoading(false);
    }
  };

  // T33: second step — exchange challenge + code for the session.
  const submit2fa = async e => {
    e.preventDefault();
    setLoading(true);
    setError("");
    try {
      const res = await login2fa(twofa?.challenge, code);
      if (res?.ok) {
        await finishLogin();
        return;
      }
      if (res?.status === 401) {
        // Challenge expired or burned (too many attempts) — back to square one.
        setTwofa(null);
        setCode("");
        setForm(p => ({ ...p, password: "" }));
        setError(res?.error || "This sign-in attempt has expired — start again");
      } else {
        setError(res?.error || "Invalid code");
        setCode("");
      }
    } catch {
      setError("Server error — try again");
    } finally {
      setLoading(false);
    }
  };

  const back2fa = () => {
    setTwofa(null);
    setCode("");
    setError("");
  };

  // T35-S2: request a one-time reset link. The server answers {ok:true} whatever
  // happens (no user enumeration), so the confirmation is deliberately neutral.
  const submitForgot = async e => {
    e.preventDefault();
    setLoading(true);
    setError("");
    try {
      const r = await requestPasswordReset(form.username);
      // T2357: a self-hosted installation without mail says so, the same to everybody.
      setSent(r?.mail === false ? "no-mail" : true);
    } catch {
      setError("Server error — try again");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-surface-2 flex flex-col items-center justify-center p-4">
      <div className="bg-surface rounded-2xl shadow-sm border border-line w-full max-w-sm p-8">

        <div className="text-center mb-8">
          <div className="mb-5 flex justify-center">
            <BrandLogo />
          </div>
          <p className="text-sm text-fg-muted mt-1">
            {mode === "forgot" ? "Reset your password"
              : twofa ? "Two-factor authentication"
              : "Sign in to your account"}
          </p>
        </div>

        {mode === "forgot" ? (
          <form onSubmit={submitForgot} className="space-y-3">
            {sent ? (
              <p className="text-sm rounded-lg px-3 py-2"
                 style={{ color: '#065f46', background: '#ecfdf5', border: '1px solid #a7f3d0' }}>
                {sent === "no-mail"
                  ? "E-mail is not set up in this installation. Ask the workspace owner for a new link: they make one in Workspace, Users."
                  : "If that address belongs to an account here, a reset link is on its way. The link is valid for 72 hours."}
              </p>
            ) : (
              <>
                <p className="text-sm text-fg-muted">
                  Enter your e-mail and we'll send you a link to choose a new password.
                </p>
                <input
                  type="email"
                  placeholder="Email"
                  value={form.username}
                  onChange={e => set("username", e.target.value)}
                  className={inputCls}
                  required autoFocus autoComplete="username"
                />
                {error && (
                  <p className="text-sm text-red-500 bg-danger-bg rounded-lg px-3 py-2">{error}</p>
                )}
                <button type="submit" disabled={loading}
                  className="w-full text-accent-fg rounded-xl py-3 text-sm font-semibold hover:opacity-90 disabled:opacity-50 transition-opacity mt-2"
                  style={{ background: ACCENT }}>
                  {loading ? "Sending…" : "Send reset link"}
                </button>
              </>
            )}
            <button type="button"
              onClick={() => { setMode("login"); setSent(false); setError(""); setNotice(""); }}
              className="w-full text-sm text-fg-muted hover:text-fg py-1">
              Back to sign in
            </button>
          </form>
        ) : twofa ? (
        <form onSubmit={submit2fa} className="space-y-3">
          <p className="text-sm text-fg-muted">
            Enter the 6-digit code from your authenticator app, or one of your
            recovery codes.
          </p>
          <input
            type="text"
            inputMode="numeric"
            placeholder="6-digit code"
            value={code}
            onChange={e => setCode(e.target.value)}
            className={inputCls + " text-center tracking-widest font-mono"}
            required autoFocus autoComplete="one-time-code"
          />

          {error && (
            <p className="text-sm text-red-500 bg-danger-bg rounded-lg px-3 py-2">{error}</p>
          )}

          <button type="submit" disabled={loading}
            className="w-full text-accent-fg rounded-xl py-3 text-sm font-semibold hover:opacity-90 disabled:opacity-50 transition-opacity mt-2"
            style={{ background: ACCENT }}>
            {loading ? "Verifying…" : "Verify"}
          </button>

          <button type="button" onClick={back2fa}
            className="w-full text-sm text-fg-muted hover:text-fg py-1">
            Back to sign in
          </button>
        </form>
        ) : (
        <form onSubmit={submit} className="space-y-3">
          {demo && (
            <div data-demo-login className="text-sm rounded-xl px-4 py-3 border border-line bg-accent-bg text-fg-2 space-y-1">
              <div className="font-semibold text-fg">Public demo - data resets every night</div>
              <div>Email: <span className="font-mono select-all">{demo.login}</span></div>
              <div>Password: <span className="font-mono select-all">{demo.password}</span></div>
              <button type="button" onClick={useDemo}
                className="text-accent hover:underline font-medium">Fill in the demo sign-in</button>
            </div>
          )}
          <input
            type="text"
            placeholder="Email or username"
            value={form.username}
            onChange={e => set("username", e.target.value)}
            className={inputCls}
            required autoFocus autoComplete="username"
          />
          <div className="relative">
            <input
              type={showPw ? "text" : "password"}
              placeholder="Password"
              value={form.password}
              onChange={e => set("password", e.target.value)}
              className={inputCls + " pr-11"}
              required autoComplete="current-password"
            />
            <button type="button" onClick={() => setShowPw(v => !v)} tabIndex={-1}
              className="absolute right-3 top-1/2 -translate-y-1/2 text-fg-muted hover:text-fg">
              {showPw ? <EyeOff size={16} /> : <Eye size={16} />}
            </button>
          </div>

          <label className="flex items-center gap-2.5 text-sm text-fg cursor-pointer">
            <input type="checkbox" checked={form.remember}
              onChange={e => set("remember", e.target.checked)} className="accent-edablo" />
            Remember me (30 days)
          </label>

          {notice && (
            <p className="text-sm rounded-lg px-3 py-2"
               style={{ color: '#92400e', background: '#fffbeb', border: '1px solid #fde68a' }}>
              {notice}
            </p>
          )}
          {error && (
            <p className="text-sm text-red-500 bg-danger-bg rounded-lg px-3 py-2">{error}</p>
          )}

          <button type="submit" disabled={loading}
            className="w-full text-accent-fg rounded-xl py-3 text-sm font-semibold hover:opacity-90 disabled:opacity-50 transition-opacity mt-2"
            style={{ background: ACCENT }}>
            {loading ? "Signing in…" : "Sign in"}
          </button>

          <button type="button"
            onClick={() => { setMode("forgot"); setError(""); setNotice(""); }}
            className="w-full text-sm text-fg-muted hover:text-fg py-1">
            Forgot password?
          </button>
        </form>
        )}
      </div>
      <Attribution className="mt-4 text-center" />
    </div>
  );
}
