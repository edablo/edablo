// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/SectionHeader/index.jsx
// Full-width group separator — injected props: isCollapsed, onToggle from InterfaceCanvas.
import { ChevronDown } from 'lucide-react';
import RecordButtonStrip from '../../components/RecordButtonStrip';
import PdfButton from '../../components/PdfButton';   // T741 S3/S4: per-section export
import { pdfFromSection } from '../../utils/pdfConfig';   // T755 S1: one reader for the settings
import UserFilterBar from '../../components/UserFilterBar';
import SectionBadges from './SectionBadges';
import SectionTitle from './SectionTitle';   // T1964: title column + its tooltips   // T1047 S1: aggregate pills that survive collapse
import { getBrFields } from '../../api/baserow';
import useUserFilters from '../../hooks/useUserFilters';   // T1142: the SHARED curated-filter layer
import usePrintFilterLabel from '../../hooks/usePrintFilterLabel';   // T1142 S8: the printout's context line
import { useAuth } from '../../context/AuthContext';
import { canSeeByPerms } from '../../utils/roles';   // T824: role gate on the export button
import { PageIdContext } from '../../context/PageIdContext';
import { useState, useEffect, useContext } from 'react';
import { useTranslation } from 'react-i18next';

export default function SectionHeader({ config = {}, isCollapsed = false, onToggle, openOnTitle = true, record, tableId, rowId, layoutId = null, recordWidgetId = null, widgetId = null, onSectionFilters = null, designPreview = false }) {
  const { t: tc } = useTranslation('common');   // T2295: chrome labels
  const {
    title = 'Section',
    titleMode = 'visible',
    description = '',
    descriptionMode = 'visible',
    align = 'left',
    headingSize = 'sm',
    titleIcon = null,
    descriptionIcon = null,
  } = config;
  const pageId = useContext(PageIdContext);

  // T1142: the section's user-filter layer is the SAME layer a data widget has --
  // one hook, one bar, one persistence rule, one role gate. Until this ticket the
  // section carried a private 70-line copy (hooks/useSectionFilters, retired)
  // that had no tabs, no remember/reset mode, no per-dropdown role gate, and a
  // localStorage key scoped to the PAGE rather than the user -- so switching
  // accounts in one browser carried the previous user's pick across.
  //
  // This component is the reason the convergence is possible at all: it is the
  // only PER-SECTION component on the runtime path (SectionedCanvas renders its
  // sections inside a map, where a hook cannot be called), so the state lives
  // here and the derived layers are reported UP for the cascade.
  //
  // widgetKey = the SECTION id (D2). Verified stable on real data: page
  // x_mstje8nzzv4 carries identical section ids in draft/, live/ and two
  // versions/ snapshots -- publish does not mint new ones. Two sections on one
  // page therefore keep independent stored picks, which `pageId` could not do.
  const secSrcTableId = config.filterTableId ?? null;
  const uf = useUserFilters({
    userTabs: config.userTabs ?? [],
    userDropdowns: config.userDropdowns ?? [],
    userTabsEnabled: config.userTabsEnabled,
    userDropdownsEnabled: config.userDropdownsEnabled,
    widgetKey: widgetId,
    defaultTabId: config.defaultTabId ?? null,
    filterPersistence: config.filterPersistence,
  });
  // T755 S1: the section's export settings, resolved by the shared reader.
  const pdfCfg = pdfFromSection(config);
  // T824: the export icon is role-gated like any widget. One gate here covers
  // BOTH worlds this component serves -- page sections and record sections.
  const { user } = useAuth();
  // The cascade is what makes these controls mean anything, so the bar mounts
  // only where the host can carry it: the page canvas passes the reporter, the
  // record-detail canvas does not (and did not before this ticket either -- the
  // old gate was the same, spelled `onSecChange`). Edit mode passes null too, so
  // the designer sees unfiltered data and clicks reach the config panel.
  const cascadeOn = typeof onSectionFilters === 'function' && !!widgetId;
  // T1942: in the Designer the bar is SHOWN but inert. The maintainer could not see how
  // his section filters lay out until he switched to Live, while a widget's bar
  // has always been visible in the Designer. `designPreview` only draws it: the
  // reporter stays null (cascadeOn false), so the data below stays unfiltered,
  // and the wrapper drops pointer events, so a click lands on the header and
  // opens the section config exactly as before.
  const showSecBar = (cascadeOn || (designPreview && !!widgetId))
    && ((uf.visibleUserTabs?.length ?? 0) > 0 || (uf.visibleUserDropdowns?.length ?? 0) > 0);
  const [secFieldOptions, setSecFieldOptions] = useState({});
  useEffect(() => {
    // D1: ONE table for the whole block, so this is one fetch instead of the old
    // per-entry fan-out.
    if (!showSecBar || !secSrcTableId) return undefined;
    let alive = true;
    getBrFields(secSrcTableId).then(r => {
      if (!alive) return;
      const map = {};
      (r?.fields ?? []).forEach(f => {
        if (f.options?.length) map[f.id] = f.options.map(o => typeof o === 'object' ? { title: o.title ?? '', color: o.color ?? null } : { title: String(o), color: null });
      });
      setSecFieldOptions(map);
    }).catch(() => {});
    return () => { alive = false; };
  }, [showSecBar, secSrcTableId]);

  // Report the derived layers up for the cascade. Keyed on the CONTENT rather
  // than on array identity: useUserFilters memoises both, but the reporter has to
  // survive a plain re-render of this header without firing, or the page store
  // and this component would ping-pong (the store's own equality bail is the
  // second half of that guard -- see hooks/useSectionCascade).
  const secCondKey = JSON.stringify(uf.dropdownConditions ?? []);
  const secTabKey  = JSON.stringify(uf.activeTabFilters ?? null);
  useEffect(() => {
    if (!cascadeOn) return;
    onSectionFilters(widgetId, {
      tabFilters: uf.activeTabFilters ?? null,
      conditions: uf.dropdownConditions ?? [],
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [cascadeOn, onSectionFilters, widgetId, secCondKey, secTabKey]);

  // T1142 S8: T743, one level up. The section's WHERE reaches the printed rows
  // through every widget it governs (extraFilters -> effectiveFilters -> the
  // registered print state), so a section narrowed to one contractor prints
  // exactly like an unfiltered section over a quiet month -- and until now
  // nothing on paper said which. Registered under the SECTION id; pdf_render
  // prints it under the section title, the same grey line a widget gets.
  usePrintFilterLabel({
    widgetId, enabled: cascadeOn, extraKey: secCondKey,
    userTabs: uf.visibleUserTabs,
    activeTabId: uf.activeTabId,
    userDropdowns: uf.visibleUserDropdowns,
    dropdownValues: uf.dropdownValues,
  });


  const showTitleText = !!(title       && titleMode       === 'visible');
  const showTitleTip  = !!(title       && titleMode       === 'tooltip');
  const showDescText  = !!(description && descriptionMode === 'visible');
  const showDescTip   = !!(description && descriptionMode === 'tooltip');

  // T1964: the filter pills always sit on the LEFT, the way a table widget's
  // dropdown row does. The title block used to be flex-1 at every alignment,
  // so it swallowed the free space even when it rendered nothing (title hidden
  // or empty) and the pills landed against the action buttons.
  // With a VISIBLE title the pills go on their own line UNDER it (the maintainer,
  // 2026-10-21: on one line a long title and the pills crowd each other):
  //   [title .................] ............ [badges][buttons][pdf]
  //   [pills]
  // Without one (hidden, tooltip-only) there is nothing to sit under, so they
  // take the left edge of the row itself rather than open an empty line:
  //   [pills][badges] ......................... [buttons][pdf]
  // A left title is content-width and a spacer carries the free space; a
  // centred or right title still needs the room to be aligned IN, so only then
  // does it fill -- the pills under it stay left (self-start) all the same.
  const titleFills = align === 'center' || align === 'right';
  const stacked = showTitleText && showSecBar && !isCollapsed;
  // the maintainer, 2026-10-21: a RIGHT title would sit flush against the buttons, so
  // there (and only there) the buttons + PDF icon drop to the second line too,
  // right-aligned, with the pills on its left. Left and center keep the buttons
  // on the title line.
  const actionsDown = align === 'right' && showTitleText && !isCollapsed;
  const twoLines = stacked || actionsDown;
  // An empty left title would only add a gap before the pills.
  const hasTitle = showTitleText || showTitleTip || showDescText || showDescTip;
  const secBar = (
    showSecBar && !isCollapsed && (
      <div className={(stacked && !actionsDown ? 'self-start mt-1 min-w-0 max-w-full' : 'shrink min-w-0 max-w-[60%]') + (cascadeOn ? '' : ' pointer-events-none')}
        onMouseDown={cascadeOn ? (e => e.stopPropagation()) : undefined}
        aria-hidden={cascadeOn ? undefined : 'true'}>
        {/* T1142: the SAME composed bar every non-table renderer mounts
            (Chart, Kanban, Gallery, Calendar, Pivot), in its `inline` layout --
            which existed for API stability and had no user until the section
            became one. Tabs and dropdown pills therefore look and behave here
            exactly as they do on a widget, which is the whole point: a user
            learns one control, not two. */}
        <UserFilterBar
          layout="inline"
          userTabs={uf.visibleUserTabs}
          userDropdowns={uf.visibleUserDropdowns}
          allTab={config.allTab ?? null}
          userTabsEnabled={config.userTabsEnabled}
          userDropdownsEnabled={config.userDropdownsEnabled}
          activeTabId={uf.activeTabId}
          setActiveTabId={uf.setActiveTabId}
          dropdownValues={uf.dropdownValues}
          setDropdownValues={uf.setDropdownValues}
          defaultDropValues={uf.defaultDropValues}
          fieldOptions={secFieldOptions}
          tableId={secSrcTableId}
          optionsCtx={{ pageId, widgetId }}
        />
      </div>
    )
  );

  const badgesEl = (
      <SectionBadges
        badges={config.badges}
        pageId={pageId}
        sectionId={widgetId}
        tableId={tableId}
        rowId={rowId}
        isCollapsed={isCollapsed}
        onExpand={onToggle}
      />
  );

  const actions = (
    <>
      {/* T905: action buttons belong to the section's CONTENT, so they go away
          with it. A collapsed header is chevron + title/description + (collapsed)
          only -- same rule the filter bar and the export icon below already follow. */}
      {!isCollapsed && (
        <RecordButtonStrip
          buttons={config.buttons} record={record} tableId={tableId} rowId={rowId}
          layoutId={layoutId} recordWidgetId={recordWidgetId}
          pageId={pageId} widgetId={widgetId}
          barLayout={config}
          className="shrink-0 justify-end"
        />
      )}

      {/* T741 S3/S4: exporting one section is a SECTION SETTING, so the icon lives
          here rather than in a button with an action. One component covers both
          worlds -- given tableId+rowId it prints the record scoped to this section
          (with or without the record header), otherwise the page's section.
          T763: docTitle carries ONLY what the designer typed. The inherited name
          (this section's, plus a timestamp) is composed server-side -- passing the
          section name here made it look like an explicit name and lost the stamp;
          sectionName below is what the server inherits from. */}
      {pdfCfg.enabled && canSeeByPerms(pdfCfg, user) && !isCollapsed && (
        <PdfButton
          sectionId={widgetId}
          record={(tableId != null && rowId != null) ? { tableId, rowId, layoutId } : null}
          includeHeader={tableId != null && rowId != null ? !!pdfCfg.header : null}
          orientation={pdfCfg.orientation}
          colors={pdfCfg.colors}
          docTitle={pdfCfg.filename || null}
          sectionName={title || null}
          title="Print or save this section as PDF"
          className="shrink-0 p-1 rounded-lg text-fg-faint hover:text-fg hover:bg-surface-2 transition-colors print:hidden"
        />
      )}
    </>
  );

  const titleBlock = (
    <SectionTitle title={title} description={description} align={align} headingSize={headingSize}
      titleIcon={titleIcon} descriptionIcon={descriptionIcon} fill={titleFills}
      onOpen={isCollapsed && openOnTitle ? onToggle : undefined}
      showTitleText={showTitleText} showTitleTip={showTitleTip} showDescText={showDescText} showDescTip={showDescTip}>
      {actionsDown ? (
        <div className="self-stretch flex items-center gap-2 mt-1">
          {secBar}
          <div className="flex-1 min-w-0" aria-hidden="true" />
          {badgesEl}
          {actions}
        </div>
      ) : stacked && secBar}
    </SectionTitle>
  );

  // T1964: a second (pill) line needs air below it -- without it the pills sit
  // flush on the section content (the maintainer, 2026-10-21). One-line headers keep
  // their old height.
  return (
    <div data-toolbar className={'w-full h-full flex items-center gap-2 px-2 select-none' + (twoLines ? ' pb-2' : showDescText && !isCollapsed ? ' pb-1.5' : '')}>
      {/* T1468: no toggle, no chevron. The button used to render whether or not
          anything was wired to it -- in a wizard STEP that meant an affordance to
          collapse the only section on screen, leaving a step with nothing but its
          Next button. A control that does nothing still teaches the reader that
          something is collapsible here. */}
      {onToggle && (
        <button
          onMouseDown={e => e.stopPropagation()}
          onClick={e => { e.stopPropagation(); onToggle(); }}
          className="shrink-0 w-6 h-6 flex items-center justify-center rounded-lg hover:bg-surface-2 text-fg-muted hover:text-fg transition-colors"
          title={isCollapsed ? tc('chrome.expandSection') : tc('chrome.collapseSection')}
        >
          <ChevronDown className={`w-4 h-4 transition-transform duration-200 ${isCollapsed ? '-rotate-90' : ''}`} />
        </button>
      )}

      {titleFills ? <>{!stacked && secBar}{titleBlock}</> : <>{hasTitle && titleBlock}{!stacked && secBar}</>}

      {/* T1964: the spacer goes BEFORE the badges, not after -- the maintainer, 2026-10-21:
          next to the title they wandered with the title's length; on the right
          they sit in one place, beside the buttons, as they did before T1964. */}
      {!titleFills && <div className="flex-1 min-w-0" aria-hidden="true" />}

      {/* T1047 S1: badges are the ONE header element that stays while the section
          is collapsed -- note the missing !isCollapsed gate below, unlike the
          filter bar, the button strip and the export icon. Those act on content
          that is not rendered; a badge REPORTS on it, which is exactly what a
          reader needs before deciding whether to expand. Right-aligned, just before
          the button strip. */}
      {!actionsDown && badgesEl}

      {!actionsDown && actions}

      {isCollapsed && (
        <span className="shrink-0 text-xs text-fg-muted pr-1">(collapsed)</span>
      )}
    </div>
  );
}
