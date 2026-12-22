// SPDX-License-Identifier: AGPL-3.0-or-later
// components/HealthPill.jsx — T1149 S1: the Health Center.
//
// The point of the whole feature, in the maintainer's words: "żebyśmy wiedzieli że jest
// problem i gdzie". T694 answered "where" for someone already standing inside
// Raw Data with Designer switched on — which is exactly the person who did not
// need telling. This puts the same signal in the Topbar, so it reaches you in
// LIVE, before you go looking.
//
// Audience (the maintainer, 2026-08-24): owner + designer, nobody else. A technician
// cannot repair a broken rollup, so a permanent red number they can never clear
// would teach them to ignore the one place we want them to trust. The gate is
// therefore `canDesign && notPreviewing` — mirrored in useFieldIssues, which
// simply returns nothing for anyone else, so this component renders null
// without ever issuing a request.
//
// Two deliberate asymmetries with its neighbours in the Topbar:
//   * It stays visible in LIVE, unlike Help / Backlog / Publish, which hide
//     behind `!previewing`. Those are places you go to WORK; this is a signal
//     you must be able to receive while not working.
//   * It vanishes under View-As of a business role. Not because the server
//     would refuse (capabilities ignore View-As) but because T940 parity says a
//     preview must not show more than the previewed role sees.
//
// Colour is a status literal (red = we know which field died, amber = Baserow
// kept no name), never the tenant accent — same reasoning as the Raw Data
// status dot and the Backlog dot, and the reason both carry the same marker.
import { useMemo, useRef, useState } from 'react';
import { AlertTriangle } from 'lucide-react';
import portal from '../utils/portal';
import useEscapeKey from '../hooks/useEscapeKey';
import { usePreview } from '../context/PreviewContext';
import { getInterfaceMode, setInterfaceMode } from '../state/interfaceView';
import { useHealthIssues } from '../hooks/useFieldIssues';
import { sevColor, worstSeverity } from '../utils/healthSeverity';
import { useNavigate } from 'react-router-dom';
import { writeReveal } from '../utils/revealRow';   // T1284: the T230 open-at-section relay
import useModalResize, { ResizeHandle } from '../hooks/useModalResize';
import { makePanelSize } from '../utils/panelSize';
import useOpenRecord from '../hooks/useOpenRecord';   // T1484: the one sender

// Domain -> section heading. The scan's issue shape has carried `domain` since
// day one precisely so automations and webhooks can land here (T1149 S4)
// without reshaping anything; an unknown domain still gets a heading rather
// than being silently dropped.
const DOMAIN_LABEL = { field: 'Broken fields', automation: 'Automations', webhook: 'Webhooks',
                       config: 'Broken interface settings' };
const domainLabel = (d) => DOMAIN_LABEL[d] || (d ? d[0].toUpperCase() + d.slice(1) : 'Other');

// T1284 (the maintainer: "wpisy sa dlugie i nie widze ich calych a tak sobie rozciagne").
// Both lines of a row are `truncate`, and a location like
// "Szczegoly rokordu pracownika > Rozliczenia wynagrodzen > Table (...)" does
// not fit 24rem -- so the fix is to let the reader make the box wider, not to
// invent a shorter sentence that would say less. Anchored to the RIGHT of the
// screen, so the extra width appears on the LEFT -- the grip is the ordinary
// bottom-right corner and dragging right still widens, exactly as everywhere
// else in the app (the maintainer, T1285); only the pinned edge differs, which is what
// `anchor` says.
const HP_MIN_W = 320, HP_MIN_H = 200, HP_DEF_W = 384, HP_DEF_H = 416;
const hpSize = makePanelSize('edablo_health_panel_size',
  { minW: HP_MIN_W, minH: HP_MIN_H, defaultW: HP_DEF_W, defaultH: HP_DEF_H });

// Where "take me to it" lands, per domain. A field is repaired in Raw Data with
// the Dependencies overview open; a webhook and an automation each have their own
// Workspace page. Returning null means "we have no place to send you", and the
// row then stops advertising a click it cannot honour.
function destination(iss) {
  if (iss.domain === 'field' && iss.table_id != null) {
    return { path: `/workspace/databases/${iss.table_id}?deps=1`,
             hint: "Open this table's Dependencies in the Designer" };
  }
  if (iss.domain === 'webhook') {
    return { path: '/workspace/webhooks', hint: 'Open Webhooks in the Designer' };
  }
  if (iss.domain === 'automation') {
    return { path: '/workspace/automations', hint: 'Open Automations in the Designer' };
  }
  // T1277: an interface setting. Only two of its homes have an address of their
  // own -- a page has its id, a raw view its table. A RECORD LAYOUT has neither:
  // it is reached by opening some record of the table, and there is no url for
  // "edit layout X". Returning null there is the honest answer this function was
  // built to give; the row still names the place, which is what the reader was
  // missing, and the rail badge (T1276) takes over once they are inside.
  if (iss.domain === 'config') {
    const d = iss.detail || {};
    // T1282: nothing to open when the fix is Publish. Every destination below
    // leads into the DRAFT, which for this row is already repaired -- offering
    // the jump would walk the reader into exactly the confusion this row exists
    // to remove. The sub-line names the real action instead.
    if (d.fix_by === 'publish') return null;
    if (d.source === 'page' && d.page_id) {
      // T1284: reuse of the T230 reveal relay, exactly as navigateToUsage does --
      // InterfacePage already expands the collapsed section, switches the page
      // view when needed and scrolls to it. Writing a second mechanism for the
      // same handoff is how the two would drift.
      return { path: `/${d.page_id}`, hint: 'Open this page in the Designer',
               reveal: d.section_id
                 ? { pageId: d.page_id, sectionId: d.section_id,
                     ...(d.view_id ? { pageViewId: d.view_id } : {}) }
                 : null };
    }
    if (d.source === 'raw_view' && iss.table_id != null) {
      return { path: `/workspace/databases/${iss.table_id}`, hint: 'Open this table in Raw Data' };
    }
    // T1278 (the maintainer): a record LAYOUT still has no url, but a RECORD does, and the
    // layout is a property of the TABLE -- so opening any of its records lands on
    // the broken layout. The scan carries one sample row for exactly this, and the
    // open goes through the `edablo:open-record` event rather than a url because the
    // url cannot carry a layoutId: two of the five broken layouts on northwind are NOT
    // the table's default one, so a url jump would have opened a healthy layout
    // and looked like the report was lying.
    if ((d.source === 'record_layout' || d.source === 'record_form')
        && iss.table_id != null && d.sample_row_id != null) {
      // T1284 (the maintainer): landing in FRONT of a collapsed section is half a
      // navigation. The open-at-section deep link has existed since T248 and
      // only ever lacked someone to tell it which section -- the scan carries it
      // now, so the record opens with the broken section already unfolded.
      return { open: { tableId: iss.table_id, rowId: d.sample_row_id,
                       layoutId: d.layout_id || null,
                       sectionId: d.section_id || undefined },
               hint: 'Open a record of this table on the layout that is broken' };
    }
    return null;
  }
  return null;
}

// The second line of a row: WHERE it is, then WHAT is wrong, in the domain's own
// terms. One shared sentence across domains would have to be vague enough to fit
// all three, and vague is the one thing a diagnostic line cannot be.
function subtitle(iss) {
  const d = iss.detail || {};
  if (iss.domain === 'field') {
    const dead = d.broken_of || [];
    // T1468: `broken_of` carries what Baserow returned, and when it has no name
    // that is the STORAGE key -- "points at deleted _cr_linkcount_8890". The owner
    // this panel is written for has never seen that string and cannot act on it,
    // so a key is rewritten as "a deleted field (id 8890)": same information,
    // in words, with the number kept for whoever does look it up.
    const named = dead.map(x => {
      const t = String(x);
      const m = /^(?:_[a-z_]*|field)_?(\d+)$/.exec(t);
      return m ? `a deleted field (id ${m[1]})` : t;
    });
    return named.length
      ? `${iss.table_name || `Table ${iss.table_id}`} · points at ${named.join(', ')}`
      : `${iss.table_name || `Table ${iss.table_id}`} · broken reference, target name lost`;
  }
  if (iss.domain === 'webhook') {
    const n = d.failed_triggers || 0;
    const where = iss.table_name || `Table ${iss.table_id}`;
    return d.active === false
      ? `${where} · switched off by Baserow after ${n} failed deliver${n === 1 ? 'y' : 'ies'}`
      : `${where} · ${n} failed deliver${n === 1 ? 'y' : 'ies'}`;
  }
  if (iss.domain === 'automation') {
    const when = d.last_run ? new Date(d.last_run).toLocaleString() : 'unknown time';
    return `${iss.table_name || 'Automations'} · last run failed (${when})`;
  }
  // T1277: name the SETTING, not the key. "Grouping points at a deleted field"
  // is what sends someone to the right chapter; `rows.group.fieldId` is what
  // sent the maintainer to the wrong one.
  if (iss.domain === 'config') {
    const kinds = (d.kinds || []).join(', ').toLowerCase() || 'a setting';
    const where = iss.table_name ? `${iss.table_name} · ` : '';
    // T1282 (the maintainer: "ja jestem w designer i nie odniesie mnie do publish").
    // The scan reads the draft AND the published copy and unions them, so a row
    // can describe a setting the Designer no longer contains. Saying only "points
    // at a deleted field" then sends the reader to a place that is already
    // correct -- and being sent somewhere correct and told it is broken is the
    // same complaint T1281 fixed, one layer up. `fix_by` comes from the server
    // because the rule is the server's, not a shape the client should re-derive.
    return `${where}${kinds} points at a deleted field`;
  }
  return iss.table_name || '';
}

// T1283 (the maintainer: "nie widze czy w published czy w draft sa te bledy"). T1282 put
// the answer at the END of the sub-line, and the sub-line is `truncate` -- so it
// read "... — already fixed…" and the part that mattered was the part cut off.
// Worse, a row broken in BOTH copies got no words at all, and absence is not a
// signal anyone can read: two rows looked identical and meant different work.
//
// So it is a CHIP, outside the truncating text and present on every config row,
// naming all three states rather than only the exceptional one. Short on purpose
// -- a chip that wraps is a chip that pushes the title out of the row.
const NS_CHIP = {
  publish: { text: 'Publish', tone: 'warn',
             hint: 'Already fixed in the Designer. It is still broken for users until you publish.' },
  live:    { text: 'Draft + Live', tone: 'plain',
             hint: 'Broken in what you are editing and in what users see.' },
  draft:   { text: 'Draft', tone: 'plain',
             hint: 'Broken in what you are editing. Users do not see it yet.' },
};

function nsChip(iss) {
  if (iss.domain !== 'config') return null;
  const d = iss.detail || {};
  const nss = d.namespaces || [];
  if (d.fix_by === 'publish') return NS_CHIP.publish;
  if (!nss.length) return null;                       // unknown -> say nothing rather than guess
  return nss.length === 1 && nss[0] === 'draft' ? NS_CHIP.draft : NS_CHIP.live;
}

export default function HealthPill() {
  const openRec = useOpenRecord();   // T1484
  const issues = useHealthIssues();
  const { setPreviewMode } = usePreview() ?? {};
  const [open, setOpen] = useState(false);
  const [pos, setPos]   = useState({ top: 0, right: 0 });
  const btnRef = useRef(null);
  const navigate = useNavigate();
  const { boxRef: panelRef, sizeStyle, startResize } = useModalResize({
    minW: HP_MIN_W, minH: HP_MIN_H, centered: false, anchor: 'right',
    initial: hpSize.load, onCommit: hpSize.save,
  });
  useEscapeKey(() => setOpen(false), open);

  const worst = worstSeverity(issues);

  // Group by domain, preserving the scan's order inside each group.
  const groups = useMemo(() => {
    const by = new Map();
    for (const iss of issues) {
      const d = iss?.domain || 'other';
      if (!by.has(d)) by.set(d, []);
      by.get(d).push(iss);
    }
    return Array.from(by.entries());
  }, [issues]);

  // Table names ride on the scan itself (health_scan carries table_name), so
  // opening the drawer costs nothing. The first draft resolved ids with a
  // separate /api/raw/tables call and that was wrong twice over: an extra
  // round-trip, and a 403 for a designer who is not owner -- who then read
  // "Table 1132" instead of a name, in the one panel whose whole job is to say
  // WHERE the problem is.
  const toggle = () => {
    if (!open) {
      const r = btnRef.current?.getBoundingClientRect();
      if (r) setPos({ top: r.bottom + 6, right: Math.max(8, window.innerWidth - r.right) });
    }
    setOpen(o => !o);
  };

  // "Take me to it". Raw Data refuses to render outside Designer (useRawAccess
  // -> canEditInterface -> !previewMode), so a deep-link fired from Live would
  // bounce off the route guard and land the user on the home page — the exact
  // 26-tables-to-click problem this feature exists to end. Switching the mode is
  // therefore part of the navigation, not a side effect of it: the button says
  // so, and the mode pill undoes it in one click.
  const goTo = (iss) => {
    const dest = destination(iss);
    if (!dest) return;
    setOpen(false);
    if (getInterfaceMode() !== 'design') {
      setInterfaceMode('design');
      setPreviewMode?.(false);   // owns the _preview flag syncInterfaceMode reads back
    }
    // T1278: an in-app open, not a reload. The record stack listens for this on
    // every surface that hosts it (an interface page, Raw Data) and appends the
    // overlay to the CURRENT path, which is what lets the layoutId travel -- it
    // is deliberately not part of the url (see RecordHostStack's header).
    if (dest.open) {
      // T1484: the hard-coded 0 is now what the hook reads anyway -- this pill
      // lives in the Topbar, outside every record surface. Identical today, and
      // right rather than lucky if the pill ever moves.
      openRec(dest.open);
      return;
    }
    // T1284: in-app navigation + the event, exactly as navigateToUsage does --
    // NOT a full reload. Measured: with `location.assign` the payload was
    // written, survived the load and was never consumed; the same payload
    // dispatched as an event on the same page expands the section every time.
    // A reload restarts the app, and the reveal effect's first pass happens
    // before the page config it must match has landed. The in-app path keeps the
    // app warm and the event arrives when there is something to reveal.
    if (dest.reveal) {
      writeReveal(dest.reveal);
      navigate(dest.path);
      window.dispatchEvent(new CustomEvent('edablo:reveal-row'));
      return;
    }
    window.location.assign('/panel' + dest.path);
  };

  // Nothing broken = no pill. An always-on "all good" badge is a light that only
  // ever means "ignore me", and the one thing this signal cannot afford is to be
  // trained out of the user's attention.
  if (issues.length === 0) return null;

  const label = `${issues.length} configuration problem${issues.length === 1 ? '' : 's'} — click for detail`;

  return (
    <div className="relative flex items-center">
      <button type="button" ref={btnRef} onClick={toggle}
        title={label} aria-label={label}
        className="relative flex-shrink-0 p-1.5 rounded-lg text-fg-muted hover:text-fg hover:bg-surface-2 transition-colors">
        <AlertTriangle size={16} style={{ color: sevColor(worst) }} />
        <span className="absolute -top-0.5 -right-0.5 min-w-[14px] h-[14px] px-[3px] rounded-full text-2xs font-semibold flex items-center justify-center border"
              style={{ background: sevColor(worst), color: '#fff' /* edablo-lint-allow-literal (white on danger) */, borderColor: 'var(--surface)' }}>
          {issues.length > 9 ? '9+' : issues.length}
        </span>
      </button>

      {open && portal(
        <>
          <div className="fixed inset-0" style={{ zIndex: 199 }} onClick={() => setOpen(false)} />
          <div ref={panelRef}
               className="fixed flex flex-col bg-popover border border-line rounded-xl shadow-menu"
               style={{ top: pos.top, right: pos.right, zIndex: 200, ...(sizeStyle || {}) }}>
            {/* The scroller is INSIDE: an absolutely positioned grip on a box
                with `overflow-auto` scrolls away with the content and is clipped
                by it. */}
            <div className="overflow-auto py-1 flex-1 min-h-0">
            <div className="px-3 py-1">
              <span className="text-2xs font-medium text-fg-faint uppercase tracking-wide">Health</span>
            </div>
            {/* T1468: the rows are buttons that navigate to where the problem can be
                fixed, and the only thing saying so was a `title` -- a hover, which
                is nothing on a touch screen and easy to miss on a desktop. The
                panel's whole job is "there is a problem and here is where". */}
            {groups.length > 0 && (
              <div className="px-3 pb-1 text-2xs text-fg-faint" data-health-hint="1">Click a row to open where it can be fixed.</div>
            )}

            {groups.map(([domain, list]) => (
              <div key={domain}>
                <div className="px-3 pt-2 pb-1 text-2xs font-semibold text-fg-2">
                  {domainLabel(domain)} <span className="text-fg-faint font-normal">· {list.length}</span>
                </div>
                {list.map((iss, i) => {
                  const dest = destination(iss);
                  const chip = nsChip(iss);
                  return (
                    <button key={`${domain}-${iss.entity_key || iss.field_key || i}`} type="button"
                      onClick={() => goTo(iss)}
                      disabled={!dest}
                      title={dest?.hint || chip?.hint}
                      className={'w-full flex items-start gap-2 px-3 py-2 text-left transition-colors '
                        + (dest ? 'hover:bg-surface-2' : 'cursor-default')}
                      style={{ borderLeft: '3px solid ' + sevColor(iss.severity) }}>
                      <div className="min-w-0 flex-1">
                        <div className="text-xs font-medium text-fg truncate">{iss.title || iss.field_key}</div>
                        <div className="text-2xs text-fg-faint truncate">{subtitle(iss)}</div>
                      </div>
                      {chip && (
                        <span title={chip.hint}
                          className={'shrink-0 mt-0.5 px-1.5 py-0.5 rounded-lg text-2xs font-medium border '
                            + (chip.tone === 'warn'
                                ? 'border-warn text-warn'
                                : 'border-line text-fg-faint')}>
                          {chip.text}
                        </span>
                      )}
                    </button>
                  );
                })}
              </div>
            ))}
            </div>
            <ResizeHandle onPointerDown={startResize} title="Drag to resize" />
          </div>
        </>
      )}
    </div>
  );
}
