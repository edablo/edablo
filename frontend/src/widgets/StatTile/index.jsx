// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/StatTile/index.jsx
// headingSize (sm/md/lg/xl) -> title size, from CommonFields
// textSize    (sm/md/lg/xl) -> value number size, from StatTile Config

import { LayoutList, AlertTriangle, SquareArrowOutUpRight } from 'lucide-react';
import { useNavigate } from 'react-router-dom';
import { FRAME_BORDER_CLS, frameBg } from '../../components/WidgetFrame';
import WidgetHeader from '../../components/WidgetHeader';
// T1527: the fetch/SSE/print hooks left with the data layer (./useStatValue.js);
// what stays is useMemo, for the integrity groups.
import { useMemo, useRef } from 'react';
import { useAuth } from '../../context/AuthContext';
import { canSeeByPerms } from '../../utils/roles';
import { performPageJump } from '../../utils/pageJump';   // T2169: the go-to-page action, shared
import { useTheme } from '../../context/ThemeContext';
import Spinner from '../../components/Spinner';
import { toWhereString } from '../../components/FilterControl/utils';
import { STAT_VALUE_SIZE, STAT_PREFIX_SIZE, STAT_TITLE_SIZE } from '../../utils/textSizes';
import FitText from '../../components/FitText';   // T1946
import { isDevHost } from '../../utils/env';
import useConfigIntegrity from '../../hooks/useConfigIntegrity';
import { statTileGroups } from './integrityRefs';
import useStatValue from './useStatValue';   // T1527: the aggregate fetch / print state / SSE half
import { GoalBar } from './GoalBlock';       // T1527: progress towards a target
import { CompareDelta } from './CompareBlock';   // T1527: change against the previous period
import useCompareValue from './useCompareValue'; // T1527: the two windowed aggregates it needs
import { Sparkline } from './SparkBlock';        // T1527: the last 12 periods as a line
import useSparkValue from './useSparkValue';     // T1527: the bucketed series it draws
import { resolveTimeField } from './timeField';  // T1527: ONE date field for the tile
// T1047 S1: rule matching, number formatting and the ink-luminance test live in
// one module so the section-header badge renders the same value the same way.
import { fmtStatNum as _fmtNum, evalColorRules, statLum as _lum, effNumberFormat, statRuleInk, statRuleBg } from './statValue';
import useStatFit from './useStatFit';           // T2614: the number stays whole and clear of the icons
import { useTranslation } from 'react-i18next';   // T1447
import { EMPTY_OBJECT } from '../../utils/stableEmpty';   // T1557 / KL-698: a literal default mints a new value per render

// Backward compat: old configs with 'format' field get auto prefix/suffix
function _legacyPS(format) {
  if (format === 'currency_pln') return { pre: '', suf: ' PLN' };
  if (format === 'currency_eur') return { pre: '€', suf: '' };
  if (format === 'currency_usd') return { pre: '$', suf: '' };
  if (format === 'percent')      return { pre: '', suf: '%' };
  return { pre: '', suf: '' };
}

export default function StatTile({ config = EMPTY_OBJECT, widgetId, extraConditions = null, recordScope = null, scopeRowIds = null }) {
  const { t } = useTranslation('common');   // T1447
  const {
    title       = '',
    titleMode   = 'visible',
    headingSize = 'sm',
    tableId,
    field       = '',
    aggregation = 'count_records',
    where: rawWhere = '',
    filters,
    format      = 'number',
    prefix,
    suffix,
    textSize    = 'md',
    align       = 'center',
    onClick     = {},
    colorRules,
    multiAgg,
  } = config;

  const titleIcon       = config.titleIcon ?? null;
  const descriptionIcon = config.descriptionIcon ?? null;
  const description     = config.description ?? config.subtitle ?? '';
  const descriptionMode = config.descriptionMode ?? (description ? 'visible' : 'off');

  // [B2] Section filter cascade: AND the section's matching conditions into this
  // tile's filter. /api/stat filters by the `filters` OBJECT (not `where`), so
  // we merge into the object, nesting the developer filter as a group to keep
  // its logical operator. Single-table tiles only (multiAgg sources unchanged).
  const _secConds = Array.isArray(extraConditions) ? extraConditions : [];
  const effFilters = _secConds.length
    ? { logicalOperator: 'and', conditions: [
        ...((filters && Array.isArray(filters.conditions) && filters.conditions.length)
          ? [{ type: 'group', logicalOperator: filters.logicalOperator || 'and', conditions: filters.conditions }] : []),
        ..._secConds ] }
    : filters;
  const where = toWhereString(effFilters) || rawWhere || '';
  const { theme } = useTheme();
  // T1527: the data layer lives in ./useStatValue.js -- 175 of StatTile's 408
  // lines, against a cap of 408. See that file for what moved and why.
  const { value, fieldMeta, loading, error } = useStatValue({
    tableId, field, aggregation, where, multiAgg, recordScope, widgetId, effFilters,
  });
  // T1527: its OWN pair of requests, both windowed. Deliberately not folded into
  // useStatValue: `value` above must not change because a comparison was enabled.
  // T1527: one date field, read through the resolver so configs saved by the
  // first version of the comparison chapter (which stored it inside itself)
  // keep working.
  // T1527: a tile carrying chapters stacks from the TOP instead of centring.
  // Measured on the sandbox bench: `justify-center` inside `overflow-hidden`
  // spills BOTH ways, so a stack taller than the tile loses the top of the
  // figure -- and protecting the figure by letting the decoration shrink to
  // nothing just traded one silent failure for another (a 0px sparkline still
  // has polyline coordinates, which is how a DOM assertion passed over an
  // invisible line). Top-aligned, the overflow has one direction and the thing
  // that clips is the trailing descriptive text, in a tile the designer can
  // make taller. A tile with no chapters keeps the centring it always had.
  const _hasChapter = config.sparkline?.enabled === true
    || config.comparison?.enabled === true || config.goal?.enabled === true;
  const _stackJustify = _hasChapter ? 'justify-start pt-[var(--stat-top,0.75rem)] data-tight:pt-[var(--stat-top,0.25rem)]' : 'justify-center pt-[var(--stat-top,0px)]';
  // T2614: the lengths come from useStatFit.js; without them this is the plain full-width box.
  const _numberBox = `${_hasChapter ? 'shrink-0' : 'shrink min-h-0 flex flex-col'} pr-[var(--stat-side,0px)] ${align === 'center' ? 'pl-[var(--stat-side,0px)]' : ''}`;
  const timeField = resolveTimeField(config);
  const comparePair = useCompareValue({
    tableId, field, aggregation, effFilters, recordScope, widgetId,
    comparison: config.comparison, timeField,
  });
  const sparkSeries = useSparkValue({
    tableId, field, aggregation, effFilters, widgetId, timeField,
    period: config.comparison?.period || 'month',
    enabled: config.sparkline?.enabled === true,
  });

  // T68 S3b: flag dead aggregation field references (summary c.field or each
  // multi-source field) so a designer sees a marker on the canvas. Per-source
  // filter conditions are already tombstoned inside their own FilterControl;
  // here we fold them in too so the pill reflects them. Owner/DEV only.
  const _isDev = isDevHost();
  const integrityGroups = useMemo(() => statTileGroups(config, { withFilters: true }), [config]);
  const { issues: integrityIssues } = useConfigIntegrity({ groups: integrityGroups, enabled: _isDev });

  const hasSource = multiAgg ? Object.keys(multiAgg.sources ?? {}).length > 0 : !!tableId;

  const matchedRule     = evalColorRules(value, colorRules);
  // No rule matched -> gray like title; rule matched -> rule color (dark if light)
  const _dark = theme === 'dark';   // T1934: light = vivid rule tiles (statValue.js)
  const valueColor = matchedRule
    ? (_lum(matchedRule.color) > 0.7 ? 'var(--fg-muted)' : statRuleInk(matchedRule.color, _dark))
    : 'var(--fg-muted)';

  const hasBg   = matchedRule && (matchedRule.applyBg ?? true);
  const bgStyle = hasBg
    ? (matchedRule.color === '#ffffff' /* edablo-lint-allow-literal (rule colour data: white means white) */ ? { background: '#ffffff' } : statRuleBg(matchedRule.color, _dark))
    : {};
  // T773 S1: a colour rule marked `blink` pulses instead of sitting still. The
  // two colours ride as inline custom properties consumed by @keyframes
  // edabloBlinkBg (index.css) — the resting frame (0%/100%) is exactly the static
  // colour computed above, so turning the toggle off changes nothing about the
  // tile. Channels are mutually exclusive: the rule paints a background -> the
  // background pulses; it does not -> the value itself pulses.
  const blinkOn   = !!(matchedRule && matchedRule.blink);
  const blinkBg   = blinkOn && !!hasBg;
  const blinkInk  = blinkOn && !hasBg;
  const blinkVars = blinkBg
    ? { '--edablo-blink-a': bgStyle.background,
        '--edablo-blink-b': matchedRule.color === '#ffffff' /* edablo-lint-allow-literal (rule colour data) */ ? '#ffffff33' : matchedRule.color + '66' }
    : {};
  const _lps   = _legacyPS(format);
  const pre    = (prefix != null && prefix !== '') ? prefix : (fieldMeta?.prefix  ?? _lps.pre);
  const suf    = (suffix != null && suffix !== '') ? suffix : (fieldMeta?.suffix  ?? _lps.suf);
  const isDate = (format === 'date' && prefix == null && suffix == null);
  // T1357: one named rule for "what will this actually be formatted with", shared
  // with statValue.js so the config panel and the tile cannot drift apart again.
  const { decimals: effDec, separator: effSep } = effNumberFormat(config, aggregation === 'count_records' && !multiAgg ? { ...fieldMeta, decimalPlaces: 0 } : fieldMeta);   // T2494: a count of records has no decimals
  const fmtVal = v => v == null ? '—' : (isDate ? String(v) : _fmtNum(v, effDec, effSep));
  const fmtWithUnits = v => v == null ? '—' : `${pre || ''}${fmtVal(v)}${suf || ''}`;
  const ITEMS  = { left:'items-start', center:'items-center', right:'items-end' };
  const TALIGN = { left:'text-left',   center:'text-center',  right:'text-right' };
  const itemsA = ITEMS[align]  ?? 'items-center';
  const textA  = TALIGN[align] ?? 'text-center';
  // T859: two independent click actions, each behind its own role gate. The
  // gate is presentation-only (it hides the icon); the filtered-list modal and
  // the target page both keep their own server/RBAC boundaries. canSeeByPerms
  // semantics: absent/empty perms = everyone, ownerOnly = owner, else overlap.
  const { user } = useAuth() ?? {};
  const navigate = useNavigate();
  const isClickable = !!(onClick?.action && onClick.action !== 'none')
    && canSeeByPerms(config.onClickPerms, user);
  const statJump = config.statJump ?? null;
  const jumpVisible = !!(statJump?.enabled && (statJump.pageId || statJump.cardSectionId))
    && canSeeByPerms(config.statJumpPerms, user);
  const handleJump = (e) => performPageJump(statJump, navigate, e?.currentTarget ?? null);   // T2169: shared with the Progress bar

  const rootRef = useRef(null);
  useStatFit(rootRef, { align, chapters: _hasChapter,
    deps: [loading, error, hasSource, !!matchedRule?.hide, isClickable, jumpVisible, title, titleMode, titleIcon, headingSize, description, descriptionMode, descriptionIcon, textSize] });

  // Optional frame (None/Border/Card) + bg tint, shared with Text/Image/sections.
  // Background precedence: colour-rule bg (existing) > frame tint > default surface.
  const frameCls  = FRAME_BORDER_CLS[config.frameStyle ?? 'none'] ?? '';
  const fBg       = frameBg(config.bgColor, theme === 'dark');
  const rootStyle = { ...(Object.keys(bgStyle).length ? bgStyle : (fBg ? { background: fBg } : {})), ...blinkVars };
  const rootBgCls = (Object.keys(bgStyle).length || fBg) ? '' : 'bg-surface';

  // T1047 S2: `hide` is a rule OUTCOME, not a separate visibility switch -- a
  // matched rule may resolve to "render nothing" instead of "render in this
  // colour". Same list, same first-match-wins order, so visibility never becomes
  // a second concept for the designer. Typical shape: `= 0 -> hide`,
  // `1-2 -> amber`, `>= 3 -> red`.
  //
  // Placed AFTER every hook (useAuth / useNavigate at the click-gate block) --
  // an early return above them would call hooks conditionally and break the
  // Rules of Hooks the first time a value matched.
  //
  // While the value is still loading it is null and evalColorRules returns null,
  // so a hide rule cannot flicker the tile in and out on every poll: it
  // suppresses only once a real value has arrived AND matched.
  //
  // The empty, layout-RESERVING slot copies the _restricted branch in
  // StatRecordWidget: the grid keeps its shape, and WidgetWrapper -- which sits
  // OUTSIDE this component -- still draws the frame, drag handle and selection
  // ring, so a designer can still select and reconfigure a tile that its own
  // current value hides. Returning null would make the rule unreachable the
  // moment it first fired.
  if (matchedRule?.hide) {
    return <div className="h-full w-full" data-stat-hidden="1" />;
  }

  return (
    <div ref={rootRef} data-stat-tile="1" className={`group/stat h-full w-full flex flex-col ${itemsA} ${_stackJustify} gap-1.5 data-tight:gap-0.5 px-4 data-tight:px-2 rounded-xl overflow-hidden relative ${frameCls} ${rootBgCls} ${blinkBg ? 'edablo-blink-bg' : ''}`} style={rootStyle}>
      {(isClickable || jumpVisible) && (
        <div data-stat-icons="1" className="absolute top-2 right-2 group-data-tight/stat:top-0 group-data-tight/stat:right-0 flex items-center gap-0.5 z-10">
          {jumpVisible && (
            <button
              data-tap
              // T1457: w-7 plus data-tap, not w-10 md:w-7. The old pair guarded by
              // VIEWPORT, so an iPad in portrait (768 px, above md) got the 28 px
              // desktop size under a finger -- the exact mistake T1346 closed
              // elsewhere. The coarse-pointer rule now lifts it to 40; a mouse
              // keeps 28 at every width.
              className="inline-flex items-center justify-center group-data-tight/stat:items-start group-data-tight/stat:justify-end group-data-tight/stat:p-1 w-7 h-7 text-fg-muted hover:text-accent transition-colors"
              onClick={handleJump}
              title={t('statTile.goToPage')} aria-label={t('statTile.goToPage')}
            >
              <SquareArrowOutUpRight size={20} className="block shrink-0" />
            </button>
          )}
          {isClickable && (
            <button
              data-tap
              className="inline-flex items-center justify-center group-data-tight/stat:items-start group-data-tight/stat:justify-end group-data-tight/stat:p-1 w-7 h-7 text-fg-muted hover:text-accent transition-colors"
              onClick={() => window.dispatchEvent(new CustomEvent('edablo:stat-click', { detail: { config: (_secConds.length && !multiAgg) ? { ...config, filters: effFilters } : config, widgetId, recordScope: recordScope ?? null, scopeRowIds: scopeRowIds ?? null } }))}
              title={t('statTile.showList')} aria-label={t('statTile.showList')}
            >
              <LayoutList size={20} className="block shrink-0" />
            </button>
          )}
        </div>
      )}

      {_isDev && integrityIssues.length > 0 && (
        <div
          className="absolute top-2 left-2 z-10 flex items-center justify-center w-5 h-5 rounded-lg bg-amber-50 border border-amber-300 text-amber-700 shadow-sm cursor-default"
          title={integrityIssues.map((i) => (i.lastKnownLabel || i.field) + ': ' + i.detail).join('\n')}
        >
          <AlertTriangle size={12} className="shrink-0" />
        </div>
      )}

      {!hasSource ? (
        <p className="text-xs text-fg-muted">{t('statTile.noData')}</p>
      ) : loading ? (
        <Spinner />
      ) : error ? (
        <p className="text-xs text-red-400 text-center px-2">{error}</p>
      ) : (
        // T1527: shrink-0 on the NUMBER. The tile is `justify-center` inside
        // `overflow-hidden`, so content taller than the tile is clipped at BOTH
        // ends -- and a stat tile that loses the top of its own figure is worse
        // than one that loses a decoration. Measured on the sandbox bench: with
        // the sparkline added, "5135" rendered with its top third cut off.
        // T1946: ONE line, never "102 / 1" -- and shrunk to fit instead of clipped,
        // because a clipped number reads as a WRONG number (T711). FitText scales
        // down only when the tile is too small; otherwise the size is untouched.
        // T2614: without chapters the box may shrink, after the caption gave way
        // (useStatFit.js), and the number is scaled into what is left.
        <div className={`${_numberBox} w-full font-bold leading-none min-w-0 ${STAT_VALUE_SIZE[textSize] ?? STAT_VALUE_SIZE.md} ${blinkInk ? 'edablo-blink-ink' : ''}`} style={{ color: valueColor }}>
          <FitText align={align}>
            {pre && <span className={STAT_PREFIX_SIZE[textSize] ?? STAT_PREFIX_SIZE.md}>{pre}</span>}
            {fmtVal(value)}
            {suf && <span className={STAT_PREFIX_SIZE[textSize] ?? STAT_PREFIX_SIZE.md}>{suf}</span>}
          </FitText>
        </div>
      )}

      {/* T1527: the goal bar sits UNDER the number and only when configured --
          GoalBar returns null for an absent or unusable target rather than
          drawing an empty bar, which would read as "no progress" instead of
          "not set up". */}
      {/* T2396: the goal line reads "€1,493,461 / €1,450,000", in the tile's own units --
          bare fmtVal dropped the prefix and suffix, so a money goal read as plain numbers. */}
      {!loading && !error && <GoalBar config={config} value={value} fmtVal={fmtWithUnits} />}
      {/* Same contract as GoalBar: renders nothing at all when the chapter is
          off, still loading, or when the two windows cannot honestly be
          compared. A placeholder would put a reading where there is none. */}
      {!loading && !error && <Sparkline config={config} series={sparkSeries} />}
      {!loading && !error && <CompareDelta config={config} pair={comparePair} fmtVal={fmtVal} />}

      <WidgetHeader
        title={title} titleMode={titleMode} titleIcon={titleIcon} descriptionIcon={descriptionIcon}
        description={description} descriptionMode={descriptionMode}
        align={align} className="shrink-0 max-w-full" rootProps={{ 'data-stat-head': '1' }}
        titleClassName={`stat-title font-semibold text-fg-muted leading-tight whitespace-pre-wrap break-words line-clamp-2 ${STAT_TITLE_SIZE[headingSize] ?? STAT_TITLE_SIZE.md}`}   /* T1946: two lines, then an ellipsis; T2614: one in a low tile, index.css [data-caption] */
        descClassName={`stat-desc text-xs text-fg-muted ${textA} leading-tight`}
      />
    </div>
  );
}
