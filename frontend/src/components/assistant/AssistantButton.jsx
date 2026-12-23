// SPDX-License-Identifier: AGPL-3.0-or-later
// components/assistant/AssistantButton.jsx -- T2108 (AI Builder G3): the
// assistant icon in the Topbar.
//
// AUDIENCE (T2134): ONE button, two modes inside -- Ask (data, every user, when the
// owner turned it on) and Designer (structure, designers/owners). Who sees the
// button is the SERVER's answer: /status `modes` is non-empty. Every signed-in user
// therefore reads /status once per page load; the client no longer mirrors a role.
// Under a View-As role preview (T2142) the button STAYS: the server answers with
// Ask only and runs it on the previewed role's data, so an owner can test what
// that role would get. The preview narrows; AI still comes from the real role.
//
// DECISION (Verify 4): when an owner switched AI off for the workspace
// (status.reason === 'disabled') the icon is HIDDEN, not shown greyed -- the
// ticket asks for it "only when AI is on for the tenant", and the owner who
// turned it off knows where the switch is (Settings > AI). Every OTHER refusal
// keeps the icon: a missing server key or a spent daily limit is something the
// user must be told about, and a hidden icon tells nobody anything.
import { useEffect } from 'react';
import { useTranslation } from 'react-i18next';
import { Sparkles } from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import { usePendingProposals, badgeText } from '../../state/aiProposalPending';
import useAssistantStatus from './useAssistantStatus';
import { AFTER_BOOT_MS } from '../../state/afterBoot';
import { useAssistantOpen, toggleAssistant, isAssistantShortcut, SHORTCUT_LABEL } from './assistantState';

export function useAssistantAudience() {
  const { user } = useAuth();
  const allowed = !!user;
  const st = useAssistantStatus(allowed, AFTER_BOOT_MS);
  const refused = st.error?.code === 'forbidden' || st.status?.reason === 'forbidden'
    || st.status?.reason === 'role' || st.status?.reason === 'disabled'
    || (st.status && !(st.status.modes || ['design']).length);
  return allowed && !!st.status && !refused;
}

export default function AssistantButton() {
  const { t } = useTranslation('assistant');
  const visible = useAssistantAudience();
  const open = useAssistantOpen();
  const pending = usePendingProposals();   // T2150 (Ś-5)

  useEffect(() => {
    if (!visible) return undefined;
    const onKey = (e) => { if (isAssistantShortcut(e)) { e.preventDefault(); toggleAssistant(); } };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [visible]);

  if (!visible) return null;
  return (
    <button onClick={toggleAssistant} data-assistant-button="1"
      title={pending > 0 ? t('button.titlePending', { shortcut: SHORTCUT_LABEL, count: pending }) : t('button.title', { shortcut: SHORTCUT_LABEL })} aria-pressed={open}
      className={'flex-shrink-0 inline-flex items-center gap-1 px-1.5 py-1.5 rounded-lg transition-colors '
        + (open ? 'bg-accent-bg text-accent' : 'text-fg-muted hover:text-fg hover:bg-surface-2')}>
      <span className="relative inline-flex">
        <Sparkles size={16} />
        {pending > 0 && (
          <span data-assistant-badge={pending} className="absolute text-2xs font-semibold rounded-full bg-accent text-accent-fg"
            style={{ top: -6, right: -8, minWidth: 14, padding: '0 3px', textAlign: 'center', lineHeight: '14px' }}>{badgeText(pending)}</span>
        )}
      </span>
      <span className="hidden xl:inline text-xs font-medium">{t('button.label')}</span>
    </button>
  );
}
