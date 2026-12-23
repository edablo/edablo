// SPDX-License-Identifier: AGPL-3.0-or-later
// pages/InvitePage.jsx — public "set your password" page reached via an invite link.
// URL: /panel/invite/:token. Validates the token, shows the bound email (read-only),
// lets the user set a password, then signs them in and drops them into the panel.

import { useState, useEffect } from "react";
import { useParams, useNavigate } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { ACCENT } from "../constants";
import { Eye, EyeOff, KeyRound, AlertTriangle, Check } from "lucide-react";
import { getInvite, acceptInvite, getMe } from "../api/auth";
import { getMenu } from "../api/system";
import { useAuth } from "../context/AuthContext";
import BrandLogo from "../components/BrandLogo";

const inputCls = `w-full border border-line bg-surface text-fg rounded-xl px-4 py-3 text-sm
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

export default function InvitePage() {
  const { token } = useParams();
  const navigate  = useNavigate();
  const { setUser } = useAuth();

  const [phase, setPhase] = useState("loading");   // loading | ready | invalid | tooMany | unavailable
  const [email, setEmail] = useState("");
  const [returning, setReturning] = useState(false);   // T2559: password reset, not an invite
  // T2559: every state of this page follows the chosen or the browser's language.
  const { t } = useTranslation("common");
  const [pw1, setPw1]     = useState("");
  const [pw2, setPw2]     = useState("");
  const [show1, setShow1] = useState(false);
  const [show2, setShow2] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy]   = useState(false);

  useEffect(() => {
    let alive = true;
    getInvite(token)
      .then(d => { if (alive) { setEmail(d.email || ""); setReturning(!!d.returning); setPhase("ready"); } })
      .catch(err => {
        if (!alive) return;
        // Only a 404 says anything about the link itself.
        setPhase(err?.status === 404 ? "invalid" : err?.status === 429 ? "tooMany" : "unavailable");
      });
    return () => { alive = false; };
  }, [token]);

  const submit = async e => {
    e.preventDefault();
    setError("");
    if (pw1.length < 8) return setError(t("setPassword.tooShort"));
    if (pw1 !== pw2)    return setError(t("setPassword.mismatch"));
    setBusy(true);
    try {
      const res = await acceptInvite(token, pw1);
      if (res?.requires_2fa && res?.challenge) {
        // T2399: the password is set, but the account has two-factor sign-in, so
        // the session waits for the code -- the sign-in page's code step.
        navigate("/login", { replace: true,
                             state: { twofaChallenge: res.challenge, email: res.email || email } });
        return;
      }
      const user   = await getMe();
      setUser(user);
      const target = await resolveFirstPage();
      navigate(target, { replace: true });
    } catch (err) {
      // The server's sentences are English, so the status picks our own.
      if (err?.status === 404) return setPhase("invalid");     // used or replaced meanwhile
      setError(t(err?.status === 403 ? "setPassword.inactive"
                 : err?.status === 429 ? "setPassword.tooMany" : "setPassword.failed"));
      setBusy(false);
    }
  };

  return (
    <div className="min-h-screen bg-surface-2 flex items-center justify-center p-4">
      <div className="bg-surface rounded-2xl shadow-sm border border-line w-full max-w-sm p-8">

        {phase === "loading" && (
          <p className="text-sm text-fg-muted text-center py-8">{t("setPassword.checking")}</p>
        )}

        {(phase === "invalid" || phase === "tooMany" || phase === "unavailable") && (
          <div className="text-center py-4">
            <div className="w-12 h-12 rounded-full flex items-center justify-center mx-auto mb-3"
                 style={{ background: '#fef2f2', border: '1.5px solid #fecaca' }}>
              <AlertTriangle size={22} className="text-red-500" />
            </div>
            <h1 className="text-lg font-semibold text-fg">
              {t(phase === "invalid" ? "setPassword.invalidTitle" : "setPassword.loadFailedTitle")}
            </h1>
            <p className="text-sm text-fg-muted mt-1">
              {t(phase === "invalid" ? "setPassword.invalidBody"
                 : phase === "tooMany" ? "setPassword.tooMany" : "setPassword.failed")}
            </p>
            <button onClick={() => navigate("/login", { replace: true })}
              className="mt-5 w-full text-accent-fg rounded-xl py-3 text-sm font-semibold hover:opacity-90 transition-opacity"
              style={{ background: ACCENT }}>
              {t("setPassword.backToSignIn")}
            </button>
          </div>
        )}

        {phase === "ready" && (<>
          <div className="text-center mb-6">
            <div className="mb-4 flex justify-center">
              <BrandLogo />
            </div>
            <div className="w-11 h-11 rounded-full flex items-center justify-center mx-auto mb-3"
                 style={{ background: '#fff7ed', border: '1.5px solid #fed7aa' }}>
              <KeyRound size={20} style={{ color: ACCENT }} />
            </div>
            <h1 className="text-lg font-semibold text-fg">{t(returning ? "setPassword.resetTitle" : "setPassword.inviteTitle")}</h1>
            <p className="text-sm text-fg-muted mt-1">{t(returning ? "setPassword.resetIntro" : "setPassword.inviteIntro")}</p>
            {/* T1752 S6: the page asked for a password without ever saying what
                the account is for. Someone who has never heard of edablo reads an
                unexplained "set your password" screen as a reason to close the
                tab, so one sentence names the thing and the next screen. */}
            {!returning && (
              <p className="text-xs text-fg-faint mt-2">{t("setPassword.about")}</p>
            )}
          </div>

          <form onSubmit={submit} className="space-y-3">
            <div>
              <span className="block text-xs font-medium text-fg-muted mb-1">{t("setPassword.email")}</span>
              <input type="email" value={email} readOnly disabled
                className={inputCls + " opacity-70 cursor-not-allowed"} />
            </div>

            <div className="relative">
              <input type={show1 ? "text" : "password"} placeholder={t("setPassword.newPassword")}
                value={pw1} onChange={e => setPw1(e.target.value)} className={inputCls + " pr-11"}
                autoFocus required autoComplete="new-password" />
              <button type="button" onClick={() => setShow1(v => !v)} tabIndex={-1}
                className="absolute right-3 top-1/2 -translate-y-1/2 text-fg-muted hover:text-fg">
                {show1 ? <EyeOff size={16} /> : <Eye size={16} />}
              </button>
            </div>

            <div className="relative">
              <input type={show2 ? "text" : "password"} placeholder={t("setPassword.confirmPassword")}
                value={pw2} onChange={e => setPw2(e.target.value)} className={inputCls + " pr-11"}
                required autoComplete="new-password" />
              <button type="button" onClick={() => setShow2(v => !v)} tabIndex={-1}
                className="absolute right-3 top-1/2 -translate-y-1/2 text-fg-muted hover:text-fg">
                {show2 ? <EyeOff size={16} /> : <Eye size={16} />}
              </button>
            </div>

            {pw1.length > 0 && pw1.length < 8 && (
              <p className="text-xs text-amber-600">
                {t("setPassword.needed", { count: 8 - pw1.length })}
              </p>
            )}
            {pw1.length >= 8 && pw2.length > 0 && pw1 !== pw2 && (
              <p className="text-xs text-red-500">{t("setPassword.mismatch")}</p>
            )}
            {pw1.length >= 8 && pw2 === pw1 && (
              <p className="text-xs flex items-center gap-1" style={{ color: '#16a34a' }}><Check size={14} strokeWidth={2.5} /> {t("setPassword.match")}</p>
            )}

            {error && (
              <p className="text-sm text-red-500 bg-danger-bg rounded-lg px-3 py-2">{error}</p>
            )}

            <button type="submit" disabled={busy}
              className="w-full text-accent-fg rounded-xl py-3 text-sm font-semibold hover:opacity-90 disabled:opacity-50 transition-opacity mt-2"
              style={{ background: ACCENT }}>
              {t(busy ? (returning ? "setPassword.saving" : "setPassword.activating") : "setPassword.submit")}
            </button>
          </form>
        </>)}
      </div>
    </div>
  );
}
