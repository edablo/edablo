// SPDX-License-Identifier: AGPL-3.0-or-later
import { useMemo, useState } from 'react';
// components/recordDesigner/WidgetInspector.jsx
// T81 S7 (AUD-13 finish): the record-designer widget settings panel (WCP-style
// nav rail + per-type Display/Visibility/Buttons sections), relocated 1:1 from
// RecordLayoutDesigner.jsx. T309: the frame is the shared SetupWindow shell
// (float / dock-left / dock-right, per-user geometry). Pure presentation:
// all state and mutators stay in the designer and arrive as props.
import { writeRaw } from '../../utils/storage';
import { Check, ClipboardCopy } from 'lucide-react';   // T1220: AlertTriangle left with the field tombstone it belonged to
import SetupWindow from '../SetupWindow';
import ConfirmDelete from '../ConfirmDelete';
import IconDisplay from '../IconDisplay';
import { F, LockedTableRow, Seg, RolePicker, ToggleRow } from '../widgetConfig/PanelPrimitives';
import { HelpNote } from '../../help/HelpText';   // T1349: signature.mode
import { FRow } from '../widgetConfig/CommonFields';
import { resolveFieldHeightMode, fieldHeightModePatch } from '../../utils/textSizes';   // T1330
import { resolveTokens } from '../../utils/composeText';   // T1329
import { escapeInlineMd } from '../../utils/inlineMd';   // T2385
import { cellText } from '../../utils/cellText';   // T2649: the preview reads a value like the Text widget does
import { makeRecordLookup } from '../../utils/fieldTokenFormat';   // T1329
import SearchableSelect from '../SearchableSelect';
import useSetupIssues from '../../hooks/useSetupIssues';   // T1276
import { flattenForPanel } from '../widgetConfig/envelopeMachinery';
import FilterControl from '../FilterControl';
import StatTileConfig from '../../widgets/StatTile/Config';
import { CommonFields, SectionHeaderCfg, SectionPdfCfg, SectionUserFiltersCfg, VisibilityTab, FieldWidgetDisplayCfg, FieldDataCfg, FieldTitleFrameCfg, FormVisibleWhenCfg, StatTileDisplayCfg, ColorsTab } from '../widgetConfig/DisplayTabs';   // T1075; T1220: the field widget's three tabs
import { InteractionsTab } from '../widgetConfig/InteractionsTab';
import { ButtonList } from '../widgetConfig/ButtonsTab';
import LinkedWidgetConfig from '../widgetConfig/LinkedWidgetConfig';
import WidgetVisibleWhenCfg from '../widgetConfig/WidgetVisibleWhenCfg';   // T1141 S2
import { RECORD_WIDGET_TYPES } from '../../widgets/recordWidgets/registry';
import TabsConfig from './TabsConfig';
import LinkedDisplayBar from './LinkedDisplayBar';
import ConfigNavRail from '../widgetConfig/ConfigNavRail';   // T1324: one rail, not a twin
import { RECORD_NAV_SECTIONS } from './constants';
import { recNavAvailable } from './navAvailability';
import StatWidgetSetup from './StatWidgetSetup';   // T1531: seam, sized for two chapters (see that file)
import StepperWidgetSetup from './StepperWidgetSetup';   // T1531: the second chapter that seam made room for

export default function WidgetInspector({
  setupWidget, setupId, zIndex,
  setupNavCollapsed, setSetupNavCollapsed,
  setupSection, setSetupSection,
  justCopied, copyWidget,
  removeWidget, setSetupId,
  patchConfig, schemaMap,
  fieldOpts, linkFieldOpts,
  linkedEditViewId, setLinkedEditViewId,
  snapshot, updateWidget, setTouched,
  isForm, publicOptIn = true, tableId, tableName = null, formFieldIds,
  sampleRecord = null,   // T1329: the designer's live row, for the token preview
}) {
  // T678 bugfix: LinkedDisplayBar seeds a fresh envelope and must stamp the
  // link target table into shared.tableId (a null there makes LinkedWidgetConfig
  // reject the whole envelope). Resolved the same way LinkedWidgetConfig does:
  // direct link first, lookup-of-link fallback.
  // T750: resolved for BOTH widget types -- the bar now also renders on a `field`
  // widget (it is what converts one into a view), so it needs the target table
  // there too, before any conversion has happened.
  // T1276: which setup chapters of THIS widget hold a reference to a deleted
  // field. The config a chapter edits is the FLAT one, so a linked widget is
  // flattened here the way its panel flattens it -- the active view's typeConfig
  // over the widget config -- otherwise the pivot's own settings (the case that
  // started this) would be invisible to the scan while visible in the tabs.
  const _scanCfg = useMemo(() => {
    const cfg = setupWidget?.config || {};
    const env = cfg.envelope;
    if (env && Array.isArray(env.views) && env.views.length) {
      const i = Math.max(0, env.views.findIndex(x => x.viewId === linkedEditViewId));
      // flattenForPanel, NOT a hand-rolled merge of typeConfig. Sort and
      // grouping are HOISTED to the view (`view.sort` -> `setupSort`), so a
      // typeConfig-only spread silently drops exactly the two chapters this
      // dot exists to mark -- measured: the rail stayed blank on a widget the
      // Health Center was reporting a dead Sort reference for. The `config`
      // shim keeps `visibleWhen`, which flattenForPanel reads off the widget.
      return { ...cfg, ...flattenForPanel({ ...env, config: cfg }, i),
               tableId: (env.shared && env.shared.tableId) ?? cfg.tableId ?? tableId };
    }
    return { ...cfg, tableId: cfg.tableId ?? tableId };
  }, [setupWidget, linkedEditViewId, tableId]);
  const setupIssues = useSetupIssues({ config: _scanCfg, tableId: _scanCfg.tableId, enabled: true });

  // T1324: SetupWindow is the only thing that knows which screen edge the panel
  // hugs, and it reports it through onFrameChange. Without this the rail cannot
  // mirror -- which is the whole bug: the shared rail had `side` since T1296 and
  // nobody here was listening.
  // The same prop also restores the minimise button: SetupWindow renders it only
  // as `{railContent && ...}`, so a panel that passes none simply has none.
  const [frame, setFrame] = useState({ railed: false, side: 'left' });
  const railSide = frame.side;

  const _linkField = schemaMap?.[setupWidget?.config?.fieldId] ?? null;
  const linkedTableId = _linkField?.link_row_table_id ?? _linkField?.lookup_link_target_table_id ?? null;
  const isLinkField = ['LinkToAnotherRecord', 'Links'].includes(_linkField?.uidt) || _linkField?.lookup_link === true;
  const viewsBar = (
    <LinkedDisplayBar
      setupWidget={setupWidget} setupId={setupId}
      linkedEditViewId={linkedEditViewId} setLinkedEditViewId={setLinkedEditViewId}
      snapshot={snapshot} updateWidget={updateWidget} setTouched={setTouched} setSetupSection={setSetupSection}
      relatedTableId={linkedTableId}
    />
  );
  return (
    <SetupWindow
      storageKey="setupWin:recordDesigner"
      defaultMode="dock-left"
      zIndex={zIndex}
      icon={<IconDisplay iconName={RECORD_WIDGET_TYPES[setupWidget.type]?.icon} size={14} />}
      title={<span className="text-xs font-semibold text-fg">{(RECORD_WIDGET_TYPES[setupWidget.type]?.label) || setupWidget.type} settings</span>}
      actions={<>
            <button onClick={() => copyWidget(setupId)}
              title={justCopied === setupId ? "Copied — paste from any + menu" : "Copy to clipboard (paste from any + menu)"}
              className={justCopied === setupId ? "text-green-600" : "text-fg-faint hover:text-accent"}>
              {justCopied === setupId ? <Check size={14} /> : <ClipboardCopy size={14} />}
            </button>
            <ConfirmDelete
              variant="icon"
              resetKey={setupId}
              onConfirm={() => removeWidget(setupId)}
            />
      </>}
      onFrameChange={setFrame}
      railContent={(expand)=>(
        <ConfigNavRail
          side={railSide}
          sections={RECORD_NAV_SECTIONS}
          available={recNavAvailable(setupWidget, linkedEditViewId, schemaMap, isForm)}
          active={setupSection}
          issues={setupIssues}
          onSelect={(id)=>{ setSetupSection(id); expand(); }}
          collapsed
          onToggleCollapse={expand}
        />
      )}
      onClose={() => { setSetupId(null); }}
    >
          {/* T1079: the view picker sat here as a bar above the rail.
              T1080 (the maintainer): it is a normal tab now -- see the `views` render
              site below. Nothing is hoisted above the rail any more, so the two
              panels open with the same shape. */}
          <div className={"flex flex-1 min-h-0 overflow-hidden"+(railSide==='right'?" flex-row-reverse":"")}>
            {/* T1324: the rail is ConfigNavRail now. This panel used to carry a
                hand-rolled TWIN of it, and that is precisely why T1296's `side`
                and SetupWindow's minimise button never reached the record
                designer: a fix to the shared rail cannot travel to a copy.
                T273/T823: availability stays recNavAvailable -- for a linked
                widget the per-view sections depend on the ACTIVE view's type,
                and the designer's keep-the-tab effect must get the same answer
                as the rail, which the static superset does not give. */}
            <ConfigNavRail
              side={railSide}
              sections={RECORD_NAV_SECTIONS}
              available={recNavAvailable(setupWidget, linkedEditViewId, schemaMap, isForm)}
              active={setupSection}
              issues={setupIssues}
              onSelect={setSetupSection}
              collapsed={setupNavCollapsed}
              onToggleCollapse={() => { const n=!setupNavCollapsed; setSetupNavCollapsed(n); writeRaw('recNavCollapsed',String(n)); }}
            />
            <div className="flex-1 overflow-y-auto px-4 py-3 min-w-0">
              <div className="space-y-3">
              {/* Linked widget: source picker section. T750: the view list moved
                  out of here into Display -- one home for "how does this render",
                  next to the settings of the view you just picked. T1078: the tab
                  is `data` now, not `linked_field` -- picking the link IS picking
                  this widget's source, which is what the page panel calls Data
                  Source. The inner LinkedWidgetConfig section prop stays "field":
                  that is ITS OWN section vocabulary, not the nav rail's. */}
              {/* T1220 S1: the `field` widget's source. Same tab, same question as
                  the linked widget above it -- only the thing you point at differs
                  (a column instead of a link), which is exactly the argument T1078
                  used to fold `linked_field` into `data`. */}
              {setupSection==='data' && setupWidget.type==='field' && (
                <FieldDataCfg c={setupWidget.config ?? {}} ch={partial => patchConfig(setupId, partial)}
                  schemaMap={schemaMap} isForm={isForm} publicOptIn={publicOptIn} tableId={tableId} formFieldIds={formFieldIds}
                  fieldOpts={fieldOpts} hostTableLabel={tableName} />
              )}
              {setupSection==='data' && setupWidget.type==='linked' && (
                <LinkedWidgetConfig parentTableId={tableId} config={setupWidget.config??{}} schemaMap={schemaMap} linkFieldOpts={linkFieldOpts} onPatch={(p)=>patchConfig(setupId,p)} section="field"/>
              )}
              {/* T1032 (the maintainer 2026-08-16): the stat tile's source lives in the
                  same section as the linked widget's — Display keeps only how the
                  number looks. */}
              {/* T1305: the signature's Data tab -- which attachment column
                  receives the PNG, and whether a new signature replaces the
                  last one or is appended to the field. */}
              {setupSection==='data' && setupWidget.type==='signature' && (() => {
                const attOpts = Object.entries(schemaMap ?? {})
                  .filter(([, f]) => f && f.uidt === 'Attachment' && !f.attachment_lookup)
                  .map(([k, f]) => ({ value: String(k), label: f.title }));
                const cfg = setupWidget.config ?? {};
                return (<>
                  <F label="Attachment field">
                    <SearchableSelect value={String(cfg.fieldId ?? '')} onChange={v => patchConfig(setupId, { fieldId: v })}
                      options={attOpts} placeholder="Search attachment field" />
                  </F>
                  {attOpts.length === 0 && <p className="text-xs text-fg-faint italic px-1">This table has no attachment column yet -- add one in Raw Data, the PNG needs a place to live.</p>}
                  <F label="A new signature">
                    <SearchableSelect value={cfg.mode === 'append' ? 'append' : 'replace'} onChange={v => patchConfig(setupId, { mode: v })}
                      options={[{ value: 'replace', label: 'replaces the previous one' }, { value: 'append', label: 'is added next to the previous ones' }]} />
                    {cfg.mode !== 'append' && <HelpNote id="signature.mode" />}
                  </F>
                  <F label="Pen width (px)">
                    <input type="number" min={1} max={8} step={0.2} value={cfg.penWidth ?? 2.2} onChange={e => patchConfig(setupId, { penWidth: Number(e.target.value) || 2.2 })}
                      className="w-24 h-7 rounded-lg border border-line bg-surface px-2 text-xs text-fg focus:border-accent focus:outline-none" />
                  </F>
                  <div className="px-1">{/* T1751: the badge is the LOCAL role axis the field widget's twin toggle has had since T1367 -- the hint says the field's GLOBAL edit roles apply, and could not say "and only these roles HERE" */}
                    <ToggleRow label="Viewers may sign" hint="Off = the stored signature is shown, the pad is not. Field-level edit roles still apply." on={cfg.editable !== false} set={v => patchConfig(setupId, { editable: v })}
                      aux={cfg.editable !== false && <RolePicker title="Roles that can sign here" value={cfg.editablePerms} onChange={np => patchConfig(setupId, { editablePerms: np })} />} />
                  </div>
                </>);
              })()}
              {setupSection==='data' && setupWidget.type==='stat' && (() => {
                const st = setupWidget.config?.stat ?? {};
                const chSt = (p) => patchConfig(setupId, { stat: { ...st, ...p } });
                // T1032 S3: host link fields enriched with their target table, so a
                // multi source can offer only the links that point AT its table.
                const statHostLinkOpts = (linkFieldOpts ?? [])
                  .filter(o => o.value !== '' && o.value != null)
                  .map(o => {
                    const f = schemaMap?.[o.value];
                    return { value: String(o.value), label: o.label, targetTableId: f?.link_row_table_id ?? f?.lookup_link_target_table_id ?? null };
                  })
                  .filter(o => o.targetTableId != null);
                return (<>
                  <F label="Linked field">
                    <SearchableSelect
                      value={String(setupWidget.config?.fieldId ?? '')}
                      onChange={v => patchConfig(setupId, { fieldId: v })}
                      options={linkFieldOpts.map(o => (o.value === '' ? o : { ...o, value: String(o.value) }))}
                      placeholder="Search link field"
                    />
                  </F>
                  {/* Page parity (the maintainer 2026-08-17): the Field section is the record's
                      Data tab — type / field / number format live HERE, Display keeps
                      appearance only. */}
                  {linkedTableId != null ? (<>
                    {/* T1220 S1: the locked source is SHOWN, greyed, not hidden.
                        StatTileConfig skips its own Table row when locked, which
                        left the tile's Data tab silent about what it aggregates --
                        the same absence-carries-two-meanings problem the field
                        widget had one tab over. */}
                    <LockedTableRow tableId={linkedTableId} label="Aggregates"
                      reason="Derived from the link field above — the rows this tile counts." />
                    <StatTileConfig c={st} ch={chSt} lockedTableId={linkedTableId} hostLinkFieldOpts={statHostLinkOpts} hostTableId={tableId} />
                  </>
                  ) : (
                    <p className="text-xs text-fg-faint italic px-1">The tile aggregates the rows this link points at — pick a link (or lookup-of-link) field first.</p>
                  )}
                </>);
              })()}
              {/* T1032 (the maintainer): page-WCP parity — the SAME rail tabs mounting the
                  SAME components, not a re-make. Colors = the page ColorsTab;
                  Interactions = the page InteractionsTab (onClick + role perms +
                  statJump). Drill-list columns are NOT configured here — the
                  list view they open owns its columns (the maintainer 2026-08-17). */}
              {setupSection==='colors' && setupWidget.type==='stat' && (
                <ColorsTab
                  c={setupWidget.config?.stat ?? {}}
                  ch={(p)=>patchConfig(setupId,{ stat: { ...(setupWidget.config?.stat??{}), ...p } })}
                  widgetType="stat" />
              )}
              {setupSection==='interactions' && setupWidget.type==='stat' && (
                <InteractionsTab
                  c={setupWidget.config?.stat ?? {}}
                  ch={(p)=>patchConfig(setupId,{ stat: { ...(setupWidget.config?.stat??{}), ...p } })}
                  widgetType="stat" />
              )}
              {/* Linked widget: designer filter (shared.developerFilter, one per widget -- not per view) */}
              {setupSection==='filters' && setupWidget.type==='linked' && (
                <LinkedWidgetConfig parentTableId={tableId} config={setupWidget.config??{}} schemaMap={schemaMap} linkFieldOpts={linkFieldOpts} onPatch={(p)=>patchConfig(setupId,p)} section="filters"/>
              )}
              {/* T1032 stat widget: the tile's own filter, ANDed onto the record
                  scope server-side (target-table conditions, e.g. "Date is within
                  this month"). Needs the link target resolved first. */}
              {setupSection==='filters' && setupWidget.type==='stat' && (
                linkedTableId != null ? (
                  <F label="Tile filter">
                    <FilterControl tableId={linkedTableId} sourceTableId={tableId} value={setupWidget.config?.stat?.filters}
                      onChange={(v)=>patchConfig(setupId,{ stat: { ...(setupWidget.config?.stat??{}), filters: v } })} />
                  </F>
                ) : (
                  <p className="text-xs text-fg-faint italic px-1 py-2">Pick a link field first (Display section).</p>
                )
              )}
              {/* Linked widget: per-view sub-sections (columns/grouping/levels/sort/user_filters/colors) */}
              {['columns','metrics','grouping','levels','sort','user_filters','colors','interactions','view_display'].includes(setupSection) && setupWidget.type==='linked' && (
                <LinkedWidgetConfig parentTableId={tableId} config={setupWidget.config??{}} schemaMap={schemaMap} linkFieldOpts={linkFieldOpts} onPatch={(p)=>patchConfig(setupId,p)} section="per-view" activeTab={setupSection} editViewId={linkedEditViewId} onSelectEditView={setLinkedEditViewId}/>
              )}
              {/* T1053 S8: the stat tile's appearance follows the page panel into
                  View display. See the note in the Display block below for why this
                  reverses a decision recorded there. */}
              {/* T1220 S2: how the value is drawn -- the slot every other widget
                  type has used for this since T1048/T1053. */}
              {setupSection==='view_display' && setupWidget.type==='field' && (
                <FieldWidgetDisplayCfg c={setupWidget.config ?? {}} ch={partial => patchConfig(setupId, partial)}
                  schemaMap={schemaMap} isForm={isForm} tableId={tableId} />
              )}
              {/* T1220 S3: the link picker's row shape, AI suggest and the card
                  builder describe how the picking DIALOG looks -- appearance, not
                  title. They sat in Title & frame for a parity reason (T753: the
                  control must not jump when the widget flips between `field` and
                  `linked`), and that reason is honoured by moving BOTH modes at
                  once: the field arm is inside FieldWidgetDisplayCfg above. */}
              {setupSection==='view_display' && setupWidget.type==='linked' && !isForm && (
                <LinkedWidgetConfig parentTableId={tableId} config={setupWidget.config??{}} schemaMap={schemaMap} linkFieldOpts={linkFieldOpts} onPatch={(p)=>patchConfig(setupId,p)} section="link-picker"/>
              )}
              {setupSection==='view_display' && setupWidget.type==='stat' && (() => {
                const st = setupWidget.config?.stat ?? {};
                const chSt = (p) => patchConfig(setupId, { stat: { ...st, ...p } });
                return <StatTileDisplayCfg c={st} ch={chSt} />;
              })()}
              {setupSection==='display'&&(<>
            {/* T1220: Title & frame is the shared block and nothing else, for
                every widget type. The tombstone and the field picker went to Data
                Source with the source they describe; the value metrics, the write
                toggle and the link controls went to Display. */}
            {setupWidget.type === 'field' && (
              <FieldTitleFrameCfg c={setupWidget.config ?? {}} ch={partial => patchConfig(setupId, partial)} schemaMap={schemaMap} />
            )}
            {setupWidget.type === 'section_header' && (<>
              <CommonFields c={setupWidget.config ?? {}} ch={partial => patchConfig(setupId, partial)} />
              <SectionHeaderCfg c={setupWidget.config ?? {}} ch={partial => patchConfig(setupId, partial)} />

            </>)}
            {setupWidget.type === 'text' && (<>
              {/* T1317: the record's fields, so the description can compose
                  {{field_N | unique | sort}} -- this is the one host with a row. */}
              <CommonFields key={setupId} c={setupWidget.config ?? {}} ch={partial => patchConfig(setupId, partial)} aiTableId={isForm ? null : tableId}
                tokenFields={Object.entries(schemaMap ?? {}).filter(([,f]) => f?.title).map(([k,f]) => ({ key:k, title:f.title }))}
                tokenPreview={sampleRecord ? (txt => resolveTokens(txt, makeRecordLookup(sampleRecord, schemaMap), { escape: escapeInlineMd, scalarText: cellText })) : null} />
              {/* T1330: the field widgets' Height contract (T267), verbatim -- Auto
                  (default) grows to the composed copy, Fixed keeps the grid h and
                  clips; a height drag on the canvas flips Auto -> Fixed, this row
                  is the way back. */}
              <FRow label="Height">
                <Seg value={resolveFieldHeightMode(setupWidget.config ?? {})}
                  onChange={v => patchConfig(setupId, fieldHeightModePatch(v))}
                  options={[{ value: 'auto', label: 'Auto' }, { value: 'fixed', label: 'Fixed' }]} />
              </FRow>

            </>)}
            {setupWidget.type === 'linked' && !isForm && (<>
              {/* T1079: the views bar used to open this block. It now renders
                  above the rail (hoisted site near the top of the panel), because
                  picking a view is a SCOPE switch -- it decides which per-view
                  tabs exist at all -- not a setting that belongs inside one of
                  the tabs it controls. Same slot ViewTabsBar occupies in WCP. */}
              {/* T678 bugfix: this per-view instance missed editViewId, so the
                  Display section always edited views[0] ("This view: List")
                  regardless of the view picked in the views bar. */}
              <LinkedWidgetConfig parentTableId={tableId} config={setupWidget.config??{}} schemaMap={schemaMap} linkFieldOpts={linkFieldOpts} onPatch={(p)=>patchConfig(setupId,p)} section="per-view" activeTab="display" editViewId={linkedEditViewId} onSelectEditView={setLinkedEditViewId}/>
            </>)}
            {/* T1032: record-bound stat tile. Binding = a link (or lookup-of-link)
                field on the host table; the tile itself is the page StatTile with
                the source table locked to the link target, so StatTileConfig is
                reused verbatim in its locked mode (no Table picker, no Multi). */}
            {setupWidget.type === 'stat' && <StatWidgetSetup setupWidget={setupWidget} setupId={setupId} patchConfig={patchConfig} linkedTableId={linkedTableId} />}
            {setupWidget.type === 'stages' && <StepperWidgetSetup setupWidget={setupWidget} setupId={setupId} patchConfig={patchConfig} fields={Object.values(schemaMap || {})} tableId={tableId} />}
            {setupWidget.type === 'tabs' && (
              <div className="col-span-2"><TabsConfig config={setupWidget.config ?? {}} schemaMap={schemaMap} linkFieldOpts={linkFieldOpts} onPatch={(partial) => patchConfig(setupId, partial)} /></div>
            )}
            {setupWidget.type === 'buttons' && (
              <div className="col-span-2"><ButtonList list={setupWidget.config?.buttons ?? []} owner={setupWidget.config} onOwnerPatch={p => patchConfig(setupId, p)} meta={{ tableId, widgetId: setupId, isRecord: true, canCondition: !isForm }} /></div>
            )}
            {(setupWidget.type === 'history' || setupWidget.type === 'comments') && (
              <CommonFields c={setupWidget.config ?? {}} ch={partial => patchConfig(setupId, partial)} />
            )}
              </>)}
              {setupSection==='visible_when'&&(
                /* T1141 S2: the perpendicular gate, next to Access and never
                   inside it. Access asks WHO may see the widget and is enforced
                   server-side since T1141 S7; this asks whether THIS record has
                   anything to say through it, and is presentation only. They
                   multiply -- a role that fails Access never sees the widget
                   whatever the condition answers, and a condition never grants
                   anything to anybody. Same split, same reasoning and same two
                   icons the section rail got in T1074. */
                /* T1221: ONE key, `config.visibleWhen`, so ONE editor -- chosen by
                   context. A form field's builder used to sit inside Title & frame
                   while THIS tab mounted the record/stat editor over the same key,
                   in a vocabulary a form cannot execute (it aggregates over linked
                   rows, and a form has no mounted record). recNavAvailable drops
                   this tab on a form for every other widget type. */
                isForm && setupWidget.type==='field' ? (
                  <FormVisibleWhenCfg c={setupWidget.config??{}} ch={partial=>patchConfig(setupId,partial)}
                    schemaMap={schemaMap} formFieldIds={formFieldIds} tableId={tableId}/>
                ) : (
                <WidgetVisibleWhenCfg config={setupWidget.config??{}}
                  ch={partial=>patchConfig(setupId,partial)}
                  tableId={tableId} schemaMap={schemaMap} widgetId={setupId}/>
                )
              )}
              {setupSection==='visibility'&&(
                /* T1141 S5 (the maintainer's screenshot, 2026-08-23): this used to be a
                   dead end -- a paragraph saying field visibility is global,
                   with nowhere to go but the field editor. That was true about
                   the FIELD and wrong about the WIDGET. A field's roleAccess
                   answers "who may ever read this column, anywhere"; this
                   answers "who sees this widget in this layout", and the two are
                   different questions. Leaving only the first meant a designer
                   could restrict every widget on the canvas EXCEPT the ones
                   showing fields, which is most of them.
                   The chips are enforced: _widget_perms reads config.visibleTo
                   for every widget type regardless, so T1141 S7's gate and S9's
                   payload strip already covered these two -- only the editor was
                   missing. */
                <div className="space-y-2">
                  <VisibilityTab c={setupWidget.config??{}} ownerHide={!isForm} ch={partial=>patchConfig(setupId,partial)}/>
                  {['field', 'linked'].includes(setupWidget.type) && (
                    <p className="text-xs text-fg-faint leading-relaxed">
                      This narrows only. The field's own role access still applies underneath — a role excluded there
                      gets an empty, layout-reserving slot here whatever you set, and hiding the widget for a role the
                      field allows is what this control adds. Set the field's own access with <span className="font-medium text-fg-2">Edit field</span> (right-click the column header in a table view).
                    </p>
                  )}
                </div>
              )}
              {setupSection==='buttons' && ['section_header','text'].includes(setupWidget.type) && (
                <div className="col-span-2"><ButtonList list={setupWidget.config?.buttons ?? []} owner={setupWidget.config} onOwnerPatch={p => patchConfig(setupId, p)} meta={{ tableId, widgetId: setupId, isRecord: true, canCondition: !isForm }} /></div>
              )}
              {/* T1075 S3: the record designer's section_header gets the same two
                  tabs as its page twin (WidgetConfigPanel) and as the section
                  CONTAINER panel (SectionInspector). All three mount the same two
                  components, so the section's PDF settings and filter dropdowns
                  cannot drift apart between the three places they are reachable
                  from. The stat arm above already claims 'interactions' for its
                  own InteractionsTab, hence the widget-type guard here. */}
              {/* T1080: the Views tab -- the same ViewTabsBar the page panel
                  mounts, wrapped by LinkedDisplayBar for the List base row and
                  the field <-> linked conversion. T908: not on a form, where the
                  widget has no host row to relate anything to and List is the
                  only mode. */}
              {setupSection==='views' && !isForm && (setupWidget.type === 'linked' || (setupWidget.type === 'field' && isLinkField)) && viewsBar}
              {setupSection==='user_filters' && setupWidget.type==='section_header' && (
                <div className="col-span-2"><SectionUserFiltersCfg c={setupWidget.config ?? {}} ch={partial => patchConfig(setupId, partial)} sectionId={setupId} /></div>
              )}
              {setupSection==='interactions' && setupWidget.type==='section_header' && (
                <div className="col-span-2"><SectionPdfCfg c={setupWidget.config ?? {}} ch={partial => patchConfig(setupId, partial)} /></div>
              )}
              </div>
            </div>
          </div>
    </SetupWindow>
  );
}
