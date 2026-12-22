// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/WidgetVisibleWhenCfg.jsx
// T1141 S2/S3: the conditional half of a RECORD WIDGET's visibility.
//
// The axis already existed twice before this file, on two element kinds, and
// this is a THIRD TARGET rather than a third mechanism -- the same rule T947 and
// T1073 each paid for in turn:
//   - a FORM FIELD widget (T152 -> T947), edited inside FieldWidgetDisplayCfg;
//   - a SECTION (T1073), edited in SectionVisibleWhenCfg.
// Same tree shape, same builder, same evaluator. What differs is the TARGET, and
// the target decides exactly one thing: the operator vocabulary.
//
// `visibilitySafe="section"` and not plain `visibilitySafe`, deliberately. The
// two tokens differ by the DATE family, and backend/form_visibility.py (lines
// 46-55) records why the split exists: for a form field the server twin runs at
// SUBMIT and is security-bearing -- it strips a hidden field's value and skips
// its `required` -- so a browser clock disagreeing with the server clock rejects
// a legitimate submission, and dates stay parked until T947 S4 settles it. A
// record widget is in the SECTION's situation, not the form field's: nothing is
// submitted through it, and its only server-side twin is the PDF renderer, which
// runs on the server clock and is authoritative there by construction. The worst
// a clock disagreement can do here is print a widget the screen had hidden.
//
// No stat arm, unlike a section. The stat source exists (T1076) because a PAGE
// section has nothing mounted and needs a number to ask about; a widget inside a
// record layout is always anchored to a row, so "This record" is not one of two
// answers here -- it is the only one, and a switch with a dead half is what
// T1076 removed from the page side.
//
// No Hide/Collapse either. Collapse folds a section into its own header and a
// widget has no header to fold into, so the outcome would be a mode that reads
// as a choice and renders identically to Hide.
//
// AI assist stays OFF for the same reason as on the other two targets:
// /api/ai/nl-filter answers in the FULL view-filter vocabulary, so its count and
// aggregate operators would land here as conditions no evaluator on either side
// runs -- a condition that compiles to silence, which is T874.
// T1141 S10: ...and the STAT arm, for a PAGE widget. The two arms are chosen by
// WHERE the widget lives, never by a switch: a record widget always has a row to
// ask about and a page widget never does, so offering both would mean one dead
// half everywhere -- which is exactly the switch T1076 removed from the page
// side of sections. `tableId == null` is the same signal SectionVisibleWhenCfg
// reads for the same purpose.
import { useMemo, useState, useEffect } from 'react';
import FilterControl from '../FilterControl';
import { Seg } from './PanelPrimitives';
import { upgradeVisibleWhen } from '../../utils/formVisibility';
import SectionStatWhenCfg from './SectionStatWhenCfg';   // T1141 S10: the stat arm's editor, shared with sections
import { EMPTY_OBJECT } from '../../utils/stableEmpty';   // T1557 / KL-698: a literal default mints a new value per render

export default function WidgetVisibleWhenCfg({ config = {}, ch, tableId = null, schemaMap = EMPTY_OBJECT, widgetId = null }) {
  // T1141 S10: no mounted record -> the stat arm is the only one that can run.
  const isPage = tableId == null;
  // Read both dialects (flat T152, tree T947), hand the builder a tree. Memoised
  // because a fresh object each render restarts FilterControl's integrity check.
  const tree = useMemo(() => upgradeVisibleWhen(config.visibleWhen, schemaMap),
    [config.visibleWhen, schemaMap]);
  // "Conditional" with nothing built yet is a UI state, never a saved one --
  // otherwise arming the switch and changing your mind would leave the widget
  // carrying an empty rule. Reset on widget switch: this component does not
  // remount between widgets, and a leftover `true` would read as "this widget
  // has a rule" on one that has none. Same trap SectionVisibleWhenCfg documents
  // for sections and FieldWidgetDisplayCfg for form fields.
  const [armed, setArmed] = useState(false);
  useEffect(() => { setArmed(false); }, [widgetId]);
  const isStat = config.visibleWhen?.source === 'stat';
  const conditional = !!tree || armed || isStat;
  // An empty tree stores NOTHING rather than an empty rule: absent key == always
  // visible is the convention visibleTo / roleAccess / header.visibleWhen all
  // already use, and a stored empty rule would be a third state nobody reads.
  const put = next => ch({ visibleWhen: (next && next.conditions && next.conditions.length) ? next : undefined });
  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between">
        <span className="text-xs font-medium text-fg-muted">WHEN THIS WIDGET APPEARS</span>
        <Seg value={conditional ? 'cond' : 'always'}
          onChange={v => {
            if (v === 'cond') setArmed(true);
            else { setArmed(false); put(undefined); }
          }}
          options={[{ value: 'always', label: 'Always' }, { value: 'cond', label: 'Conditional' }]} />
      </div>
      {!conditional && (
        <p className="text-xs text-fg-faint leading-relaxed">
          This widget is always shown. Switch to Conditional to hide it for records that do not match a rule.
        </p>
      )}
      {conditional && (
        <>
          {isPage ? (
            /* T1141 S10: the page arm. `ch` is passed STRAIGHT THROUGH, exactly
               as SectionVisibleWhenCfg passes it -- SectionStatWhenCfg already
               emits a container patch (`ch({ visibleWhen: {...} })`) with
               `source: 'stat'` stamped inside it.
               S10 wrapped it a second time here, so every rule built through
               this arm was stored as {visibleWhen:{visibleWhen:{...}}}: the
               editor could not read its own output back (the table picker kept
               saying "select table") and the evaluator found no tableId, so the
               rule never fired. Nothing failed loudly, because a rule that
               cannot answer leaves the widget VISIBLE -- the same shape as no
               rule at all. Found by building one rule through the UI (T1141
               verification, 2026-08-25); the unit test one layer down passed
               throughout, because it exercises the ROUTER, not this caller. */
            <SectionStatWhenCfg noun="widget" vw={config.visibleWhen ?? { source: 'stat' }}
              ch={ch} tableId={null} />
          ) : (
            <FilterControl
              tableId={tableId}
              value={tree || undefined}
              onChange={put}
              visibilitySafe="section"
              aiAssist={false}
              toolbarLabel="Conditions" />
          )}
          <p className="text-xs text-fg-faint leading-relaxed">
            {isPage
              ? 'Asked about the table, not a record — a page has nothing mounted. The Designer always renders the widget so it stays editable.'
              : 'Asked about the record this layout is showing. The Designer always renders the widget so it stays editable.'}
          </p>
        </>
      )}
    </div>
  );
}
