// SPDX-License-Identifier: AGPL-3.0-or-later
// components/AccountTab.jsx — self-service account screen, shared by every role.
// Three zones:
//   1. Read-only profile (display name / email / tenant) from /me, plus the
//      self-service avatar (T1348: POST/DELETE /api/auth/avatar had no caller
//      in the UI since it was written; only the owner's user editor could set a
//      photo). Same limits as that editor: 2 MB, png/jpg/webp/gif.
//   2. Change password — a thin UI over the existing
//      PATCH /api/provision/password { old_password, new_password } endpoint.
//   3. Two-factor authentication (T33) — enroll (QR + confirm code + one-time
//      recovery codes) / disable, over /api/auth/2fa/*. Hidden entirely for
//      accounts the server reports as unsupported (503: legacy/config users
//      without a per-tenant row).
// i18n: all strings via t('account.*') from the 'settings' namespace (T34).
import { freshFileUrl } from '../state/fileLinks';   // T2615
import { useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { KeyRound, Check, Copy, Loader2, ShieldCheck, ShieldOff, Trash2, ImageUp, LogOut } from 'lucide-react';
import { apiPatch, apiPost } from '../api/client';
import { twofaStatus, twofaSetup, twofaEnable, twofaDisable, uploadAvatar, deleteAvatar } from '../api/auth';
import { useAuth } from '../context/AuthContext';
const WHITE = '#fff'; // edablo-lint-allow-literal (white on accent/danger buttons; QR quiet zone)
// T1802: te dwa kolory stały w tym pliku ELEVEN razy jako literały (zielony sukces,
// czerwony błąd) -- semantyka statusu, nie paleta interfejsu, więc nie mają aliasu ink.
// Nazwane raz, zamiast dopisywać kolejny wyjątek do baseline'u przy każdej nowej sekcji.
const OK_TEXT  = '#16a34a'; // edablo-lint-allow-literal (zielen potwierdzenia, ta sama w calym pliku)
const ERR_TEXT = '#dc2626'; // edablo-lint-allow-literal (czerwien bledu, ta sama w calym pliku)
const ERR_DIM  = '#dc262655'; // edablo-lint-allow-literal (ERR_TEXT z alfa 55 -- przycisk nieaktywny)

// T2679: tokens are not sessions; say so when the account has some.
function withTokensNote(t, message, answer) {
  if (answer?.api_tokens_revoke_failed) return `${message} ${t('account.tokensRevokeFailed')}`;
  if (answer?.api_tokens_revoked !== undefined) return `${message} ${t('account.tokensRevoked', { count: answer.api_tokens_revoked })}`;
  return answer?.api_tokens ? `${message} ${t('account.tokensStay', { count: answer.api_tokens })}` : message;
}

function Title({ P, children }) {
  return (
    <p className="text-2xs uppercase tracking-wide font-semibold mb-3 opacity-50" style={{ color: P.text }}>
      {children}
    </p>
  );
}

function InfoRow({ P, label, value }) {
  return (
    <div className="flex items-center justify-between py-1.5">
      <span className="text-xs opacity-60" style={{ color: P.text }}>{label}</span>
      <span className="text-xs font-medium" style={{ color: P.text }}>{value || '—'}</span>
    </div>
  );
}

function Field({ P, label, value, onChange, onEnter }) {
  return (
    <label className="block">
      <span className="text-xs opacity-60 mb-1 block" style={{ color: P.text }}>{label}</span>
      <input
        type="password"
        autoComplete="off"
        value={value}
        onChange={e => onChange(e.target.value)}
        onKeyDown={e => { if (e.key === 'Enter') onEnter?.(); }}
        className="w-full text-xs rounded-lg px-2.5 py-1.5 outline-none"
        style={{ border: `1px solid ${P.border}`, color: P.text, background: 'transparent' }}
        onFocus={e => { e.currentTarget.style.borderColor = P.active; }}
        onBlur={e => { e.currentTarget.style.borderColor = P.border; }}
      />
    </label>
  );
}

// T33: one-time-code input (TOTP / recovery) — visible text, mono, Enter submits.
function CodeField({ P, label, value, onChange, onEnter }) {
  return (
    <label className="block">
      <span className="text-xs opacity-60 mb-1 block" style={{ color: P.text }}>{label}</span>
      <input
        type="text"
        inputMode="numeric"
        autoComplete="one-time-code"
        value={value}
        onChange={e => onChange(e.target.value)}
        onKeyDown={e => { if (e.key === 'Enter') onEnter?.(); }}
        className="w-full text-xs rounded-lg px-2.5 py-1.5 outline-none font-mono tracking-widest"
        style={{ border: `1px solid ${P.border}`, color: P.text, background: 'transparent' }}
        onFocus={e => { e.currentTarget.style.borderColor = P.active; }}
        onBlur={e => { e.currentTarget.style.borderColor = P.border; }}
      />
    </label>
  );
}

const AVATAR_TYPES = ['image/png', 'image/jpeg', 'image/webp', 'image/gif'];
const AVATAR_MAX = 2 * 1024 * 1024;

// T1348: the photo row of the profile. The topbar and every avatar chip read
// /me, so a successful upload/removal refreshes the session user instead of
// patching local state -- one source, no stale initials.
// T1802: sekcja drugiej skladowej, wyjeta z AccountTab. Szew jest CZYSTY -- zmierzone
// przed cieciem: KAZDE odwolanie do `tfa*` poza blokiem JSX siedzialo w handlerze 2FA
// (startTfaSetup / confirmTfaEnable / submitTfaDisable / copyCodes), a `ghostBtn` byl
// uzywany wylacznie w tym bloku. Nic spoza sekcji jej nie czyta, wiec przenosi sie
// w calosci: stan, efekt ladujacy status, handlery i JSX.
// ⚠ Opis T1802 mowil o „trzech wyciekach `tfa` poza blok" -- to byl ARTEFAKT POMIARU:
// grep po zakresie linii 300-400 przy numeracji, w ktorej blok zaczynal sie nizej.
// Wyciekow nie bylo; sprostowane w tickecie.
// T2365: also rendered by TwoFactorGate (a company that requires 2FA);
// `onChanged` tells the host that the account's 2FA state is settled.
export function TwoFactorSection({ P, t, onChanged }) {
  const [tfa, setTfa]           = useState(null);   // {enabled, recovery_left} | null (loading)
  const [tfaAvail, setTfaAvail] = useState(true);   // false => section hidden (503 for this account)
  const [tfaView, setTfaView]   = useState('idle'); // idle | password | setup | recovery | disable
  const [tfaSetupData, setTfaSetupData] = useState(null); // {secret, otpauth_uri, qr_svg}
  const [tfaCode, setTfaCode]   = useState('');
  const [tfaPw, setTfaPw]       = useState('');     // T2679: asked before a secret is issued
  const [tfaCodes, setTfaCodes] = useState(null);   // recovery plaintexts, shown once after enable
  const [tfaBusy, setTfaBusy]   = useState(false);
  const [tfaErr, setTfaErr]     = useState('');
  const [tfaOk, setTfaOk]       = useState('');
  const [copied, setCopied]     = useState(false);

  useEffect(() => {
    let alive = true;
    twofaStatus()
      .then(d => { if (alive) setTfa(d); })
      .catch(() => { if (alive) setTfaAvail(false); });
    return () => { alive = false; };
  }, []);

  const startTfaSetup = async () => {
    if (tfaBusy || !tfaPw) return;
    setTfaErr(''); setTfaOk(''); setTfaBusy(true);
    try {
      const d = await twofaSetup(tfaPw);
      setTfaPw('');
      setTfaSetupData(d);
      setTfaCode('');
      setTfaView('setup');
    } catch (e) {
      setTfaErr(e?.status === 403 ? t('account.errWrongPassword') : (e?.message || t('account.twofaErrServer')));
    } finally {
      setTfaBusy(false);
    }
  };

  const cancelTfaSetup = () => {
    setTfaView('idle'); setTfaSetupData(null); setTfaCode(''); setTfaErr('');
    twofaDisable('').catch(() => {});   // best-effort: clears the dangling PENDING row
  };

  const confirmTfaEnable = async () => {
    if (tfaBusy || !tfaCode) return;
    setTfaErr(''); setTfaBusy(true);
    try {
      const d = await twofaEnable(tfaCode);
      const codes = d?.recovery_codes || [];
      setTfaCodes(codes);
      setTfa({ enabled: true, recovery_left: codes.length });
      window.dispatchEvent(new Event('edablo:own-2fa'));   // T2517: Workspace > Users asks again
      setTfaCode('');
      setTfaView('recovery');
    } catch (e) {
      setTfaErr(e?.status === 400 ? t('account.twofaErrCode') : (e?.message || t('account.twofaErrServer')));
    } finally {
      setTfaBusy(false);
    }
  };

  const finishTfaRecovery = () => {
    setTfaView('idle'); setTfaCodes(null); setTfaSetupData(null);
    setTfaOk(t('account.twofaEnabled'));
    onChanged?.();
  };

  const submitTfaDisable = async () => {
    if (tfaBusy || !tfaCode) return;
    setTfaErr(''); setTfaBusy(true);
    try {
      await twofaDisable(tfaCode);
      setTfa({ enabled: false, recovery_left: 0 });
      window.dispatchEvent(new Event('edablo:own-2fa'));
      setTfaView('idle'); setTfaCode('');
      setTfaOk(t('account.twofaDisabled'));
      onChanged?.();
    } catch (e) {
      setTfaErr(e?.status === 400 ? t('account.twofaErrCode') : (e?.message || t('account.twofaErrServer')));
    } finally {
      setTfaBusy(false);
    }
  };

  const copyCodes = async () => {
    try {
      await navigator.clipboard.writeText((tfaCodes || []).join('\n'));
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch { /* clipboard unavailable — codes stay selectable */ }
  };

  const ghostBtn = {
    className: 'flex items-center gap-1.5 px-3 py-1.5 text-xs rounded-lg border transition-colors',
    style: { borderColor: P.border, color: P.text, background: 'transparent', cursor: 'pointer' },
    onMouseEnter: e => { e.currentTarget.style.background = P.hover; },
    onMouseLeave: e => { e.currentTarget.style.background = 'transparent'; },
  };

  return (
    <>
        {tfaAvail && (
          <div style={{ marginTop: 24, paddingTop: 20, borderTop: `1px solid ${P.border}` }}>
            <Title P={P}>{t('account.twofa')}</Title>

            {tfaView === 'idle' && (
              <div className="flex flex-col gap-2 items-start">
                {tfa?.enabled ? (
                  <>
                    <p className="text-xs flex items-center gap-1.5" style={{ color: OK_TEXT }}>
                      <ShieldCheck size={14} /> {t('account.twofaOn')}
                      <span className="opacity-50" style={{ color: P.text }}>
                        · {t('account.twofaCodesLeft', { count: tfa?.recovery_left ?? 0 })}
                      </span>
                    </p>
                    <button onClick={() => { setTfaErr(''); setTfaOk(''); setTfaCode(''); setTfaView('disable'); }} {...ghostBtn}>
                      <ShieldOff size={14} /> {t('account.twofaDisable')}
                    </button>
                  </>
                ) : tfa ? (
                  <>
                    <p className="text-xs opacity-60" style={{ color: P.text, maxWidth: 320 }}>
                      {t('account.twofaDesc')}
                    </p>
                    <button onClick={() => { setTfaErr(''); setTfaOk(''); setTfaPw(''); setTfaView('password'); }} {...ghostBtn}>
                      <ShieldCheck size={14} />
                      {t('account.twofaEnable')}
                    </button>
                  </>
                ) : null}
                {tfaOk && (
                  <p className="text-xs flex items-center gap-1.5" style={{ color: OK_TEXT }}>
                    <Check size={14} /> {tfaOk}
                  </p>
                )}
                {tfaErr && <p className="text-xs" style={{ color: ERR_TEXT }}>{tfaErr}</p>}
              </div>
            )}

            {tfaView === 'password' && (
              <div className="flex flex-col gap-3" style={{ maxWidth: 320 }}>
                <p className="text-xs opacity-60" style={{ color: P.text }}>
                  {t('account.twofaPasswordPrompt')}
                </p>
                <Field P={P} label={t('account.currentPassword')} value={tfaPw}
                  onChange={v => { setTfaPw(v); setTfaErr(''); }} onEnter={startTfaSetup} />

                {tfaErr && <p className="text-xs" style={{ color: ERR_TEXT }}>{tfaErr}</p>}

                <div className="flex items-center gap-2">
                  <button onClick={startTfaSetup} disabled={!tfaPw || tfaBusy} {...ghostBtn}>
                    {tfaBusy ? <Loader2 size={14} className="animate-spin" /> : <ShieldCheck size={14} />}
                    {t('account.twofaContinue')}
                  </button>
                  <button
                    onClick={() => { setTfaView('idle'); setTfaPw(''); setTfaErr(''); }}
                    disabled={tfaBusy}
                    className="px-3 py-1.5 text-xs rounded-lg transition-colors"
                    style={{ color: P.text, background: 'transparent', border: 'none', cursor: tfaBusy ? 'not-allowed' : 'pointer' }}
                  >
                    {t('account.cancel')}
                  </button>
                </div>
              </div>
            )}

            {tfaView === 'setup' && tfaSetupData && (
              <div className="flex flex-col gap-3" style={{ maxWidth: 320 }}>
                <p className="text-xs opacity-60" style={{ color: P.text }}>
                  {t('account.twofaScan')}
                </p>
                <img src={tfaSetupData.qr_svg} alt="TOTP QR code" width={168} height={168}
                     style={{ borderRadius: 'calc(12px * var(--radius-factor, 1))', border: `1px solid ${P.border}`, background: WHITE, padding: 6 }} />
                <p className="text-2xs opacity-40 break-all" style={{ color: P.text }}>
                  {t('account.twofaManual')}{' '}
                  <span className="font-mono select-all">{tfaSetupData.secret}</span>
                </p>
                <CodeField P={P} label={t('account.twofaCode')} value={tfaCode}
                  onChange={v => { setTfaCode(v); setTfaErr(''); }} onEnter={confirmTfaEnable} />

                {tfaErr && <p className="text-xs" style={{ color: ERR_TEXT }}>{tfaErr}</p>}

                <div className="flex items-center gap-2">
                  <button
                    onClick={confirmTfaEnable}
                    disabled={!tfaCode || tfaBusy}
                    className="flex items-center gap-1.5 px-3 py-1.5 text-xs rounded-lg transition-colors"
                    style={{
                      background: (tfaCode && !tfaBusy) ? P.active : `${P.active}55`,
                      color: WHITE,
                      cursor: (tfaCode && !tfaBusy) ? 'pointer' : 'not-allowed',
                      border: 'none',
                    }}
                  >
                    {tfaBusy ? <Loader2 size={14} className="animate-spin" /> : <ShieldCheck size={14} />}
                    {t('account.twofaConfirm')}
                  </button>
                  <button
                    onClick={cancelTfaSetup}
                    disabled={tfaBusy}
                    className="px-3 py-1.5 text-xs rounded-lg transition-colors"
                    style={{ color: P.text, background: 'transparent', border: 'none', cursor: tfaBusy ? 'not-allowed' : 'pointer' }}
                  >
                    {t('account.cancel')}
                  </button>
                </div>
              </div>
            )}

            {tfaView === 'recovery' && (
              <div className="flex flex-col gap-3" style={{ maxWidth: 320 }}>
                <p className="text-xs font-medium" style={{ color: P.text }}>
                  {t('account.twofaCodesTitle')}
                </p>
                <p className="text-xs opacity-60" style={{ color: P.text }}>
                  {t('account.twofaCodesDesc')}
                </p>
                <div className="grid grid-cols-2 gap-x-4 gap-y-1 font-mono text-xs rounded-lg px-3 py-2.5"
                     style={{ border: `1px solid ${P.border}`, color: P.text }}>
                  {(tfaCodes || []).map(c => <span key={c} className="select-all">{c}</span>)}
                </div>
                <div className="flex items-center gap-2">
                  <button onClick={copyCodes} {...ghostBtn}>
                    {copied ? <Check size={14} /> : <Copy size={14} />}
                    {copied ? t('account.twofaCopied') : t('account.twofaCopy')}
                  </button>
                  <button
                    onClick={finishTfaRecovery}
                    className="flex items-center gap-1.5 px-3 py-1.5 text-xs rounded-lg transition-colors"
                    style={{ background: P.active, color: WHITE, cursor: 'pointer', border: 'none' }}
                  >
                    <Check size={14} /> {t('account.twofaSaved')}
                  </button>
                </div>
              </div>
            )}

            {tfaView === 'disable' && (
              <div className="flex flex-col gap-3" style={{ maxWidth: 320 }}>
                <p className="text-xs opacity-60" style={{ color: P.text }}>
                  {t('account.twofaDisablePrompt')}
                </p>
                <CodeField P={P} label={t('account.twofaCode')} value={tfaCode}
                  onChange={v => { setTfaCode(v); setTfaErr(''); }} onEnter={submitTfaDisable} />

                {tfaErr && <p className="text-xs" style={{ color: ERR_TEXT }}>{tfaErr}</p>}

                <div className="flex items-center gap-2">
                  <button
                    onClick={submitTfaDisable}
                    disabled={!tfaCode || tfaBusy}
                    className="flex items-center gap-1.5 px-3 py-1.5 text-xs rounded-lg transition-colors"
                    style={{
                      background: (tfaCode && !tfaBusy) ? ERR_TEXT : ERR_DIM,
                      color: WHITE,
                      cursor: (tfaCode && !tfaBusy) ? 'pointer' : 'not-allowed',
                      border: 'none',
                    }}
                  >
                    {tfaBusy ? <Loader2 size={14} className="animate-spin" /> : <ShieldOff size={14} />}
                    {t('account.twofaDisable')}
                  </button>
                  <button
                    onClick={() => { setTfaView('idle'); setTfaCode(''); setTfaErr(''); }}
                    disabled={tfaBusy}
                    className="px-3 py-1.5 text-xs rounded-lg transition-colors"
                    style={{ color: P.text, background: 'transparent', border: 'none', cursor: tfaBusy ? 'not-allowed' : 'pointer' }}
                  >
                    {t('account.cancel')}
                  </button>
                </div>
              </div>
            )}
          </div>
        )}
    </>
  );
}

// T1802 (audyt P-03). Widoczne dla KAZDEJ roli, nie tylko wlasciciela: to jest reakcja na
// „chyba zostawilem sie zalogowanego na cudzym laptopie", a takiej reakcji nie warunkuje sie
// rola. Do 2026-09-20 nie bylo jej wcale -- `logout` konczyl jedna sesje, zmiana hasla zadnej,
// wiec jedyna droga byla prosba do wlasciciela o dezaktywacje i ponowne wlaczenie konta.
// Pomiar z tego dnia: 1761 waznych sesji na 10 loginow, max 829 na jeden, ttl 30 dni.
function RevokeTokensTick({ P, t, checked, onChange }) {
  return (
    <label className="flex items-center gap-2 text-xs cursor-pointer" style={{ color: P.text }}>
      <input type="checkbox" className="accent-[var(--accent)]" checked={checked} onChange={e => onChange(e.target.checked)} />
      {t('account.revokeTokens')}
    </label>
  );
}

function SignOutEverywhereRow({ P, t }) {
  const [revokeTokens, setRevokeTokens] = useState(false);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState('');
  const [err, setErr] = useState('');

  const run = async () => {
    setBusy(true); setMsg(''); setErr('');
    try {
      const r = await apiPost('/api/auth/logout-everywhere', { revoke_tokens: revokeTokens });
      const n = Number(r?.sessions_revoked || 0);
      const done = n > 0 ? t('account.logoutEverywhereOk', { count: n })
                         : t('account.logoutEverywhereNone');
      setMsg(withTokensNote(t, done, r));
      setRevokeTokens(false);
    } catch (e) {
      setErr(e?.message || String(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex flex-col gap-2" style={{ maxWidth: 420 }}>
      <Title P={P}>{t('account.logoutEverywhere')}</Title>
      <p className="text-xs opacity-60" style={{ color: P.text }}>
        {t('account.logoutEverywhereDesc')}
      </p>
      <RevokeTokensTick P={P} t={t} checked={revokeTokens} onChange={setRevokeTokens} />
      <button
        onClick={run}
        disabled={busy}
        className="flex items-center gap-1.5 px-3 py-1.5 text-xs rounded-lg border transition-colors self-start"
        style={{ borderColor: P.border, color: P.text, background: 'transparent',
                 cursor: busy ? 'not-allowed' : 'pointer' }}
      >
        {busy ? <Loader2 size={14} className="animate-spin" /> : <LogOut size={14} />}
        {t('account.logoutEverywhere')}
      </button>
      {msg && (
        <p className="text-xs flex items-center gap-1.5" style={{ color: OK_TEXT }}>
          <Check size={14} /> {msg}
        </p>
      )}
      {err && <p className="text-xs" style={{ color: ERR_TEXT }}>{err}</p>}
    </div>
  );
}


function AvatarRow({ P, user, t, onChanged }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr]   = useState('');
  const inputRef = useRef(null);
  const run = async (fn) => {
    setErr(''); setBusy(true);
    try { await fn(); await onChanged?.(); }
    catch (e) { setErr(e?.message || t('account.avatarErrUpload')); }
    finally { setBusy(false); }
  };
  const pick = (e) => {
    const f = e.target.files?.[0];
    e.target.value = '';                       // re-picking the same file must fire onChange again
    if (!f) return;
    if (!AVATAR_TYPES.includes((f.type || '').toLowerCase())) { setErr(t('account.avatarErrType')); return; }
    if (f.size > AVATAR_MAX) { setErr(t('account.avatarErrSize')); return; }
    run(() => uploadAvatar(f));
  };
  const btn = {
    className: 'inline-flex items-center gap-1 px-3 h-7 text-xs font-medium rounded-lg border disabled:opacity-40 flex-shrink-0',
    style: { borderColor: P.border, color: P.text, background: 'transparent', cursor: 'pointer' },
  };
  return (
    <div className="flex items-center gap-3 py-2">
      {user?.avatarUrl
        ? <img src={freshFileUrl(user.avatarUrl)} alt="" style={{ width: 40, height: 40, borderRadius: '50%', objectFit: 'cover', flexShrink: 0 }} />
        : <div className="flex items-center justify-center text-xs font-semibold flex-shrink-0" style={{ width: 40, height: 40, borderRadius: '50%', background: P.hover, color: P.text }}>{user?.initials ?? '?'}</div>}
      <div className="flex-1 min-w-0">
        <div className="text-xs font-medium" style={{ color: P.text }}>{t('account.avatar')}</div>
        <div className="text-2xs opacity-60" style={{ color: P.text }}>{t('account.avatarHint')}</div>
        {err && <div className="text-2xs mt-0.5" style={{ color: 'var(--danger)' }}>{err}</div>}
      </div>
      <input ref={inputRef} type="file" accept={AVATAR_TYPES.join(',')} className="hidden" onChange={pick} />
      <button type="button" disabled={busy} onClick={() => inputRef.current?.click()} {...btn}>
        {busy ? <Loader2 size={14} className="animate-spin" /> : <ImageUp size={14} />} {t('account.avatarChange')}
      </button>
      {user?.avatarUrl && (
        <button type="button" disabled={busy} onClick={() => run(deleteAvatar)} {...btn} title={t('account.avatarRemove')}>
          <Trash2 size={14} />
        </button>
      )}
    </div>
  );
}

export default function AccountTab({ user, P }) {
  const { t } = useTranslation('settings');
  const { refreshUser } = useAuth();
  const [cur,  setCur]  = useState('');
  const [nw,   setNw]   = useState('');
  const [conf, setConf] = useState('');
  const [busy, setBusy] = useState(false);
  const [err,  setErr]  = useState('');
  const [okMsg, setOk]  = useState('');
  const [editing, setEditing] = useState(false);
  const [revokeTokens, setRevokeTokens] = useState(false);

  // T33: two-factor authentication state

  // Role / capability (designer/developer) intentionally NOT shown here: the
  // Account screen is identity + security only (name / email / password).
  // Permission tiers are owner-managed and already surfaced where they're
  // actionable -- UserAccountsPanel (grant/audit) + the mode pill / dev-icons --
  // so echoing them as read-only profile attributes only invited "why am I a
  // <role>?" confusion the user could do nothing about.

  const canSubmit = cur && nw && conf && !busy;


  const openForm = () => { setErr(''); setOk(''); setEditing(true); };
  const closeForm = () => {
    setEditing(false);
    setCur(''); setNw(''); setConf(''); setErr(''); setRevokeTokens(false);
  };

  const submit = async () => {
    if (busy) return;
    setErr(''); setOk('');
    if (nw.length < 8) { setErr(t('account.errMinChars')); return; }
    if (nw !== conf)   { setErr(t('account.errMismatch')); return; }
    setBusy(true);
    try {
      const r = await apiPatch('/api/provision/password', { old_password: cur, new_password: nw, revoke_tokens: revokeTokens });
      setOk(withTokensNote(t, t('account.passwordUpdated'), r));
      setCur(''); setNw(''); setConf(''); setRevokeTokens(false);
      setEditing(false);   // collapse back to the trigger; success line stays visible
    } catch (e) {
      const msg = e?.message || t('account.errUpdate');
      if (e?.status === 400 && /tenant users/i.test(msg)) {
        setErr(t('account.errManagedPassword'));
      } else if (e?.status === 403) {
        setErr(t('account.errWrongPassword'));
      } else {
        setErr(msg);
      }
    } finally {
      setBusy(false);
    }
  };

  // ── T33: 2FA handlers ───────────────────────────────────────────────────────

  return (
    <div>
      <Title P={P}>{t('account.profile')}</Title>
      <div>
        <AvatarRow P={P} user={user} t={t} onChanged={refreshUser} />
        <InfoRow P={P} label={t('account.displayName')} value={user?.name} />
        <InfoRow P={P} label={t('account.email')}       value={user?.email} />
        {user?.tenant_name && <InfoRow P={P} label={t('account.workspace')} value={user?.tenant_name} />}
      </div>
      <p className="text-2xs mt-2 opacity-40" style={{ color: P.text }}>
        {t('account.managedBy')}
      </p>

      <div style={{ marginTop: 24, paddingTop: 20, borderTop: `1px solid ${P.border}` }}>
        <Title P={P}>{t('account.password')}</Title>

        {!editing && (
          <div className="flex flex-col gap-2 items-start">
            <button
              onClick={openForm}
              className="flex items-center gap-1.5 px-3 py-1.5 text-xs rounded-lg border transition-colors"
              style={{ borderColor: P.border, color: P.text, background: 'transparent', cursor: 'pointer' }}
              onMouseEnter={e => { e.currentTarget.style.background = P.hover; }}
              onMouseLeave={e => { e.currentTarget.style.background = 'transparent'; }}
            >
              <KeyRound size={14} /> {t('account.changePassword')}
            </button>
            {okMsg && (
              <p className="text-xs flex items-center gap-1.5" style={{ color: OK_TEXT }}>
                <Check size={14} /> {okMsg}
              </p>
            )}
          </div>
        )}

        {editing && (
          <div className="flex flex-col gap-3" style={{ maxWidth: 320 }}>
            <Field P={P} label={t('account.currentPassword')} value={cur}  onChange={v => { setCur(v); setErr(''); setOk(''); }} onEnter={submit} />
            <Field P={P} label={t('account.newPassword')}     value={nw}   onChange={v => { setNw(v);  setErr(''); setOk(''); }} onEnter={submit} />
            <Field P={P} label={t('account.confirmPassword')} value={conf} onChange={v => { setConf(v); setErr(''); setOk(''); }} onEnter={submit} />
            <RevokeTokensTick P={P} t={t} checked={revokeTokens} onChange={setRevokeTokens} />

            {err && <p className="text-xs" style={{ color: ERR_TEXT }}>{err}</p>}

            <div className="flex items-center gap-2">
              <button
                onClick={submit}
                disabled={!canSubmit}
                className="flex items-center gap-1.5 px-3 py-1.5 text-xs rounded-lg transition-colors"
                style={{
                  background: canSubmit ? P.active : `${P.active}55`,
                  color: WHITE,
                  cursor: canSubmit ? 'pointer' : 'not-allowed',
                  border: 'none',
                }}
              >
                {busy ? <Loader2 size={14} className="animate-spin" /> : <KeyRound size={14} />}
                {t('account.updatePassword')}
              </button>
              <button
                onClick={closeForm}
                disabled={busy}
                className="px-3 py-1.5 text-xs rounded-lg transition-colors"
                style={{ color: P.text, background: 'transparent', border: 'none', cursor: busy ? 'not-allowed' : 'pointer' }}
              >
                {t('account.cancel')}
              </button>
            </div>

            <p className="text-2xs opacity-40" style={{ color: P.text }}>
              {t('account.minChars')}
            </p>
          </div>
        )}
      </div>

      {/* ── T33: two-factor authentication ── */}
      <TwoFactorSection P={P} t={t} onChanged={refreshUser} />
      <div style={{ marginTop: 24, paddingTop: 20, borderTop: `1px solid ${P.border}` }}>
        <SignOutEverywhereRow P={P} t={t} />
      </div>
    </div>
  );
}
