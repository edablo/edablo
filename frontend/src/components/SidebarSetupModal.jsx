// SPDX-License-Identifier: AGPL-3.0-or-later
// components/SidebarSetupModal.jsx
// E3 - owner-only centered modal that replaces the old inline sidebar edit mode.
// Opened via window event 'edablo:open-sidebar-setup' (dispatched by Sidebar edit
// button). Single DndContext drives both section reorder ('S:'+id) and cross-
// section subsection moves ('B:'+id); all mutations resolve inside functional
// setDraft(prev=>...) so there are no stale-closure blind writes. A live preview
// (menu render shape) is pushed up to Layout via onDraftChange on every change.
// Reuses SidebarSetupSection / dnd-kit / system api - no reinvention.
import { useState, useRef, useEffect } from 'react';
import portal from '../utils/portal';
import { DndContext, closestCenter } from '@dnd-kit/core';
import useDndSensors from '../hooks/useDndSensors';
import { SortableContext, verticalListSortingStrategy } from '@dnd-kit/sortable';
import { Plus } from 'lucide-react';   // T1542: X left with the header (SidebarSetupHeader)
import { useAuth } from '../context/AuthContext';
import { usePreview } from '../context/PreviewContext';
import { canEditInterface } from '../utils/roles';
import useEscapeKey from '../hooks/useEscapeKey';
import {
  genId, loadSidebarDraft, previewFromDraft, resolveDragEnd,
  saveSidebarWithRev, staleSidebarMessage,   // T1782: base revision in, new one out; and the 409 that is not a failure
  patchSectionIn, patchSubIn, addSubIn, addSectionIn,
  duplicateSectionIn, deleteSectionIn, duplicateSubIn, deleteSubIn, pageIdsUnder,
  planSectionDuplicate, planSubDuplicate, copyDuplicatedPages,
} from './sidebarDraft';
import { showToast } from '../utils/toast';
import SidebarSetupSection from './SidebarSetupSection';
import SidebarSetupHeader from './SidebarSetupHeader';   // T1542: title bar (+ the From-template entry)
// T1534: the thumb-bar ceiling is a property of the WHOLE draft, so it is counted
// beside the model both editors share and passed down. Appended to the existing
// JSX lines on purpose: this function sat exactly on its size cap (347 then;
// T1923 moved the look rows out to SidebarSetupLook.jsx).
import { THUMB_MAX, countThumbTabs, sidebarSaveMessage } from './sidebarDraft';
import UnlinkedPagesPanel from './UnlinkedPagesPanel';
import DanglingEntriesPanel from './DanglingEntriesPanel';   // T1809
import askDeletePagesOnPublish from './askDeletePagesOnPublish';   // T1859 S2
import SidebarLogoSetup from './SidebarLogoSetup';
import SidebarSetupLook from './SidebarSetupLook';   // T1923: accent + the tenant's corners and font
import { SIDEBAR_COLORS, SIDEBAR_COLOR_MAP, SIDEBAR_COLOR_ROW, sidebarColorSwatchTone } from './sidebarColors';
// T954 S4a (the maintainer, 2026-09-07): the temporary tone switch MOVED OUT of this file
// to components/DisplaySettingsModal.jsx -- the Display parameters window, where
// text size and icon size already live. It stays a decision tool ("let it sit
// there a bit longer, I have not decided yet"), so this is a change of address,
// not of status; sidebar setup is tenant CONFIGURATION and the switch never was.


// T849: draft-shape normalisation (normSec/normSub/genId), the bootstrap
// (loadSidebarDraft) and every pure mutator live in ./sidebarDraft — ONE model
// shared with the in-place sidebar editor, so the two surfaces cannot drift.

export default function SidebarSetupModal({ onDraftChange }) {
  const { user } = useAuth();
  const { previewMode } = usePreview() ?? {};
  const [open, setOpen] = useState(false);
  const [draft, setDraft] = useState(null);
  const [saving, setSaving] = useState(false);
  const [draggingSubId, setDraggingSubId] = useState(null);
  const [overSectionId, setOverSectionId] = useState(null);
  const [logoBoot, setLogoBoot] = useState({ url: null, dark: null, key: 0 });   // T2186: logo state lives in SidebarLogoSetup
  const [activeSectionId, setActiveSectionId] = useState(null);
  const [sectionHoverId, setSectionHoverId] = useState(null);
  const [hoverSubId, setHoverSubId] = useState(null);
  const savedRef = useRef(''); const pageQueueRef = useRef([]);   // T1859: pages to delete with the next Publish
  const [lastAddedSectionId, setLastAddedSectionId] = useState(null);
  const sensors = useDndSensors();

  // ---- open / bootstrap -------------------------------------------------
  useEffect(() => {
    const handler = async () => {
      // T849: parity with the backend gate (can_design) — ANY designer of the
      // tenant may edit the sidebar, not just the owner role; never while
      // previewing. Old check (user.role === 'owner') locked designers out.
      if (!canEditInterface(user, previewMode)) return;
      let boot;
      try { boot = await loadSidebarDraft(); }
      catch { boot = { seed: { sections: [], globalColor: null, accentColor: null, sidebarTone: 'tint', panel_roles: {}, hideLogo: false, radius: null, font: null }, logoUrl: null }; }
      savedRef.current = JSON.stringify(boot.seed);
      setDraft(boot.seed);
      setLogoBoot({ url: boot.logoUrl, dark: boot.logoDarkUrl || null, key: Date.now() });
      setOpen(true);
    };
    window.addEventListener('edablo:open-sidebar-setup', handler);
    return () => window.removeEventListener('edablo:open-sidebar-setup', handler);
  }, [user, previewMode]);

  // ---- live preview pushed to Layout -> Sidebar -------------------------
  useEffect(() => {
    if (!open || !draft) { onDraftChange && onDraftChange(null); return; }
    onDraftChange && onDraftChange(previewFromDraft(draft));
  }, [draft, open]);

  // ---- mutators (all id-based, resolved from prev) ----------------------
  const patchSection = (secId, f) => setDraft(prev => patchSectionIn(prev, secId, f));
  const patchSub = (secId, subId, f) => setDraft(prev => patchSubIn(prev, secId, subId, f));
  const addSub = (secId) => setDraft(prev => addSubIn(prev, secId));

  const addSection = () => {
    const newId = genId();
    setLastAddedSectionId(newId);
    setDraft(prev => addSectionIn(prev, { id: newId }));
  };
  // T878: ids for the copy are planned off the CURRENT draft (outside the
  // updater — an updater may run twice under StrictMode) so the duplicate gets
  // its own pageId and we can seed that page from the source's config.
  const duplicateSection = (secId) => {
    const plan = planSectionDuplicate(draft, secId);
    if (!plan) return;
    setDraft(prev => duplicateSectionIn(prev, secId, plan));
    copyDuplicatedPages(plan.copies);
  };
  const deleteSection = (secId) => { const ids = pageIdsUnder(draft, secId); askDeletePagesOnPublish(ids.length).then(yes => { if (yes) pageQueueRef.current.push(...ids); setDraft(prev => deleteSectionIn(prev, secId)); }); };
  const duplicateSub = (secId, subId) => {
    const plan = planSubDuplicate(draft, secId, subId);
    if (!plan) return;
    setDraft(prev => duplicateSubIn(prev, secId, subId, plan.newId));
    copyDuplicatedPages(plan.copies);
  };
  const deleteSub = (secId, subId) => { const ids = pageIdsUnder(draft, secId, subId); askDeletePagesOnPublish(ids.length).then(yes => { if (yes) pageQueueRef.current.push(...ids); setDraft(prev => deleteSubIn(prev, secId, subId)); }); };

  // ---- drag end: sections + cross-section subs --------------------------
  const onDragEnd = (e) => {
    const { active, over } = e;
    if (!over) return;
    // T849: identical semantics, now shared with the live sidebar's dnd.
    setDraft(prev => resolveDragEnd(prev, String(active.id), String(over.id)));
  };

  // ---- close / save -----------------------------------------------------
  const close = () => { pageQueueRef.current = []; setOpen(false); setDraft(null); onDraftChange && onDraftChange(null); };
  const handleClose = async () => {
    if (!draft) { close(); return; }
    if (JSON.stringify(draft) === savedRef.current) { close(); return; }
    setSaving(true);
    try {
      await saveSidebarWithRev({ deletePagesOnPublish: pageQueueRef.current,
        sections: draft.sections,
        globalColor: draft.globalColor ?? null,
        accentColor: draft.accentColor ?? null, // T938: optional accent override
        sidebarTone: draft.sidebarTone === 'dark' ? 'dark' : null, // T952: 'tint' is the default -> persist null
        panel_roles: draft.panel_roles ?? {},
        hideLogo: draft.hideLogo ?? false,
        radius: draft.radius ?? null, // T1923: tenant corner roundness (null = default 50)
        font: draft.font ?? null, // T1923: tenant UI font (null = Inter)
      });
      onDraftChange && onDraftChange(null);
      window.dispatchEvent(new CustomEvent('edablo:menu-changed'));
      // T2296: on a namespaced tenant this save lands in the DRAFT; Live, a fresh
      // login and the whole team keep the published look until Publish. The maintainer read a
      // plain "Sidebar saved" as "done" and saw the old colour come back.
      // T2297: and it names the colour + tone it wrote, so a wrong pick shows now.
      showToast(sidebarSaveMessage(JSON.parse(savedRef.current || '{}'), draft, !!user?.interface_namespaced,
        (id) => SIDEBAR_COLOR_MAP[id]?.label), 'success');
    } catch (err) {
      showToast(staleSidebarMessage(err) || ('Save failed: ' + (err?.message || 'error')), 'error');
    } finally {
      setSaving(false);
      close();
    }
  };

  const onDragOver = (e) => {
    const aid = String(e.active?.id || '');
    const overId = String(e.over?.id || '');
    if (aid.startsWith('S:') && overId.startsWith('S:')) {
      setSectionHoverId(overId);
      return;
    }
    if (!draggingSubId || !draft) return;
    let targetSecId = null;
    if (overId.startsWith('S:')) {
      targetSecId = overId.slice(2);
      setHoverSubId(null);
    } else if (overId.startsWith('B:')) {
      const subId = overId.slice(2);
      for (const sec of draft.sections) {
        if ((sec.subs || []).some(b => b.id === subId)) { targetSecId = sec.id; break; }
      }
      setHoverSubId(overId);
    }
    setOverSectionId(targetSecId);
  };

  useEscapeKey(handleClose, open);

  if (!open || !draft) return null;

  return portal(
    <div className="fixed inset-0 z-[1000] flex items-start justify-center p-6 overflow-y-auto"
      style={{ background: 'linear-gradient(to right, transparent var(--sb-w, 224px), rgba(0,0,0,0.25) var(--sb-w, 224px))' }}
      onMouseDown={e => { if (e.target === e.currentTarget) handleClose(); }}>
      <div className="bg-popover rounded-2xl shadow-modal w-full max-w-3xl my-6 flex flex-col max-h-[85vh]">
        <SidebarSetupHeader saving={saving} onClose={handleClose} thumbCount={countThumbTabs(draft)} thumbMax={THUMB_MAX} />
        <div className="flex-1 overflow-y-auto px-5 py-4 space-y-2">
          {user?.interface_namespaced && (
            /* T2296: say where the save goes BEFORE the user saves, not only after. */
            <p data-sidebar-draft-note className="text-2xs text-fg-muted px-1">
              Colour, tone and look are saved to the draft. Live, a new login and your team see them after Publish.
            </p>
          )}
          <SidebarLogoSetup draft={draft} setDraft={setDraft} boot={logoBoot} />
          {/* Global sidebar color */}
          <div className="rounded-xl border border-line px-3 py-2">
            {/* T752: 36 colours as a fixed 2 x SIDEBAR_COLOR_ROW grid. Explicit grid
                (not flex-wrap) so the rows stay even instead of reflowing 20/16 etc.
                as the modal is resized; swatches flex with the column width. */}
            <div className="flex items-start gap-3">
              <span className="text-xs font-medium text-fg-muted flex-shrink-0 pt-1">Sidebar color:</span>
              <div className="grid gap-1.5 flex-1 min-w-0"
                style={{ gridTemplateColumns: `repeat(${SIDEBAR_COLOR_ROW}, minmax(0, 1fr))` }}>
                {SIDEBAR_COLORS.map(c => {
                  const sw = sidebarColorSwatchTone(c.id, draft.sidebarTone);
                  return (
                    <button key={c.id} title={c.label}
                      onClick={() => { setDraft(prev => ({ ...prev, globalColor: c.id })); window.dispatchEvent(new CustomEvent('edablo:color-changed', { detail: c.id })); }}
                      className={'w-full aspect-square rounded-lg border ' + ((draft.globalColor ?? 'none') === c.id ? 'ring-2 ring-accent border-transparent' : 'border-line')}
                      style={{ background: sw || 'var(--surface)', backgroundImage: sw ? undefined : 'linear-gradient(135deg,var(--surface) 45%,var(--line) 55%)' }} />
                  );
                })}
              </div>
              <span className="text-2xs text-fg-faint flex-shrink-0 pt-1 w-16 text-right">{draft.globalColor ? SIDEBAR_COLOR_MAP[draft.globalColor]?.label : 'Default'}</span>
            </div>
            {/* T952: TONE. A second dimension over the same 36 hues, not 36 more
                rows -- the swatches above re-render in the picked tone, so the
                grid previews the decision instead of describing it. Dark is a
                config choice, independent of the app theme: navy sidebar + light
                panel is the whole point. The accent is untouched by this switch
                (deriveAccent still seeds from the row's `.dark`), which is why a
                dark sidebar doesn't drag the panel's buttons down with it.
                Segmented control, so `bg-accent/10 + border-accent` on the
                selected button is the correct pattern here (INSTRUKCJA: the
                "active = left rule, no fill" norm covers nav rows, not segments). */}
            <div className="flex items-center gap-3 mt-2 pt-2 border-t border-line">
              <span className="text-xs font-medium text-fg-muted flex-shrink-0">Sidebar tone:</span>
              <div className="flex gap-1.5">
                {[['tint', 'Light'], ['dark', 'Dark']].map(([tone, label]) => (
                  <button key={tone}
                    onClick={() => { setDraft(prev => ({ ...prev, sidebarTone: tone })); window.dispatchEvent(new CustomEvent('edablo:tone-changed', { detail: tone })); }}
                    className={'px-2.5 py-1 rounded-lg border text-2xs font-medium ' + (draft.sidebarTone === tone ? 'bg-accent/10 border-accent text-accent' : 'border-line text-fg-muted hover:bg-canvas')}>
                    {label}
                  </button>
                ))}
              </div>
              <p className="text-2xs text-fg-faint flex-1 min-w-0">
                Dark keeps the panel in light mode &mdash; only the sidebar goes deep. Accent colour is unaffected.
              </p>
            </div>
            <SidebarSetupLook draft={draft} setDraft={setDraft} />   {/* T1923: accent, corners, font */}
          </div>
          <DndContext sensors={sensors} collisionDetection={closestCenter} onDragStart={e => { const sid=String(e.active.id); if(sid.startsWith('B:')) setDraggingSubId(sid.slice(2)); if(sid.startsWith('S:')) setActiveSectionId(sid); }} onDragOver={onDragOver} onDragEnd={e => { setDraggingSubId(null); setOverSectionId(null); setActiveSectionId(null); setSectionHoverId(null); setHoverSubId(null); onDragEnd(e); }}>
            <SortableContext items={draft.sections.filter(s => !s.system).map(s => 'S:' + s.id)} strategy={verticalListSortingStrategy}>
              {(() => {
                const _secs = draft.sections.filter(s => !s.system);
                const _fi = activeSectionId ? _secs.findIndex(s => ('S:' + s.id) === activeSectionId) : -1;
                const _ti = sectionHoverId  ? _secs.findIndex(s => ('S:' + s.id) === sectionHoverId)  : -1;
                const _ibi = (_fi >= 0 && _ti >= 0 && _fi !== _ti)
                  ? (_fi > _ti ? sectionHoverId : (_secs[_ti + 1] ? ('S:' + _secs[_ti + 1].id) : '__END__'))
                  : null;
                return _secs.map((sec, idx) => (
                  <SidebarSetupSection key={sec.id} sec={sec} thumbFull={countThumbTabs(draft) >= THUMB_MAX}
                    defaultExpanded={sec.id === lastAddedSectionId}
                    onPatch={f => patchSection(sec.id, f)}
                    onPatchSub={(subId, f) => patchSub(sec.id, subId, f)}
                    onAddSub={() => addSub(sec.id)}
                    onDuplicate={() => duplicateSection(sec.id)}
                    onDelete={() => deleteSection(sec.id)}
                    onDuplicateSub={subId => duplicateSub(sec.id, subId)}
                    draggingSubId={draggingSubId}
                    overSectionId={overSectionId}
                    onDeleteSub={subId => deleteSub(sec.id, subId)}
                    isSectionDragging={activeSectionId === 'S:' + sec.id}
                    showLineAbove={_ibi === 'S:' + sec.id}
                    showLineBelow={_ibi === '__END__' && idx === _secs.length - 1}
                    hoverSubId={hoverSubId} />
                ));
              })()}
            </SortableContext>
          </DndContext>
          <button onClick={addSection}
            className="flex items-center gap-1.5 text-xs font-medium text-accent hover:text-accent-strong px-2 py-2">
            <Plus size={14} /> Add section
          </button>

          {/* T1084 S2b + T1809: the menu and the pages out of step, both ways.
              Each renders nothing when there is nothing (today: only northwind). */}
          <UnlinkedPagesPanel />
          <DanglingEntriesPanel />
        </div>
      </div>
    </div>,
    document.body
  );
}
