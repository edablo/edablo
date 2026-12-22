// SPDX-License-Identifier: AGPL-3.0-or-later
// components/recordDesigner/StatWidgetSetup.jsx -- the `stat` record widget's
// setup chapter, lifted OUT of WidgetInspector (T1531).
//
// ⚠ WHY IT MOVED, because "tidiness" is not the reason and the next reader should
// not undo it: WidgetInspector stood at 434 lines against a cap of 434
// (function_size_baseline). The stage widget needs a chapter of its own there and
// could not have ONE line, so the answer is a seam -- which is what INSTRUKCJA
// asks for and what the maintainer confirmed on 2026-09-12 (T1640, variant (a): the caps
// stay, a real seam goes in its own commit ahead of the feature).
//
// ⚠ AND IT IS SIZED FOR TWO, NOT ONE. T1530 (barcode / QR) is unassigned today and
// its own description says it needs a display chapter in these same two files --
// so one seam with room for two chapters costs less than two seams meeting in the
// same `return` later (KL-777/778). Whoever takes T1530: your chapter goes beside
// this one, as its own component, and WidgetInspector keeps the one-line call.
//
// Lifted CHARACTER FOR CHARACTER. The comments below are the original decisions
// (T1048/T1051/T1053, the maintainer 2026-08-17) and are NOT restatements written today.
import { SetupGroup } from '../widgetConfig/PanelPrimitives';
import { CommonFields, ExportControl, FrameControl } from '../widgetConfig/DisplayTabs';
import { STAT_SIZE_OPTS } from '../../utils/textSizes';   // T1946

// `linkedTableId` is passed IN rather than recomputed: the inspector already
// derives it from the picked link field, and a second derivation here would be a
// copy that can drift from the one the rest of the panel reads.
export default function StatWidgetSetup({ setupWidget, setupId, patchConfig, linkedTableId = null }) {
  const st = setupWidget.config?.stat ?? {};
  const chSt = (p) => patchConfig(setupId, { stat: { ...st, ...p } });
  // Page-WCP Display parity (the maintainer 2026-08-17): appearance ONLY —
  // title/description (with Top/Side), frame, background and the PDF
  // flag. Data (type/field/format) lives in the Field section,
  // exactly like the page Data tab.
  // T1053 S8 (the maintainer 2026-08-17, same day): value size + align LEFT
  // this block for View display. The rule above is unchanged and is
  // the reason for the move -- the page panel it names has since put
  // those two controls in View display (T1048 S2), so parity now
  // points the other way. Display keeps the shared widget block only,
  // exactly like every widget type on the page.
  return (<>
    {linkedTableId == null && (
      <p className="text-xs text-fg-faint italic px-1">Pick a link (or lookup-of-link) field in the <span className="font-medium not-italic">Field</span> section — the tile aggregates the rows it points at.</p>
    )}
    <CommonFields c={st} ch={chSt} sizeOpts={STAT_SIZE_OPTS} />
    {/* T1053 S8: StatTileDisplayCfg now renders in the View display section above. */}
    {/* T1051 S3: the unnamed hairline that used to sit here becomes a
        named group. Order and contents are UNCHANGED on purpose --
        which control belongs in which tab is the decision quoted
        above, and this ticket only names the blocks. */}
    <SetupGroup label="Frame and export">
      <FrameControl c={st} ch={chSt} />
      <ExportControl c={st} ch={chSt} />
    </SetupGroup>
  </>);
}
