// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/proposalSummary.js -- T2073 (AI Builder E): a proposal's ops, said in words.
//
// The review page shows WHAT WILL HAPPEN, not the JSON that makes it happen (the
// JSON is one click away, under "Show details"). So every op kind gets a sentence
// here, plus the bits the page draws next to it: a field-type icon, the list of a
// page's widgets, the menu entries that appear.
//
// PURE and import-free on purpose: frontend/scripts/test_proposal_summary.cjs
// loads this file as source and runs it under plain node, the same way the
// other utils tests do. The table/field NAMES come in through `ctx` (the page
// fetches the schema once); without them a sentence falls back to the id,
// which is uglier but never wrong.
//
// A kind this file does not know still gets a line ("Other change: <kind>") --
// the summary must never be SHORTER than the proposal, or the review would hide
// exactly the op nobody thought to describe.

function tableName(ctx, id) {
  if (id == null) return 'a table';
  const t = (ctx?.tables || []).find(x => String(x.id) === String(id));
  return t?.name ? `"${t.name}"` : `table ${id}`;
}

function fieldName(ctx, tableId, fieldId) {
  const t = (ctx?.tables || []).find(x => String(x.id) === String(tableId));
  const fid = String(fieldId ?? '').replace(/^field_/, '');
  const f = (t?.fields || []).find(x => String(x.id) === fid);
  return f?.name ? `"${f.name}"` : `field ${fid}`;
}

// Every widget of every view of a page config, flat: [{type, title, tableId}].
// T2519: a name for something an earlier step of the same proposal makes (state/proposalPackage.js
// has the same test; repeated here because this file stays import-free for its node test).
const REF = /^\$(table|tableText|field|fieldId|row):.+/s;
const hasRefs = (v) => (typeof v === 'string' ? REF.test(v)
  : Array.isArray(v) ? v.some(hasRefs)
  : v && typeof v === 'object' ? Object.entries(v).some(([k, x]) => REF.test(k) || hasRefs(x)) : false);
const opHasRefs = (op) => hasRefs(op?.target) || hasRefs(op?.payload);

export function pageWidgets(cfg) {
  const out = [];
  for (const v of (Array.isArray(cfg?.views) ? cfg.views : [])) {
    for (const s of (Array.isArray(v?.sections) ? v.sections : [])) {
      const body = s?.body || {};
      const list = Array.isArray(body.layout) ? body.layout : (body.widget ? [body.widget] : []);
      for (const w of list) {
        if (!w || typeof w !== 'object') continue;
        const c = w.config || {};
        out.push({
          type: String(w.type || 'widget'),
          title: String(c.title || c.label || '').trim(),
          // A data widget (table/kanban/...) keeps its table in `shared`, not `config`.
          tableId: w.shared?.tableId ?? c.tableId ?? null,
        });
      }
    }
  }
  return out;
}

// Menu entries the proposal ADDS: every (section, subsection) pair in `after`
// whose id is absent from `before`. A section that is new is reported with all
// its entries; renames and removals are not "new entries" and are counted apart.
// ⚠ The STORED menu (full_config.json, what sidebar.save writes and
// /api/sidebar/config returns as `full`) keeps a section's entries under `subs`;
// `subsections` is the shape /api/menu SERVES. Read both -- reading only the
// served name made every new entry of a real proposal invisible (measured on
// sandbox while verifying this ticket).
const subsOf = (s) => (Array.isArray(s?.subs) ? s.subs : Array.isArray(s?.subsections) ? s.subsections : []);

export function menuDiff(before, after) {
  const secs = (x) => (Array.isArray(x?.sections) ? x.sections : []).filter(s => s && !s.system);
  const index = (x) => {
    const sections = new Map();
    const subs = new Map();
    const order = new Map();
    for (const s of secs(x)) {
      const sid = String(s.id);
      sections.set(sid, s.label || sid);
      order.set(sid, subsOf(s).filter(Boolean).map(sub => String(sub.id)));
      for (const sub of subsOf(s)) if (sub) subs.set(String(sub.id), { label: sub.label || String(sub.id), sid });
    }
    return { sections, subs, order };
  };
  const b = index(before);
  const a = index(after);
  const added = [];
  const newSections = [];
  const removedSections = [];
  const renamed = [];
  const moved = [];
  const removedEntries = [];
  for (const [sid, label] of a.sections) {
    if (!b.sections.has(sid)) newSections.push(label);
    else if (b.sections.get(sid) !== label) renamed.push({ kind: 'section', from: b.sections.get(sid), to: label });
  }
  for (const [sid, label] of b.sections) if (!a.sections.has(sid)) removedSections.push(label);
  for (const [id, sub] of a.subs) {
    const old = b.subs.get(id);
    if (!old) { added.push({ section: a.sections.get(sub.sid), label: sub.label, pageId: id }); continue; }
    if (old.label !== sub.label) renamed.push({ kind: 'entry', from: old.label, to: sub.label });
    if (old.sid !== sub.sid) moved.push({ label: sub.label, from: b.sections.get(old.sid), to: a.sections.get(sub.sid) });
  }
  for (const [id, sub] of b.subs) if (!a.subs.has(id)) removedEntries.push({ label: sub.label, section: b.sections.get(sub.sid) });
  const sameSecs = [...b.sections.keys()].join('|') === [...a.sections.keys()].join('|');
  const sameSubs = [...b.order].every(([sid, ids]) => !a.order.has(sid) || ids.filter(i => a.subs.has(i)).join('|') === a.order.get(sid).filter(i => b.subs.has(i)).join('|'));
  const reordered = !(sameSecs && sameSubs);
  return { added, newSections, removed: removedEntries.length, removedEntries, removedSections,
           renamed, moved, reordered };
}

/**
 * ops -> [{ kind, icon, text, fieldType?, widgets?, menu?, pageId?, tableId? }]
 * icon: 'table' | 'field' | 'page' | 'menu' | 'layout' | 'form' | 'row' | 'template' | 'automation' | 'other'
 * ctx:  { tables: [{id, name, fields:[{id,name,type}]}], sidebarBefore }
 */
export function summarizeOps(ops, ctx = {}) {
  const items = [];
  for (const op of (Array.isArray(ops) ? ops : [])) {
    const t = op?.target || {};
    const p = op?.payload || {};
    switch (op?.kind) {
      case 'table.create':
        items.push({ kind: op.kind, icon: 'table', text: `New table "${p.name || '(unnamed)'}"` });
        break;
      case 'field.create':
        items.push({ kind: op.kind, icon: 'field', fieldType: p.type || null, tableId: t.tableId,
                     text: `New field "${p.name || '(unnamed)'}" in ${tableName(ctx, t.tableId)}` });
        break;
      case 'field.update': {
        const what = Object.keys(p).filter(k => k !== 'id');
        items.push({ kind: op.kind, icon: 'field', tableId: t.tableId,
                     text: `Change ${fieldName(ctx, t.tableId, t.fieldId)} in ${tableName(ctx, t.tableId)}`
                         + (what.length ? ` (${what.join(', ')})` : '') });
        break;
      }
      // T2116: EDABLO's own field settings -- named key by key, "off" said as off.
      case 'field_meta.save': {
        const parts = Object.entries(p).map(([k, v]) => (v === null || v === false ? `${k} off` : (v === true ? k : `${k} = ${JSON.stringify(v)}`)));
        items.push({ kind: op.kind, icon: 'field', tableId: t.tableId,
                     text: `Settings of ${fieldName(ctx, t.tableId, t.fieldId)} in ${tableName(ctx, t.tableId)}: ${parts.join(', ')}` });
        break;
      }
      case 'table_access.save': {   // T2562: the server's description names the roles
        const roles = Array.isArray(p.roles) ? p.roles : [];
        const who = !roles.length ? 'everyone in the workspace' : (roles.filter(r => r !== 'owner').join(', ') || 'only the owner');
        items.push({ kind: op.kind, icon: 'access', tableId: t.tableId, text: `Who sees ${tableName(ctx, t.tableId)}: ${who}` });
        break;
      }
      // T2113: the high-risk ops say what is LOST, in the first words.
      case 'field.type_change': {
        const to = p.type || p.target_type || '?';
        items.push({ kind: op.kind, icon: 'field', fieldType: to, tableId: t.tableId, highRisk: true,
                     text: `Change the TYPE of ${fieldName(ctx, t.tableId, t.fieldId)} in ${tableName(ctx, t.tableId)} to ${String(to).replace(/_/g, ' ')} — every cell is rewritten; values that do not fit are lost` });
        break;
      }
      case 'field.delete':
        items.push({ kind: op.kind, icon: 'field', tableId: t.tableId, highRisk: true,
                     text: `DELETE field ${fieldName(ctx, t.tableId, t.fieldId)} from ${tableName(ctx, t.tableId)} — with every value in it` });
        break;
      case 'table.delete':
        items.push({ kind: op.kind, icon: 'table', tableId: t.tableId, highRisk: true,
                     text: `DELETE table ${tableName(ctx, t.tableId)} — with all its fields and records` });
        break;
      case 'page.delete':   // T2228
        items.push({ kind: op.kind, icon: 'page', pageId: t.pageId, highRisk: true,
                     text: `DELETE page "${t.pageId}" — it leaves the menu now and is deleted at the next Publish (a copy goes to .history)` });
        break;
      case 'page.create':
      case 'page.save': {
        const widgets = pageWidgets(p);
        const label = p?.views?.[0]?.label || p?.title || t.pageId;
        items.push({ kind: op.kind, icon: 'page', pageId: t.pageId, widgets,
                     text: `${op.kind === 'page.create' ? 'New page' : 'Page'} "${label}"`
                         + (op.kind === 'page.save' ? ' is rewritten' : '')
                         + ` — ${widgets.length} widget${widgets.length === 1 ? '' : 's'}` });
        break;
      }
      case 'sidebar.save': {
        const menu = menuDiff(ctx.sidebarBefore || null, p);
        const q = (x) => `"${x}"`;
        const parts = [
          ...menu.newSections.map(x => `new section ${q(x)}`),
          ...menu.removedSections.map(x => `section ${q(x)} removed`),
          ...menu.added.map(e => `entry ${q(e.label)} added in section ${q(e.section)}`),
          ...menu.removedEntries.map(e => `entry ${q(e.label)} removed from section ${q(e.section)}`),
          ...menu.renamed.map(r => `${r.kind} ${q(r.from)} renamed to ${q(r.to)}`),
          ...menu.moved.map(m => `entry ${q(m.label)} moved from section ${q(m.from)} to ${q(m.to)}`),
        ];
        if (!parts.length) parts.push(menu.reordered ? 'order changed' : 'no changes');
        items.push({ kind: op.kind, icon: 'menu', menu, text: `Menu: ${parts.join('; ')}` });
        break;
      }
      case 'record_layout.save':
        items.push({ kind: op.kind, icon: 'layout', tableId: t.tableId,
                     text: `Record card of ${tableName(ctx, t.tableId)} is rewritten` });
        break;
      case 'record_form.save':
        items.push({ kind: op.kind, icon: 'form', tableId: t.tableId,
                     text: `Record forms of ${tableName(ctx, t.tableId)} are rewritten` });
        break;
      case 'row.create':
        items.push({ kind: op.kind, icon: 'row', tableId: t.tableId,
                     text: `New record in ${tableName(ctx, t.tableId)}` });
        break;
      case 'row.update_many':   // T2579
        items.push({ kind: op.kind, icon: 'row', tableId: t.tableId,
                     text: `${t.rows?.length} record(s) of ${tableName(ctx, t.tableId)} get the same ${Object.keys(p).map(k => `"${k}"`).join(', ')}` });
        break;
      case 'row.shift':   // T2580
        items.push({ kind: op.kind, icon: 'row', tableId: t.tableId,
                     text: `${t.rows?.length} record(s) of ${tableName(ctx, t.tableId)} move by ${t.days} day(s)` });
        break;
      case 'row.move':   // T2580
        items.push({ kind: op.kind, icon: 'row', tableId: t.tableId,
                     text: `Record "${t.record}" of ${tableName(ctx, t.tableId)} moves ${{ before: 'above', after: 'below', first: 'to the top', last: 'to the bottom' }[t.place?.at]}${t.place?.record ? ` "${t.place.record}"` : ''}` });
        break;
      case 'row.duplicate':   // T2577
        items.push({ kind: op.kind, icon: 'row', tableId: t.tableId,
                     text: `A copy of record ${t.rowId} in ${tableName(ctx, t.tableId)}` });
        break;
      case 'row.trash':
        items.push({ kind: op.kind, icon: 'row', tableId: t.tableId,
                     text: `Record "${t.record}" is deleted from ${tableName(ctx, t.tableId)} (it goes to the trash)` });
        break;
      case 'comment.create':   // T2578
        items.push({ kind: op.kind, icon: 'row', tableId: t.tableId,
                     text: `${p.parent_comment_id ? 'A reply to a comment' : 'A comment'} on record "${t.record}"`
                         + (t.notify?.length ? `, notifies ${t.notify.map(x => x.name).join(', ')}` : '') });
        break;
      case 'comment.resolve':
        items.push({ kind: op.kind, icon: 'row', tableId: t.tableId,
                     text: `A comment on record "${t.record}" is marked ${p.resolved ? 'resolved' : 'open'}` });
        break;
      case 'row.update':
        items.push({ kind: op.kind, icon: 'row', tableId: t.tableId,
                     text: `Record ${t.rowId} in ${tableName(ctx, t.tableId)} changes (${Object.keys(p).length} value${Object.keys(p).length === 1 ? '' : 's'})` });
        break;
      case 'template.apply':
        items.push({ kind: op.kind, icon: 'template', pageId: p.pageId,
                     text: `Template "${t.templateId}" is applied` + (p.pageId ? ` as page "${p.pageId}"` : '') });
        break;
      case 'automation.create':
      case 'automation.node':
        items.push({ kind: op.kind, icon: 'automation', text: `Automation change (${op.kind})` });
        break;
      default:
        items.push({ kind: op?.kind, icon: 'other', text: `Other change: ${op?.kind || '(no kind)'}` });
    }
  }
  return items;
}

// Ops whose payload is a whole page config -- these are what the preview renders.
// T2519: `pending` = the page stands on a table or field an earlier step of the same
// proposal makes, so there is nothing to draw it from until Apply.
export function previewablePages(ops) {
  return (Array.isArray(ops) ? ops : [])
    .filter(op => (op?.kind === 'page.save' || op?.kind === 'page.create')
                  && op?.payload && Array.isArray(op.payload.views))
    .map(op => ({ pageId: op.target?.pageId || op.payload.pageId, config: op.payload,
                  pending: hasRefs(op.payload) }));
}

// T2260: ops whose payload is a whole record-card envelope ({layouts:[...]}) --
// what ProposalCardBeforeAfter draws, one per table.
export function previewableCards(ops) {
  return (Array.isArray(ops) ? ops : [])
    .filter(op => op?.kind === 'record_layout.save' && Array.isArray(op?.payload?.layouts)
                  && (op.target?.tableId ?? op.target?.table_id) != null && !opHasRefs(op))
    .map(op => ({ tableId: String(op.target.tableId ?? op.target.table_id), config: op.payload }));
}

// Where "Apply" lands: the first page the proposal writes, else nowhere.
export function landingPageId(ops) {
  const pages = previewablePages(ops);
  if (pages.length) return pages[0].pageId;
  const tpl = (Array.isArray(ops) ? ops : []).find(op => op?.kind === 'template.apply' && op?.payload?.pageId);
  return tpl ? tpl.payload.pageId : null;
}
