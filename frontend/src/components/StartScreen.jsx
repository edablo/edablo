// SPDX-License-Identifier: AGPL-3.0-or-later
// components/StartScreen.jsx — T1752: what a brand-new tenant sees instead of
// "This page doesn't exist."
//
// WHY THIS SCREEN EXISTS. A fresh tenant has no pages, so /home resolves to
// nothing and the owner met a sentence about a page they never asked for. After
// T1739 they at least arrive with the Designer capability and the Workspace
// group — but "you may edit" is not the same as "here is what to do first", and
// the audit measured the distance between them as the whole onboarding.
//
// THE TILES ARE WHAT WORKS TODAY, deliberately. Adding data, browsing templates
// and inviting the team are all shipped features. A tile that opens a door to
// nothing costs more than a missing tile (S3: "never dead doors").
//
// T2294: THE TEMPLATE TILE IS ALWAYS ENABLED. It used to read "Start from a page
// template" and grey itself out, asking for a table first -- on the one tenant
// that most needs something to look at, the brand-new one. The order is now the
// other way round: the gallery opens with nothing in the workspace, shows
// ready-made apps on sample data, and "Use this template" creates the tables,
// pages and menu in one step. That is also the old V2 'apptemplate' slot,
// shipped -- so the slot list is gone rather than left empty.
//
// THE CHECKLIST IS DERIVED, NOT STORED, and that is a deliberate departure from
// the brief (which suggested ui_prefs). A stored tick says "someone once did
// this"; the tenant can lose the table again, and the list would go on claiming
// it. Every item here is one cheap GET against state that already exists, so the
// list says what is TRUE now:
//   table     -> /api/baserow/tables
//   page      -> the draft menu carries a client section with an entry
//   invite    -> more than one user in the tenant (owner-gated; unknown for a
//                non-owner designer, and an unknown item renders as unknown
//                rather than as done)
//   published -> the LIVE menu carries a section, i.e. somebody other than the
//                designer can actually see a page. That is what publishing is
//                FOR, so it is the honest reading of "published".
import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { Database, LayoutTemplate, UserPlus, Check, Circle, SquarePen, Sparkles } from 'lucide-react';
import { openTemplateGallery } from './templates/TemplateGallery';
import SampleDataBanner from './templates/SampleDataBanner';
import { getTemplateSampleData } from '../api/system';
import { getBrTables } from '../api/baserow';
import { apiGet } from '../api/client';
// Two different moves, deliberately:
//   switchInterfaceMode  -- the full four-step ritual (marker, preview flag,
//       view_as, RELOAD) that interfaceView.js keeps in ONE place because copies
//       of it drift on step three. "Open Designer" is exactly that move.
//   setInterfaceMode + setPreviewMode -- the IN-APP variant HealthPill.goTo
//       documents (T1278): flip the mode and navigate without a reload, because
//       a reload would throw away the destination we are navigating TO.
// Raw Data is a builder surface (useRawAccess -> canEditInterface), so a tile
// that opens it from Live has to carry the reader into Designer on the way --
// measured on beta: without it /workspace/databases bounces straight back to
// /home and the primary tile of this screen leads nowhere.
import { switchInterfaceMode, setInterfaceMode, getInterfaceMode, beginBuilderExcursion } from '../state/interfaceView';
import { usePreview } from '../context/PreviewContext';
import useAssistantStatus from './assistant/useAssistantStatus';   // T2150 (Ś-11)
import { setAssistantOpen } from './assistant/assistantState';
import { readSessionRaw, writeSessionRaw, removeSessionKey } from '../utils/storage';   // T1883

// T1883 (tester #3): "Open Designer" switched the pill and left the screen as
// it was -- on an empty tenant the Start screen IS what Designer shows, so the
// click looked like it did nothing. The first thing to do in Designer is add a
// page, and that happens in Sidebar Setup, so the switch now lands there. The
// flag crosses the reload switchInterfaceMode ends in; it is consumed once.
const OPEN_SETUP_KEY = 'edablo_start_open_setup';
const openSidebarSetup = () => window.dispatchEvent(new CustomEvent('edablo:open-sidebar-setup'));

const TILE_CLS = 'flex flex-col items-start gap-2 rounded-xl border border-line bg-surface p-4 '
  + 'text-left transition-colors hover:border-accent disabled:opacity-50 disabled:hover:border-line';

function Tile({ icon: Icon, title, body, onClick, disabled, reason, ...rest }) {
  return (
    <button onClick={onClick} disabled={disabled} className={TILE_CLS} {...rest}
      title={disabled ? reason : undefined}>
      <Icon size={18} className="text-accent" />
      <span className="text-sm font-medium text-fg">{title}</span>
      <span className="text-xs text-fg-2 leading-snug">{body}</span>
      {/* T1123: a step the tenant cannot take yet stays VISIBLE and greyed, with
          the reason named -- never absent, which would read as "this product
          cannot do it". */}
      {disabled && reason && <span className="text-2xs text-fg-faint">{reason}</span>}
    </button>
  );
}

function ChecklistRow({ done, label }) {
  const Icon = done === true ? Check : Circle;
  return (
    <li className="flex items-center gap-2 text-xs">
      <Icon size={14} className={done === true ? 'text-accent' : 'text-fg-faint'} />
      <span className={done === true ? 'text-fg-2' : 'text-fg-faint'}>{label}</span>
    </li>
  );
}

/** `hasPage` comes from the caller, which already holds the menu this screen is
 *  rendered because of -- asking for it again here would be a second answer to a
 *  question the caller has already answered. */
export default function StartScreen({ user, hasPage = false }) {
  const navigate = useNavigate();
  const { t: tt } = useTranslation('templates');
  const [tables, setTables] = useState(null);        // null = still asking
  const [manyUsers, setManyUsers] = useState(null);  // null = unknown (not owner, or failed)
  const [published, setPublished] = useState(null);
  const [draftPage, setDraftPage] = useState(false);  // T2294: a page in the DRAFT menu (see the checklist)
  const [sampleData, setSampleData] = useState([]);   // T2294: sample rows an app template left behind
  const { previewMode, setPreviewMode } = usePreview() ?? {};
  const inDesigner = !previewMode && getInterfaceMode() === 'design';
  const isOwner = user?.role === 'owner';
  // T2150 (Ś-11): the door to the AI assistant. The Topbar icon is hidden while AI is
  // off for the workspace, so an owner on a fresh tenant never learned AI existed or
  // where the switch is. This tile is PRESENT either way (T1123): off -> greyed with
  // the reason, and for the owner a way to the switch; on -> opens the panel.
  const ai = useAssistantStatus(true);
  const aiReason = ai.status?.reason;
  const aiOff = ai.loaded && (aiReason === 'disabled' || (ai.status && !(ai.status.modes || ['design']).length) || ai.error?.code === 'forbidden');
  const describeTile = aiOff
    ? { off: true, reason: isOwner ? tt('start.aiOffOwner') : tt('start.aiOffOther') }
    : { off: false, reason: '' };

  useEffect(() => {
    let alive = true;
    getBrTables().then(r => { if (alive) setTables((r?.tables || []).length); })
                 .catch(() => { if (alive) setTables(null); });   // T2150: a failed read is UNKNOWN, not zero tables
    // The LIVE menu, explicitly without the draft marker: "can anyone else see a
    // page yet" is a different question from "have I drawn one".
    apiGet('/api/config/menu', { noOfflineReport: true })
      .then(d => { if (alive) setPublished((d?.menu || []).some(s => !s?.system)); })
      .catch(() => { if (alive) setPublished(null); });
    // T2294: "a page in the menu" is asked of the DRAFT menu, as the header says.
    // In Designer this screen steps aside the moment one exists; in Live it stays
    // up until Publish -- and an owner who has just used a template must not read
    // "no page yet" there. Only a designer may read the draft; anyone else gets
    // the live answer from `hasPage`.
    apiGet('/api/config/menu?draft=1', { noOfflineReport: true })
      .then(d => { if (alive) setDraftPage((d?.menu || []).some(sec => !sec?.system && (sec?.subsections || []).length > 0)); })
      .catch(() => { if (alive) setDraftPage(false); });
    // T2294: rows a template added as SAMPLE data are tracked by id on the server;
    // if any are left (the pages were removed, the tables were not), the one
    // action that removes exactly those rows is offered here too.
    getTemplateSampleData().then(d => { if (alive) setSampleData(d?.sampleData || []); })
      .catch(() => { if (alive) setSampleData([]); });
    if (isOwner) {
      apiGet('/api/provision/users', { noOfflineReport: true })
        .then(d => { if (alive) setManyUsers((d?.users || d || []).length > 1); })
        .catch(() => { if (alive) setManyUsers(null); });
    }
    return () => { alive = false; };
  }, [isOwner]);

  const openDesigner = () => {
    writeSessionRaw(OPEN_SETUP_KEY, '1');
    switchInterfaceMode('design', { setPreviewMode });
  };
  useEffect(() => {
    if (!inDesigner) return undefined;
    if (readSessionRaw(OPEN_SETUP_KEY) !== '1') return undefined;
    // After the mount pass, so SidebarSetupModal (in Layout) is listening. The flag
    // is dropped only when the event actually fires: the screen remounts once after
    // the reload (the URL gains ?view=), and a flag spent on the first mount died
    // with that mount's timer -- measured on beta, the setup never opened.
    const t = setTimeout(() => { removeSessionKey(OPEN_SETUP_KEY); openSidebarSetup(); }, 300);
    return () => clearTimeout(t);
  }, [inDesigner]);
  /** Open a builder surface from Live: flip to Designer in place, then navigate.
   *  Same shape as HealthPill.goTo -- see the import comment for why not a reload.
   *  T1883: recorded as an excursion first, so Back (useBuilderExcursionReturn)
   *  or "Live" in the pill (switchInterfaceMode) brings the reader back here in
   *  the mode they left in, instead of Designer chrome over the Start screen. */
  const openBuilder = (to) => {
    if (getInterfaceMode() !== 'design') {
      beginBuilderExcursion();
      setInterfaceMode('design'); setPreviewMode?.(false);
    }
    navigate(to);
  };

  return (
    <div className="flex h-full items-start justify-center overflow-y-auto p-6" data-start-screen="1">
      <div className="w-full max-w-3xl space-y-5">
        <div>
          <h1 className="text-xl font-semibold text-fg">{tt('start.heading', { name: user?.tenant_name || tt('start.yourPanel') })}</h1>
          <p className="text-sm text-fg-2 mt-1">
            {tt('start.intro')}
          </p>
        </div>

        <div className="grid gap-3 sm:grid-cols-3">
          <Tile data-start-tile="data" icon={Database} title={tt('start.dataTitle')}
            body={tt('start.dataBody')}
            onClick={() => openBuilder('/workspace/databases')} />
          {/* T2294: always enabled, tables or not -- see the header. The texts go
              through the translation layer (no new EN-only strings, UX audit
              2026-11-10 #1). */}
          <Tile data-start-tile="template" icon={LayoutTemplate} title={tt('start.tileTitle')}
            body={tt('start.tileBody')} onClick={openTemplateGallery} />
          <Tile data-start-tile="invite" icon={UserPlus} title={tt('start.inviteTitle')}
            body={tt('start.inviteBody')}
            disabled={!isOwner} reason={!isOwner ? tt('start.inviteOwnerOnly') : ''}
            onClick={() => navigate('/workspace/users')} />
        </div>

        <div className="grid gap-3 sm:grid-cols-3">
          {/* aria-disabled, not `disabled`: the owner's click still has somewhere to go. */}
          <button data-start-tile="describe" className={TILE_CLS + (describeTile.off ? ' opacity-60' : '')}
            aria-disabled={describeTile.off || undefined} title={describeTile.off ? describeTile.reason : undefined}
            onClick={() => {
              if (!describeTile.off) { setAssistantOpen(true); return; }
              if (isOwner) navigate('/workspace/ai');
            }}>
            <Sparkles size={18} className="text-accent" />
            <span className="text-sm font-medium text-fg">{tt('start.describeTitle')}</span>
            <span className="text-xs text-fg-2 leading-snug">{tt('start.describeBody')}</span>
            {describeTile.off && <span className="text-2xs text-fg-faint">{describeTile.reason}</span>}
          </button>
        </div>

        <div className="flex items-center gap-3">
          <button onClick={inDesigner ? openSidebarSetup : openDesigner} data-start-tile="designer"
            className="flex items-center gap-1.5 rounded-lg border border-line px-3 py-1.5 text-xs text-fg-2 hover:border-accent hover:text-fg">
            <SquarePen size={14} /> {inDesigner ? tt('start.addPage') : tt('start.openDesigner')}
          </button>
          <span className="text-2xs text-fg-faint">
            {inDesigner ? tt('start.designerNoteIn') : tt('start.designerNote')}
          </span>
        </div>

        <div className="rounded-xl border border-line bg-surface-2 p-4">
          <div className="text-xs font-medium text-fg mb-2">{tt('start.stepsTitle')}</div>
          <ul className="space-y-1.5" data-start-checklist="1">
            <ChecklistRow done={tables === null ? null : tables > 0} label={tt('start.stepTable')} />
            <ChecklistRow done={hasPage || draftPage} label={tt('start.stepPage')} />
            <ChecklistRow done={manyUsers} label={tt('start.stepInvite')} />
            <ChecklistRow done={published} label={tt('start.stepPublished')} />
          </ul>
          {/* Measured on beta and worth saying rather than leaving as a puzzle:
              only the first and third rows can tick WHILE this screen is up. A
              page in the menu is what replaces this screen with the panel itself,
              and "published" means a page somebody else can open -- so both of
              those tick on the way out, not in place. A list that looks stuck is
              worse than a list that says where it ends. */}
          <p className="text-2xs text-fg-faint mt-2">
            {tt('start.stepsNote')}
          </p>
        </div>
        <SampleDataBanner items={sampleData} onChanged={(res) => setSampleData(res?.sampleData || [])} />
      </div>
    </div>
  );
}
