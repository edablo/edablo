// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/viewDisplayCfgs/CardContentCfg.jsx
// E7 S4 -- the card-content controls (Photo + Row 1 + Rows 2-3) shared by the
// Miniatures view config AND the List view config. Extracted 1:1 from
// MiniaturesDisplayCfg so both stay a single source of truth; `children`
// renders FIRST inside the section (Miniatures injects its Max-height control
// there, preserving the original DOM order; List passes nothing -- a list has
// no max height, it fills its pane).
// T1245: the Rows 2-3 editor (drag-to-reorder + dead-field tombstones) moved
// out to Slot2FieldsCfg so the Kanban card setup renders the SAME list instead
// of its own copy without a drag handle.
import { useEffect, useState } from "react";
import { AlertTriangle } from "lucide-react";
import { F, IcoBtn, Ico } from "../PanelPrimitives";
import SearchableSelect from "../../SearchableSelect";
import { getBrFields } from "../../../api/baserow";
import { FieldTypeIcon } from "../../../utils/fieldTypeIcon";
import { isAttachmentField } from "../../../utils/fieldMeta";
import Slot2FieldsCfg from "./Slot2FieldsCfg";

function CardContentCfg({ c, ch, children }) {
  const tableId = c.tableId;
  const [fields, setFields] = useState([]);
  const [loaded, setLoaded] = useState(false);
  useEffect(() => {
    let alive = true;
    setLoaded(false);
    if (!tableId) { setFields([]); return; }
    getBrFields(tableId)
      .then(res => { if (alive) { setFields(res?.fields ?? []); setLoaded(true); } })
      .catch(() => { if (alive) { setFields([]); setLoaded(true); } });
    return () => { alive = false; };
  }, [tableId]);
  if (!tableId) return <div className="flex items-center justify-center h-20 text-xs text-fg-faint pt-3 border-t border-line">Select a data source in the Data tab first</div>;

  const photoOpts = [{ value: '', label: '(none)' }, ...fields.filter(isAttachmentField).map(f => ({ value: String(f.id), label: f.title, icon: <FieldTypeIcon uidt={f.uidt} baseUidt={f.base_uidt} size={12} /> }))];
  // T68 S5: config referential integrity for miniature card fields. A slot that
  // references a deleted field dangles silently (the card skips it). C1 detection
  // against the live field list already loaded here (same truth as the shared
  // resolver's field-existence check) -- gated on `loaded` so the async fetch gap
  // never false-flags a live field as removed.
  const isDead = (id) => loaded && id != null && id !== '' && !fields.some(f => String(f.id) === String(id));

  const slot1FieldId = c.slot1FieldId ?? null;
  const slot2Fields = Array.isArray(c.slot2Fields) ? c.slot2Fields : [];

  const photoSide = c.photoSide ?? 'left';
  const hasPhoto = c.photoFieldId != null && c.photoFieldId !== '';

  return (
    <div className="space-y-3 pt-3 border-t border-line">
      {children}
      <F label="Photo">
        <SearchableSelect value={hasPhoto ? String(c.photoFieldId) : ''} onChange={v => ch({ photoFieldId: v || null })} options={photoOpts} />
        {isDead(c.photoFieldId) && (
          <div className="flex items-start gap-1.5 mt-1.5 text-2xs text-amber-700">
            <AlertTriangle size={12} className="shrink-0 text-amber-600 mt-0.5" />
            <span>This photo field no longer exists. Pick a live attachment field above, or clear it.</span>
          </div>
        )}
        {hasPhoto && (
          <div className="flex items-center gap-1 mt-1.5">
            <span className="text-xs text-fg-faint mr-1">Side</span>
            <IcoBtn ico={Ico.alignL} active={photoSide === 'left'} onClick={() => ch({ photoSide: 'left' })} title="Left" sq />
            <IcoBtn ico={Ico.alignR} active={photoSide === 'right'} onClick={() => ch({ photoSide: 'right' })} title="Right" sq />
            <button onClick={() => ch({ photoFieldId: null })} className="ml-2 text-xs text-fg-faint hover:text-red-500">Remove</button>
          </div>
        )}
      </F>
      <F label="Row 1 — big value">
        <SearchableSelect value={slot1FieldId || ''} onChange={v => ch({ slot1FieldId: v || null })} options={[{ value: '', label: '(none)' }, ...fields.map(f => ({ value: String(f.id), label: f.title, icon: <FieldTypeIcon uidt={f.uidt} baseUidt={f.base_uidt} size={12} /> }))]} />
        {isDead(slot1FieldId) && (
          <div className="flex items-start gap-1.5 mt-1.5 text-2xs text-amber-700">
            <AlertTriangle size={12} className="shrink-0 text-amber-600 mt-0.5" />
            <span>This field no longer exists. Pick a live field above, or clear it.</span>
          </div>
        )}
      </F>
      <Slot2FieldsCfg fields={fields} loaded={loaded} value={slot2Fields} onChange={(next) => ch({ slot2Fields: next })} />
    </div>
  );
}

export default CardContentCfg;
