// SPDX-License-Identifier: AGPL-3.0-or-later
// pages/AiSettingsPage.jsx — Workspace > AI (owner-only). T1805.
//
// THE WAY BACK IN, from the browser. `ai_settings.save()` shipped in T1753 S5
// with no caller at all; T1805 gave it an owner-only PUT, and this is the screen
// that opens it. Before both halves existed, turning AI on for a workspace meant
// an operator editing tenant_settings/ai.json on the machine by hand.
//
// It matters because T1793 flipped the default to OFF: every NEW workspace now
// lands in the state this page is the only exit from, and the refusal users meet
// (403 from ai_usage.check_limits; 503 until T1889) points here by name.
//
// SCOPE, deliberately: the kill-switch and the three budgets. `GET /api/ai/usage`
// exists and returns the same settings block, and this page would be its natural
// home -- but a usage REPORT is not what the ticket asked for, and the endpoint
// has no frontend caller today (measured 2026-09-21: zero). Adding one here would
// be a second feature wearing this one's clothes.
import { useEffect, useState } from 'react';
import { Sparkles } from 'lucide-react';
import { ACCENT } from '../constants';
import { useAuth } from '../context/AuthContext';
import { apiGet, apiPut } from '../api/client';
import { ToggleRow } from '../components/widgetConfig/PanelPrimitives';
import { parseBudget } from '../utils/aiBudget';
import AssistantProfileForm from '../components/assistant/AssistantProfileForm';
import AiMonthlyBudget from '../components/AiMonthlyBudget';

function Section({ title, children }) {
  return (
    <div className="rounded-xl shadow-sm p-5"
         style={{ background: 'var(--surface, #fff)', border: '1px solid var(--line, #e5e7eb)' }}>
      <p className="text-2xs uppercase tracking-wide font-semibold mb-3"
         style={{ color: 'var(--fg-muted)' }}>{title}</p>
      {children}
    </div>
  );
}

// The three budgets differ only in what they count, so they are ONE row
// component fed by a table rather than three near-identical blocks.
const BUDGETS = [
  { key: 'dailyCalls',     label: 'Calls per day',           hint: 'Whole workspace, all AI features together.' },
  { key: 'dailyTokens',    label: 'Tokens per day',          hint: 'Whole workspace; input and output added up.' },
  { key: 'userDailyCalls', label: 'Calls per day, per user', hint: 'One person, all AI features together.' },
];

function BudgetRow({ label, hint, value, onChange, disabled }) {
  return (
    <div className="flex items-start justify-between gap-3 py-1.5">
      <span className="text-xs text-fg-2">
        <span className="font-medium text-fg">{label}</span>
        <span className="block text-2xs text-fg-faint">{hint}</span>
      </span>
      <input
        type="number" min="0" step="1" value={value} disabled={disabled}
        onChange={(e) => onChange(e.target.value)}
        className="w-28 shrink-0 rounded-lg px-2 py-1 text-sm text-right"
        style={{ background: 'var(--surface, #fff)', border: '1px solid var(--line, #e5e7eb)', color: 'var(--fg)' }}
      />
    </div>
  );
}

export default function AiSettingsPage() {
  const { user } = useAuth();
  const isOwner = user?.real_role === 'owner' || user?.role === 'owner';

  const [saved, setSaved] = useState(null);     // what the server last confirmed
  const [draft, setDraft] = useState(null);     // what is on screen
  const [err, setErr] = useState('');
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!isOwner) return;
    let alive = true;
    apiGet('/api/ai/settings')
      .then((cfg) => { if (alive) { setSaved(cfg); setDraft({ ...cfg }); } })
      .catch((e) => { if (alive) setErr(e?.message || 'Could not load AI settings.'); });
    return () => { alive = false; };
  }, [isOwner]);

  if (!isOwner) {
    return (
      <div className="flex flex-col items-center justify-center h-full text-fg-faint gap-3 px-6 text-center">
        <Sparkles size={36} style={{ opacity: 0.3 }} />
        <p className="text-sm">This page is available to workspace owners only.</p>
      </div>
    );
  }

  const bad = draft ? BUDGETS.filter((b) => parseBudget(draft[b.key]) === null).map((b) => b.key) : [];
  const dirty = !!draft && !!saved && BUDGETS.concat([{ key: 'enabled' }, { key: 'highRiskOps' }, { key: 'highRiskConnector' }, { key: 'accessConnector' }, { key: 'dataChat' }])
    .some((f) => String(draft[f.key]) !== String(saved[f.key]));

  async function save() {
    setBusy(true); setErr('');
    try {
      // Only the five keys this screen actually shows. `features` is left out on
      // purpose: the PUT merges, so a screen that never displayed the per-feature
      // overrides cannot wipe them by saving.
      const body = { enabled: !!draft.enabled, highRiskOps: !!draft.highRiskOps,
                     highRiskConnector: !!draft.highRiskConnector,
                     accessConnector: !!draft.accessConnector, dataChat: !!draft.dataChat };
      for (const b of BUDGETS) body[b.key] = parseBudget(draft[b.key]);
      const out = await apiPut('/api/ai/settings', body);
      setSaved(out); setDraft({ ...out });
    } catch (e) {
      setErr(e?.message || 'Could not save AI settings.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="h-full overflow-y-auto p-6">
      <div className="max-w-3xl mx-auto space-y-4">
        <div className="flex items-center gap-2">
          <Sparkles size={20} style={{ color: ACCENT }} />
          <h1 className="text-xl font-semibold" style={{ color: 'var(--fg)' }}>AI</h1>
        </div>

        {err && <p className="text-sm" style={{ color: 'var(--danger, #dc2626)' }}>{err}</p>}
        {!draft && !err && <p className="text-sm text-fg-faint">Loading…</p>}

        <AiMonthlyBudget />

        {draft && (
          <>
            <Section title="AI features">
              <ToggleRow
                label="AI features are available in this workspace"
                hint="Off means every AI request is refused, including ones already configured in widgets and fields."
                on={!!draft.enabled}
                set={(v) => setDraft({ ...draft, enabled: v })}
              />
              {/* T2113: the per-tenant switch for the HIGH-RISK structure ops. Off by
                  default; the maintainer turns it on per customer. Even when on, every such
                  change is applied by a person in the panel after typing the name,
                  and the server backs the data up first. */}
              <ToggleRow
                label="AI may propose high-risk structure changes"
                hint="Field type changes and deleting fields or tables. Each one is a separate proposal that a designer confirms by typing the name; a backup is made before it runs."
                on={!!draft.highRiskOps}
                set={(v) => setDraft({ ...draft, highRiskOps: v })}
              />
              {/* T2227: the owner's designer CONNECTOR may apply those changes itself.
                  Off by default and only meaningful with the switch above: the proposal
                  and its impact are the same, the confirm moves from the typed name in
                  the review page to confirm_destructive + the name in the chat, and the
                  server still makes the backup first. Owners only, never a designer. */}
              <ToggleRow
                label="The owner's designer connector may apply them itself"
                hint={'Only with the switch above. A connector token of a workspace OWNER may apply and undo these '
                  + "proposals after an explicit destructive confirmation with the object's name; the backup, the "
                  + 'history entry and the trash work as in the panel. Designer tokens of other users still need the panel.'}
                on={!!draft.highRiskConnector}
                set={(v) => setDraft({ ...draft, highRiskConnector: v })}
              />
              {/* T2562: who sees a table. Off = such a proposal waits and the owner applies
                  it on its page. Opening always needs the owner's click there; closing
                  is done after a yes in the chat. Independent of the two switches above. */}
              <ToggleRow
                label="The owner's designer connector may change who sees a table or a field"
                hint={"Only a connector of a workspace OWNER. Giving more people access always waits for your click on the proposal's page. "
                  + 'Taking access away is done after your yes in the chat. Off: the assistant can still prepare such a proposal, and you apply it on its page.'}
                on={!!draft.accessConnector}
                set={(v) => setDraft({ ...draft, accessConnector: v })}
              />
              {/* T2134: the assistant's Ask mode for EVERY user. Off by default. It
                  reads only what each user may already open, and counts against the
                  same budget as every other AI feature. */}
              <ToggleRow
                label="Data assistant for all users"
                hint="Everyone signed in can ask the assistant about the workspace's data. It sees only what that user can open in the panel, sends nothing, and uses this workspace's AI budget."
                on={!!draft.dataChat}
                set={(v) => setDraft({ ...draft, dataChat: v })}
              />
            </Section>

            <Section title="Daily budgets">
              <p className="text-2xs text-fg-faint mb-2">
                A budget of 0 means unlimited. Counting resets at midnight, and a request that
                would cross a limit is refused rather than trimmed.
              </p>
              {BUDGETS.map((b) => (
                <BudgetRow key={b.key} label={b.label} hint={b.hint}
                           value={draft[b.key] ?? 0} disabled={busy}
                           onChange={(v) => setDraft({ ...draft, [b.key]: v })} />
              ))}
              {bad.length > 0 && (
                <p className="text-2xs mt-2" style={{ color: 'var(--danger, #dc2626)' }}>
                  A budget must be a whole number, 0 or more.
                </p>
              )}
            </Section>

            <div className="flex items-center gap-3">
              <button
                type="button" disabled={busy || !dirty || bad.length > 0} onClick={save}
                className="rounded-lg px-3 py-1.5 text-sm font-medium disabled:opacity-40"
                style={{ background: 'var(--accent)', color: 'var(--accent-fg)' }}>
                {busy ? 'Saving…' : 'Save'}
              </button>
              {!dirty && !busy && <span className="text-2xs text-fg-faint">No unsaved changes.</span>}
            </div>

            <AssistantProfileForm />
          </>
        )}
      </div>
    </div>
  );
}
