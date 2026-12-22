// SPDX-License-Identifier: AGPL-3.0-or-later
// components/recordDesigner/SectionInspector.jsx
// T81 S7 (AUD-13 finish): the record-designer SECTION settings panel (sections
// mode, T44 S6d) relocated 1:1 from RecordLayoutDesigner.jsx. T309: same
// shared SetupWindow shell as WidgetInspector (float / dock-left /
// dock-right), focused to the section tabs (Display | Buttons). Pure
// presentation; state and mutators arrive as props (sections.length arrives
// as sectionsCount).
import { writeRaw } from '../../utils/storage';
import { useState } from 'react';
import { Rows3 } from 'lucide-react';
import SetupWindow from '../SetupWindow';
import ConfirmDelete from '../ConfirmDelete';
import { CommonFields, SectionHeaderCfg, SectionPdfCfg, SectionUserFiltersCfg, VisibilityTab } from '../widgetConfig/DisplayTabs';   // T1075
import { ButtonList } from '../widgetConfig/ButtonsTab';
import BadgeList from '../widgetConfig/BadgesTab';   // T1047 S1
import SectionVisibleWhenCfg from '../widgetConfig/SectionVisibleWhenCfg';   // T1073
import { MiniSelect, PickerRow } from '../widgetConfig/PanelPrimitives';
import ConfigNavRail from '../widgetConfig/ConfigNavRail';   // T1327: one rail, no more copies
import { REC_NAV_AVAILABLE, RECORD_NAV_SECTIONS } from './constants';   // T1077

export default function SectionInspector({
  editingSec, setupSectionId, tableId = null, rowId = null,
  schemaMap = {}, isRecord = true,   // T1073: isForm designers pass isRecord={false}
  zIndex,
  setupNavCollapsed, setSetupNavCollapsed,
  secTab, setSecTab,
  sectionsCount, viewPicker = null,   // T684
  patchSectionHeader, removeSection,
  setSetupSectionId,
}) {
  // T1327: SetupWindow is the only thing that knows which screen edge the panel
  // hugs; without subscribing, the rail cannot mirror. Passing railContent also
  // restores the minimise button, which SetupWindow renders only when it has one.
  const [frame, setFrame] = useState({ railed: false, side: 'left' });
  const railSide = frame.side;
  const secAvailable = (REC_NAV_AVAILABLE.section ?? ['display'])
    .filter(id => id !== 'visible_when' || isRecord);

  return (
    <SetupWindow
      storageKey="setupWin:recordDesigner"
      defaultMode="dock-left"
      zIndex={zIndex}
      icon={<Rows3 size={14} />}
      // T2171: say WHOSE section -- "Section settings" over a record layout was read
      // as the page's section, whose Export flag it does not touch.
      title={<span className="text-xs font-semibold text-fg">{isRecord ? 'Record section settings' : 'Form section settings'}</span>}
      actions={<>
            <ConfirmDelete
              variant="icon"
              label="Delete section"
              resetKey={setupSectionId}
              disabled={sectionsCount <= 1}
              disabledTitle={viewPicker?.tabs.length > 1 ? 'A view needs at least one section' : 'A layout needs at least one section'}
              onConfirm={() => removeSection(setupSectionId)}
            />
      </>}
      onFrameChange={setFrame}
      railContent={(expand)=>(
        <ConfigNavRail
          side={railSide}
          sections={RECORD_NAV_SECTIONS}
          available={secAvailable}
          active={secTab}
          onSelect={(id)=>{ setSecTab(id); expand(); }}
          collapsed
          onToggleCollapse={expand}
        />
      )}
      onClose={() => { setSetupSectionId(null); }}
    >
          <div className={"flex flex-1 min-h-0 overflow-hidden"+(railSide==='right'?" flex-row-reverse":"")}>
            {/* T1327: the shared ConfigNavRail. This panel held the LAST hand-rolled
                copy of it -- T1324 merged the one in WidgetInspector, and this one
                was written as "a literal copy of the sibling pattern on purpose",
                which stopped being true the moment the sibling became the shared
                component. Availability keeps the rule this panel always had:
                REC_NAV_AVAILABLE.section, minus visible_when outside a record
                layout (a form section carrying a condition would need the
                submit-time cascade T727/T947 built for field widgets). */}
            <ConfigNavRail
              side={railSide}
              sections={RECORD_NAV_SECTIONS}
              available={secAvailable}
              active={secTab}
              onSelect={setSecTab}
              collapsed={setupNavCollapsed}
              onToggleCollapse={() => { const n=!setupNavCollapsed; setSetupNavCollapsed(n); writeRaw('recNavCollapsed',String(n)); }}
            />
            <div className="flex-1 overflow-y-auto px-4 py-3 min-w-0">
              <div className="space-y-3">
                {secTab==='display' && (<>
                  {isRecord && viewPicker?.tabs.length > 1 && (viewPicker.locked
                    ? <p className="text-xs text-fg-muted leading-snug">This is the only section of its view. A view needs at least one section, so it cannot move.</p>
                    : <PickerRow label="View">
                        <MiniSelect value={viewPicker.value} title="The view (tab) this section is on"
                          onChange={id => viewPicker.onMove(setupSectionId, id)}
                          options={viewPicker.tabs.map(v => ({ value: v.id, label: v.label || 'Unnamed view' }))} />
                      </PickerRow>)}
                  <CommonFields c={editingSec.header} ch={p => patchSectionHeader(setupSectionId, p)} />
                  {/* T1075: appearance only -- the PDF block and the filter
                      dropdowns that used to stack under it have their own tabs. */}
                  <SectionHeaderCfg c={editingSec.header} ch={p => patchSectionHeader(setupSectionId, p)} />
                </>)}
                {secTab==='visibility' && (
                  <VisibilityTab c={editingSec.header ?? {}} ch={p => patchSectionHeader(setupSectionId, p)} noun="section" ownerHide={isRecord} />
                )}
                {/* T1074: the condition moved out of the Access tab into its own.
                    Record layouts only -- a FORM section carrying a condition
                    would need the submit-time cascade to its fields that
                    T727/T947 built for field widgets, so the tab is filtered out
                    of the rail there rather than rendered dead. */}
                {secTab==='visible_when' && isRecord && (
                  <SectionVisibleWhenCfg header={editingSec.header ?? {}}
                    ch={p => patchSectionHeader(setupSectionId, p)}
                    tableId={tableId} schemaMap={schemaMap} sectionId={setupSectionId} />
                )}
                {secTab==='buttons' && (
                  <ButtonList list={editingSec.header?.buttons ?? []} onListChange={next => patchSectionHeader(setupSectionId, { buttons: next })} meta={{ tableId, widgetId: setupSectionId, isSection: true, isRecord: true, canCondition: isRecord }}
                    owner={editingSec.header ?? null} onOwnerPatch={p => patchSectionHeader(setupSectionId, p)} />
                )}
                {/* T1047 S1: badges live on the section HEADER, next to buttons,
                    because the header is the only part of a section that renders
                    while the section is collapsed. */}
                {secTab==='badges' && (
                  <BadgeList list={editingSec.header?.badges ?? []} onListChange={next => patchSectionHeader(setupSectionId, { badges: next })} tableId={tableId} />
                )}
                {/* T1075 S3: a runtime control, hence the `user_filters` slot
                    rather than the designer-baseline `filters` one.
                    T1142: the same shared tab a data widget mounts (tabs +
                    dropdowns + persistence + role gates), pinned to one source
                    table per section. Record layouts have no cascade runtime yet
                    -- the bar mounts only where the host supplies the reporter
                    (page canvas) -- so what is configured here is stored and
                    editable, exactly as it was before this ticket. */}
                {secTab==='user_filters' && (
                  <SectionUserFiltersCfg c={editingSec.header ?? {}} ch={p => patchSectionHeader(setupSectionId, p)} sectionId={setupSectionId} />
                )}
                {/* T1075 S3: isRecord + tableId + rowId travel with the PDF block
                    (they pick the recordSection scope and resolve the file-name
                    template), which is why they left the SectionHeaderCfg call
                    above rather than staying behind unused. T741 S5.
                    MIND THE SHORTHAND: T1074 landed a component prop also named
                    `isRecord` (false for form designers), but the bare attribute
                    below is JSX shorthand for `true` -- it does NOT forward that
                    prop. Kept literal on purpose: 'recordSection' is the scope
                    this call has always passed. Whether a FORM section should
                    resolve to plain 'section' scope instead is a real question
                    and a behaviour change, so it belongs to its own ticket, not
                    to a relocation commit. */}
                {secTab==='interactions' && (
                  <SectionPdfCfg c={editingSec.header ?? {}} ch={p => patchSectionHeader(setupSectionId, p)} isRecord tableId={tableId} rowId={rowId} />
                )}
              </div>
            </div>
          </div>
    </SetupWindow>
  );
}
