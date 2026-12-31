// SPDX-License-Identifier: AGPL-3.0-or-later
// pages/PublicFormPage.jsx — T831/T832/T851/T903 public form links.
// The anonymous /f/<token> SHELL: phases, branding, sign-in / dead-link /
// thank-you screens. The FORM itself renders through
// components/PublicFormBody (T941, child of epic T940) -- the exact component
// the designer's "Preview public form" mounts, so the page and its preview
// cannot drift. Submit rides the token transport (api/publicLinks pubFetch).

import { useState, useEffect, useRef } from "react";
import { useTranslation } from "react-i18next";
import { useParams } from "react-router-dom";
import { Check, AlertTriangle, Clock, LogIn } from "lucide-react";
import Attribution from "../components/Attribution";
import BrandLogo from "../components/BrandLogo";
import PublicFormBody from "../components/PublicFormBody";
import PublicLinkPassword from "../components/PublicLinkPassword";   // T2733
import { getPublicForm, getFormChallenge, submitPublicForm, uploadPublicFormFile } from "../api/publicLinks";
import { createProofs } from "../utils/formProof";

const phaseOf = (err) => (err?.passwordRequired ? "password"
  : err?.loginRequired || err?.status === 401 ? "login" : "invalid");

export default function PublicFormPage() {
  // T1596: this shell is the ONE panel surface a stranger reads, and until now
  // every word of it was an English literal -- so a Polish visitor got a Polish
  // form body under an English "Sign in required". The language itself is
  // resolved in i18n/index.js (browser detection when nothing is stored); these
  // keys are what there is to resolve. Form label, field names and option
  // values stay untouched: they are user CONTENT, not chrome (the E18 split).
  const { t } = useTranslation('common');
  const { token } = useParams();
  const [phase, setPhase]   = useState("loading");   // loading | ready | login | password | invalid | full | done
  const [form, setForm]     = useState(null);
  const [canRepeat, setCanRepeat] = useState(false);  // T832: multi-use create link
  const [formKey, setFormKey] = useState(0);          // remount = pristine form
  const [opened, setOpened] = useState(0);            // T2733: +1 when the password was right
  const withProof = useRef(null);                     // T2638: see utils/formProof

  useEffect(() => {
    let alive = true;
    getPublicForm(token)
      .then(d => {
        if (!alive) return;
        withProof.current = createProofs(d.guard, () => getFormChallenge(token));
        setForm(d);
        setPhase(d.full ? "full" : "ready");
      })
      .catch((err) => { if (alive) setPhase(phaseOf(err)); });
    return () => { alive = false; };
  }, [token, opened]);

  const shell = (children) => (
    <div className="min-h-screen bg-canvas flex flex-col items-center sm:justify-center px-4 py-8">
      <div className="w-full max-w-md bg-surface border border-line rounded-2xl shadow-sm p-6 sm:p-8">
        <div className="flex justify-center mb-5"><BrandLogo /></div>
        {children}
      </div>
      {/* T2389: the server decides (self-hosted without a commercial licence: shown) */}
      {form?.attribution && <Attribution className="mt-4 text-center" />}
    </div>
  );

  if (phase === "loading") {
    return shell(<div className="text-sm text-fg-2 text-center py-6">{t('publicForm.loading')}</div>);
  }
  if (phase === "password") {
    return shell(<PublicLinkPassword token={token} onOpen={() => { setPhase("loading"); setOpened(n => n + 1); }}
      onError={(err) => setPhase(phaseOf(err))} />);
  }
  if (phase === "login") {
    // T851: require-login link, no session -- send them through the panel login
    // with a ?next= back to this exact form (Login only honours /f/... paths).
    return shell(
      <div className="text-center py-4">
        <LogIn size={28} className="mx-auto mb-3 text-fg-faint" />
        <div className="text-base font-semibold text-fg mb-1">{t('publicForm.signInHeading')}</div>
        <div className="text-sm text-fg-2 mb-4">{t('publicForm.signInBody')}</div>
        <a href={`/panel/login?next=${encodeURIComponent(`/f/${token}`)}`}
           className="inline-flex items-center justify-center gap-2 rounded-xl bg-accent text-accent-fg text-sm font-semibold px-5 py-2.5">
          <LogIn size={14} /> {t('publicForm.signIn')}
        </a>
      </div>
    );
  }
  if (phase === "invalid") {
    return shell(
      <div className="text-center py-4">
        <AlertTriangle size={28} className="mx-auto mb-3 text-fg-faint" />
        <div className="text-base font-semibold text-fg mb-1">{t('publicForm.deadHeading')}</div>
        <div className="text-sm text-fg-2">{t('publicForm.deadBody')}</div>
      </div>
    );
  }
  if (phase === "full") {
    // T2638: said before anybody types; a form that fills up meanwhile keeps the text
    // and shows the same sentence as its error.
    return shell(
      <div className="text-center py-4">
        <Clock size={28} className="mx-auto mb-3 text-fg-faint" />
        <div className="text-base font-semibold text-fg mb-1">{t('publicForm.fullHeading')}</div>
        <div className="text-sm text-fg-2">{t('publicForm.fullBody')}</div>
      </div>
    );
  }
  if (phase === "done") {
    return shell(
      <div className="text-center py-4">
        <Check size={30} className="mx-auto mb-3 text-green-600" />
        <div className="text-base font-semibold text-fg mb-1">{t('publicForm.doneHeading')}</div>
        <div className="text-sm text-fg-2">{t('publicForm.doneBody')}</div>
        {canRepeat && (
          <button type="button"
            onClick={() => { setFormKey(k => k + 1); setPhase("ready"); }}
            className="mt-4 rounded-xl border border-line text-fg-2 hover:text-fg text-sm font-medium px-4 py-2">
            {t('publicForm.again')}
          </button>
        )}
      </div>
    );
  }

  return shell(
    <PublicFormBody key={formKey} form={form}
      onSubmit={(vals, info) => withProof.current(p => submitPublicForm(token, vals, info, p), true)}
      onUpload={(file, field) => withProof.current(p => uploadPublicFormFile(token, file, field, p), false)}
      onSubmitted={(res) => { setCanRepeat(!!res?.canRepeat); setPhase("done"); }}
      onFatal={(err) => setPhase(phaseOf(err))} />
  );
}
