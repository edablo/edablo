// SPDX-License-Identifier: AGPL-3.0-or-later
// pages/AiProposalPage.jsx -- T2073 (AI Builder E): one AI proposal, reviewed before it happens.
//
// Epic T2068 invariant 3: a change to structure or interface is SHOWN first and
// made only after a person accepts it. A proposal arrives from the customer's own
// Claude through the connector (edablo_propose, T2072) and lands in
// panel.ai_proposals with status `proposed`; the link it returns opens this page.
//
// What the page does, and what it deliberately does not:
//   - says who proposed it, at whose request, when, and what it does IN WORDS.
//     T2248: the sentences come from the SERVER (row.description, built in
//     backend/proposal_describe.py from the ops and live names -- the connector's
//     chat gets the same ones); utils/proposalSummary stays as the fallback for a
//     backend that does not send them. The JSON is the last card, collapsed;
//   - T2248: a page the proposal changes is shown AFTER and BEFORE, with the added,
//     changed and removed sections outlined (components/ProposalBeforeAfter);
//   - draws every page the proposal writes with the real widget engine
//     (ProposalPagePreview) on real data, read-only. Looking writes NOTHING (KL-239);
//   - Apply runs the ops in THIS browser through state/proposalApply -- the user's
//     own routes and permissions, never a server-side executor (T1754 contract) --
//     and records the inverses as data, so Undo works later and from MCP too;
//   - Reject stores an optional reason that goes back to the model as feedback;
//   - it never publishes. Changes land in the draft; Release stays the owner's step.
//   - T2113: a HIGH-RISK proposal (field type change, field or table delete) shows
//     its IMPACT first -- how many cells hold a value, what a type change keeps and
//     loses (with samples), which pages / widgets / formulas / automations use the
//     object -- and Apply stays disabled until the reviewer types the object's
//     exact name. The server re-checks the name, makes the backup and only then
//     hands the lock back; the backup is downloadable from this page afterwards.
//
// Status moves are compare-and-set on the server (T2072): `applying` is taken
// BEFORE the first op runs, so the same proposal applied from MCP and from this
// page at once cannot run twice -- the loser gets a 409 and is told.
//
// T2146: `failed` and a stuck `applying` used to end here in "nothing to do
// here". They are the two states in which there IS something to do:
//   failed, steps recorded   -> Undo takes them back (the inverses were stored);
//   failed, nothing recorded -> Apply again, after the reviewer ticks that they
//                               checked what the last attempt left behind;
//   failed, backup made      -> neither: applying again would replace the backup;
//   applying, stale          -> Release (the tab that held the lock is gone).
import { friendlyError } from '../utils/friendlyError';
import { changesAccess } from '../state/proposalAccess';   // T2562
import { useCallback, useEffect, useMemo, useState } from 'react';
import { useNavigate, useParams, Link } from 'react-router-dom';
import {
  Sparkles, Table2, Columns3, FileText, PanelLeft, LayoutTemplate, ClipboardList, Rows3,
  Workflow, CircleHelp, ChevronLeft, AlertTriangle, Undo2, Eye, ShieldAlert, Download, Unlock, Check, X,
} from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { usePreview } from '../context/PreviewContext';
import { apiGet } from '../api/client';
import { AI_PROPOSAL_EVENT } from '../hooks/useAppSSE';
import { ProposedFormsContext } from '../context/ProposedFormsContext';
import { getProposal, getProposalImpact, getProposalBackup, getProposalUndoPlan, proposalOverlaps } from '../api/aiBuilder';
import { isHighRisk } from '../state/proposalOps';
import { applyStored, approveStored, undoStored, rejectStored, releaseStored, supersedeStored, dropStored, canApplyAgain, canUndo, restSteps } from '../state/aiProposalActions';
import { packageLine } from '../state/proposalPackage';
import { summarizeOps, previewablePages, previewableCards, landingPageId } from '../utils/proposalSummary';
import { FieldTypeIconBr } from '../utils/fieldTypeIcon';
import { canDesign, notPreviewing, previewRoles, roleLabel } from '../utils/roles';
import { ProposalActions, actionBtn } from '../components/ProposalReview';
import ProposalBeforeAfter from '../components/ProposalBeforeAfter';
import ProposalCardBeforeAfter from '../components/ProposalCardBeforeAfter';
import { StatusChip, FreshnessChip, STATUS_COPY, whoLine, fmtWhen } from '../components/AiProposalBits';
import { SupersedeOffer, SupersededBy } from '../components/AiProposalSuperseded';
import { ConnectorApproval } from '../components/AiProposalApproval';
import ViewAsMenu from '../components/ViewAsMenu';
import Spinner from '../components/Spinner';
import { showToast } from '../utils/toast';
import { ACCENT } from '../constants';

const status0 = (row) => row?.status || '';
const SOURCE_WORDS = { mcp: 'connector (your own Claude)', panel: 'panel', assistant: 'assistant in the panel' };
const ICONS = {
  access: Eye, table: Table2, field: Columns3, page: FileText, menu: PanelLeft, layout: LayoutTemplate,
  form: ClipboardList, row: Rows3, template: LayoutTemplate, automation: Workflow, other: CircleHelp,
};

function Card({ title, children, right = null }) {
  return (
    <section className="rounded-xl shadow-sm p-4 min-w-0"
             style={{ background: 'var(--surface, #fff)', border: '1px solid var(--line, #e5e7eb)' }}>
      {(title || right) && (
        <div className="flex items-center gap-2 mb-3 min-w-0">
          {title && <p className="text-2xs uppercase tracking-wide font-semibold text-fg-muted flex-1 min-w-0">{title}</p>}
          {right}
        </div>
      )}
      {children}
    </section>
  );
}

// T2113: one line about the backup a high-risk proposal carries.
function BackupLine({ backup }) {
  const snap = backup?.snapshot;
  return (
    <p className="text-2xs text-fg-muted" data-backup-line>
      Backup: {backup.exported ?? 0} of {backup.rowCount ?? 0} {backup.kind === 'table.delete' ? 'rows' : 'values'} exported
      {backup.truncated ? ' (cut at the size limit)' : ''}
      {snap ? ` · data snapshot #${snap.id}${snap.reused ? ' (existing)' : ''}` : ''}
      {backup.trashHours ? ` · trash window ${backup.trashHours} h` : ''}
    </p>
  );
}

// T2113: the typed-name confirm of Raw Data's delete dialogs, on the review page.
// The server checks the same name on the `applying` transition; this only keeps
// the button quiet until it matches.
function HighRiskConfirm({ kind, objectName, typed, setTyped, trashHours }) {
  const what = kind === 'table.delete' ? 'table' : 'field';
  return (
    <div className="space-y-1" data-high-risk-confirm>
      <label className="block text-xs font-medium text-fg">
        Type the exact name {objectName ? <>— <b>{objectName}</b> —</> : ''} of the {what} to confirm
      </label>
      <input value={typed} onChange={e => setTyped(e.target.value)} placeholder={objectName || ''}
        autoComplete="off" spellCheck={false}
        className="w-full sm:w-80 rounded-lg px-2 py-1.5 text-sm"
        style={{ background: 'var(--surface, #fff)', border: '1px solid var(--line, #e5e7eb)', color: 'var(--fg)' }} />
      <p className="text-2xs text-fg-muted">
        A backup is made before the change (values exported into this proposal{kind === 'table.delete' ? ', plus a data snapshot' : ''}).
        {kind === 'field.type_change'
          ? ' Undo restores the type and writes the backed-up values back into cells nobody edited since; edited cells are kept.'
          : ` Undo restores from the trash for ${trashHours ?? 72} h; after that the backup is what remains.`}
      </p>
    </div>
  );
}

// T2450: what Undo will do with the values of a type change, read BEFORE the
// click (GET .../undo-plan): cells that get their earlier value back, cells edited
// since that are kept, and the cases where no value is written at all.
function UndoValuesNote({ row }) {
  const [plan, setPlan] = useState(null);
  const has = (row.inverse_ops || []).some(i => i?.kind === 'field.restore_type');
  useEffect(() => {
    if (!has) return undefined;
    let live = true;
    getProposalUndoPlan(row.id).then(p => { if (live) setPlan(p); }, () => { if (live) setPlan({ fields: [], failed: true }); });
    return () => { live = false; };
  }, [row.id, has]);
  if (!has || !plan) return null;
  if (plan.failed) return <p className="text-2xs text-fg-muted" data-undo-values>What Undo does with the values could not be read; it writes back only cells nobody edited.</p>;
  return (
    <div className="text-xs text-fg space-y-0.5" data-undo-values>
      {(plan.fields || []).map(f => (
        <p key={f.fieldId} style={{ overflowWrap: 'anywhere' }}>
          {f.keptReason === 'not_recorded' && <>Field <b>{f.name}</b>: the type goes back, no values are written — this proposal was applied before the values it left were recorded (Download backup has them).</>}
          {f.keptReason === 'changed_again' && <>Field <b>{f.name}</b> was changed again since the proposal; Undo leaves it as it is.</>}
          {f.keptReason === 'not_cells' && <>Field <b>{f.name}</b>: the type goes back, its values are not plain cells and are not written.</>}
          {!f.keptReason && <>Field <b>{f.name}</b>: cells that get their earlier value back: <Num n={(f.putBack || []).length} />; cells edited since the change, kept as they are: <Num n={f.keptEdited} />.</>}
        </p>
      ))}
    </div>
  );
}

function Num({ n }) {
  return <b>{n == null ? '?' : n}</b>;
}

// T2113: the impact of a high-risk op, in words and short lists. Everything here is
// what the server read a moment ago (GET .../impact) -- nothing is computed in the
// browser, so the review and the chat's `will` say the same numbers.
function ImpactBody({ impact, err }) {
  if (err) return <p className="text-xs" style={{ color: 'var(--danger, #dc2626)' }}>{err}</p>;
  if (!impact) return <p className="text-xs text-fg-muted">Reading the impact…</p>;
  const deps = impact.dependencies || {};
  const cfg = deps.config || [];
  const fields = [...(deps.usedBy || []), ...(deps.deep || []), ...(deps.crossDependants || []), ...(deps.incomingLinks || [])];
  const autos = deps.automations || [];
  const conv = impact.convert;
  const tname = impact.table?.name ? `"${impact.table.name}"` : `table ${impact.table?.id}`;
  return (
    <div className="space-y-2 text-sm" data-impact={impact.kind}>
      {impact.kind === 'table.delete' && (
        <p>Table {tname}: <Num n={impact.rowCount} /> record(s) and <Num n={impact.fieldCount} /> field(s) are deleted.
          {' '}Recoverable from the trash for {impact.trashHours} h.
          {impact.recentSnapshot ? ' A data snapshot from the last 48 h exists.' : ' A data snapshot will be made before the delete.'}</p>
      )}
      {impact.kind === 'field.delete' && (
        <p>Field <b>"{impact.field?.name}"</b> ({impact.field?.type}) in {tname}: <Num n={impact.rowsWithValue} /> record(s) hold a value that is deleted with it.
          {impact.computed ? ' The field is computed — no typed values are lost, only its definition.' : ''}
          {' '}Recoverable from the trash for {impact.trashHours} h.</p>
      )}
      {impact.kind === 'field.type_change' && (
        <>
          <p>Field <b>"{impact.field?.name}"</b> in {tname}: <b>{impact.field?.type}</b> → <b>{impact.targetType}</b>.
            {' '}<Num n={impact.rowsWithValue} /> record(s) hold a value.</p>
          {conv && (
            <p data-impact-convert={conv.preserves}>
              {conv.preserves === 'all' && <>All values carry over{conv.rows ? ` (${conv.rows} checked)` : ''}.</>}
              {conv.preserves === 'partial' && <><b>{conv.keep}</b> value(s) are kept, <b style={{ color: 'var(--danger, #dc2626)' }}>{conv.drop} are LOST</b> because they do not fit the new type.</>}
              {conv.preserves === 'transform' && <>Values are transformed, none deleted{conv.checked != null ? ` (${conv.checked} become checked)` : ''}.</>}
              {conv.preserves === 'none' && <b style={{ color: 'var(--danger, #dc2626)' }}>No value survives this conversion.</b>}
              {(conv.preserves === 'unknown' || !conv.preserves) && <>No exact preview for this pair — values that do not fit the new type are cleared.</>}
              {conv.note ? <span className="text-fg-muted"> {conv.note}</span> : null}
            </p>
          )}
          {conv?.dropSamples?.length > 0 && (
            <p className="text-xs text-fg-muted">Examples of values that will be lost: {conv.dropSamples.map(x => `"${x}"`).join(', ')}</p>
          )}
          {impact.relational && <p className="text-xs text-fg-muted">The link is converted to its displayed names; it cannot be turned back into a link automatically. Undo restores the original links from the backup.</p>}
        </>
      )}
      {(cfg.length > 0 || fields.length > 0 || autos.length > 0) ? (
        <div className="text-xs space-y-1" data-impact-deps>
          <p className="font-medium" style={{ color: 'var(--danger, #dc2626)' }}>Will break after this change:</p>
          {cfg.length > 0 && (
            <ul className="ml-4 list-disc">
              {cfg.slice(0, 20).map((u, i) => <li key={i}>{u.source || 'page'} “{u.label}”{u.section ? ` (${u.section})` : ''}{u.kinds?.length ? ` — ${u.kinds.join(', ')}` : ''}</li>)}
              {cfg.length > 20 && <li>… and {cfg.length - 20} more</li>}
            </ul>
          )}
          {fields.length > 0 && (
            <ul className="ml-4 list-disc">
              {fields.slice(0, 20).map((f, i) => <li key={i}>field “{f.name}” ({f.type}) in “{f.tableName || f.tableId}”</li>)}
              {fields.length > 20 && <li>… and {fields.length - 20} more</li>}
            </ul>
          )}
          {autos.length > 0 && (
            <ul className="ml-4 list-disc">
              {autos.slice(0, 20).map((a, i) => <li key={i}>automation “{a?.name || a?.id || a}”</li>)}
            </ul>
          )}
        </div>
      ) : (
        <p className="text-xs text-fg-muted">No page, widget, formula or automation uses it.</p>
      )}
    </div>
  );
}

// The card at the bottom: what can be DONE with the proposal in its current
// state. Carved out of AiProposalPage (T2146) when the two states that used to
// end in "nothing to do here" -- failed, and a stuck applying -- got their
// actions; everything it reads comes in as props, it owns no state.
function ProposalDecision({
  row, ops, busy, error, setError, previewing, highRisk, switchOff, impact, objectName, nameOk,
  typed, setTyped, rejecting, setRejecting, reason, setReason, checked, setChecked,
  onApply, onApplyRest, onReject, onUndo, onRelease, downloadBackup, onApprove,
}) {
  const status = row.status;
  const again = canApplyAgain(row);
  const undoable = canUndo(row);
  const rest = restSteps(row);
  const backup = row.backup || null;
  return (
    <Card>
      {status === 'proposed' && !rejecting && (
        <div className="space-y-2">
          {previewing && (
            <p className="text-2xs text-fg-muted">
              You are previewing as a role. Switch back to Designer to apply — the changes are made with your own permissions.
            </p>
          )}
          {highRisk && switchOff && (
            <p className="text-xs flex items-start gap-1" role="alert" style={{ color: 'var(--danger, #dc2626)' }} data-high-risk-off>
              <ShieldAlert size={14} style={{ flexShrink: 0, marginTop: 1 }} />
              High-risk structure changes are switched off for this workspace. The owner can enable them under Workspace › AI.
            </p>
          )}
          {highRisk && !switchOff && (
            <HighRiskConfirm kind={impact?.impact?.kind} objectName={objectName} typed={typed} setTyped={setTyped}
                             trashHours={impact?.impact?.trashHours} />
          )}
          <ProposalActions busy={busy} error={error}
            canApply={!previewing && (!highRisk || (nameOk && !switchOff && !!impact))}
            applyLabel={ops.some(o => o?.kind === 'row.trash') ? 'Delete'
              : highRisk || changesAccess(ops) || ops.some(o => o?.kind?.startsWith('comment.') || ['row.update_many', 'row.shift', 'row.move'].includes(o?.kind))
                ? 'Apply this change' : 'Apply to draft'} discardLabel="Reject" busyLabel="Applying…"
            onApply={onApply} onDiscard={() => { setRejecting(true); setError(''); }} />
          {(highRisk || row.risk === 'high') && (
            <ConnectorApproval row={row} busy={busy} onApprove={onApprove}
              canApprove={!previewing && (!highRisk || (nameOk && !switchOff && !!impact))} />
          )}
        </div>
      )}
      {status === 'proposed' && rejecting && (
        <div className="space-y-2">
          <label className="block text-xs font-medium text-fg">Why? <span className="text-fg-muted font-normal">(optional — the AI gets this as feedback)</span></label>
          <textarea value={reason} onChange={e => setReason(e.target.value)} rows={3} maxLength={2000}
            className="w-full rounded-lg px-2 py-1.5 text-sm"
            style={{ background: 'var(--surface, #fff)', border: '1px solid var(--line, #e5e7eb)', color: 'var(--fg)' }} />
          <ProposalActions busy={busy} error={error} applyLabel="Reject proposal" discardLabel="Back"
            busyLabel="Rejecting…" onApply={onReject} onDiscard={() => setRejecting(false)} />
        </div>
      )}
      {again && (
        <div className="space-y-2" data-proposal-apply-again>
          <label className="flex items-start gap-2 text-xs text-fg">
            <input type="checkbox" checked={checked} onChange={e => setChecked(e.target.checked)} className="mt-0.5" />
            <span>
              The last attempt did not finish cleanly (see “Last attempt” above). I have checked the data —
              applying again runs every step from the start.
            </span>
          </label>
          {previewing && (
            <p className="text-2xs text-fg-muted">You are previewing as a role. Switch back to Designer to apply.</p>
          )}
          {highRisk && !switchOff && (
            <HighRiskConfirm kind={impact?.impact?.kind} objectName={objectName} typed={typed} setTyped={setTyped}
                             trashHours={impact?.impact?.trashHours} />
          )}
          {error && <p className="text-2xs" role="alert" style={{ color: 'var(--danger, #dc2626)' }}>{error}</p>}
          {(() => {
            const off = busy || previewing || !checked || (highRisk && !(nameOk && !switchOff && !!impact));
            return (
              <button type="button" className="text-xs" style={actionBtn(true, off)} disabled={off} onClick={onApply}>
                <Check size={14} /> {busy ? 'Applying…' : 'Apply again'}
              </button>
            );
          })()}
        </div>
      )}
      {undoable && (
        <div className="space-y-2">
          {status === 'failed' && (
            <p className="text-xs text-fg-muted" data-proposal-kept>
              {row.inverse_ops.length} step(s) of the last attempt are still in the data. {rest
                ? `The other ${rest} were not sent. Apply the rest runs only those; Undo takes the saved ones back.`
                : 'Undo takes them back; it cannot be applied again while they are there.'}
            </p>
          )}
          <UndoValuesNote row={row} />
          {error && <p className="text-2xs" role="alert" style={{ color: 'var(--danger, #dc2626)' }}>{error}</p>}
          <div className="flex items-center gap-2 flex-wrap">
            {rest > 0 && (
              <button type="button" className="text-xs" style={actionBtn(true, busy || previewing)} disabled={busy || previewing}
                onClick={onApplyRest} data-proposal-apply-rest>
                <Check size={14} /> {busy ? 'Working…' : 'Apply the rest'}
              </button>
            )}
            <button type="button" className="text-xs" style={actionBtn(false, busy)} disabled={busy} onClick={onUndo}>
              <Undo2 size={14} /> {busy ? 'Undoing…' : (status === 'failed' ? 'Undo the applied steps' : 'Undo this proposal')}
            </button>
            {status === 'applied' && landingPageId(ops) && (
              <Link to={`/${encodeURIComponent(landingPageId(ops))}`} className="text-xs" style={actionBtn(true, false)}>
                Open the page
              </Link>
            )}
            {backup && (
              <button type="button" className="text-xs" style={actionBtn(false, busy)} disabled={busy} onClick={downloadBackup} data-backup-download>
                <Download size={14} /> Download backup
              </button>
            )}
          </div>
          {backup && <BackupLine backup={backup} />}
        </div>
      )}
      {status === 'applying' && (
        <div className="space-y-2" data-proposal-applying={row.stale ? 'stale' : 'fresh'}>
          <p className="text-xs text-fg-muted">
            {row.stale
              ? `Nobody has reported on this apply since ${fmtWhen(row.status_at)}${row.status_by ? ` (started by ${row.status_by})` : ''}. `
                + 'If that tab or connector is gone, release it — some steps may already be in the data, so check before applying again.'
              : 'Being applied right now — by your earlier click, another tab or a connector. If it never finishes, it can be released here after a few minutes without a report.'}
          </p>
          {error && <p className="text-2xs" role="alert" style={{ color: 'var(--danger, #dc2626)' }}>{error}</p>}
          {row.stale && (
            <button type="button" className="text-xs" style={actionBtn(false, busy)} disabled={busy} onClick={onRelease} data-proposal-release>
              <Unlock size={14} /> {busy ? 'Releasing…' : 'Release'}
            </button>
          )}
        </div>
      )}
      {(status === 'undone' || (status === 'failed' && !undoable)) && backup && (
        <div className="flex items-center gap-2 flex-wrap mb-2">
          <button type="button" className="text-xs" style={actionBtn(false, false)} onClick={downloadBackup} data-backup-download>
            <Download size={14} /> Download backup
          </button>
          <BackupLine backup={backup} />
        </div>
      )}
      {status === 'failed' && !undoable && !again && (
        <p className="text-xs text-fg-muted" data-proposal-dead-end>
          A backup was made before the last attempt, so it cannot be applied again — that would replace the backup.
          Download it, check the data, and ask for a new proposal.
        </p>
      )}
      {(status === 'rejected' || status === 'undone' || status === 'superseded') && (
        <>
          {error && <p className="text-2xs mb-1" role="alert" style={{ color: 'var(--fg)' }}>{error}</p>}
          <p className="text-xs text-fg-muted">{STATUS_COPY[status]} — nothing to do here.</p>
        </>
      )}
      <p className="mt-3 text-2xs text-fg-muted">
        {highRisk
          ? 'This change acts on the data structure itself — it is not a draft and needs no publish.'
          : changesAccess(ops)
          ? 'Who may see or edit data changes at once, without Publish. Pages, menus and forms in this proposal go to the draft.'
          : 'Changes go to the draft only. Publish them with the Publish button once you have checked them.'}
      </p>
    </Card>
  );
}

// T2248 / T2260: before / after of every page and every record card the proposal
// writes. `description` = the server's items (null when it sent none): marks,
// the page's menu name and the card's table come from there.
function ProposalPreviews({ ops, description, status, tables, user, setPreviewMode }) {
  const pages = useMemo(() => previewablePages(ops), [ops]);
  const cards = useMemo(() => previewableCards(ops), [ops]);
  // T2494: a page and its form can come in ONE proposal; until Apply the server has no such form to read.
  const forms = useMemo(() => (status !== 'proposed' ? null : Object.fromEntries(ops
    .filter(o => o?.kind === 'record_form.save' && Array.isArray(o.payload?.forms))
    .map(o => [o.target?.tableId, o.payload.forms]))), [ops, status]);
  const asRoles = previewRoles(user);
  const marksOf = (pageId) => description?.find(it => it.pageId === pageId && it.marks)?.marks || null;
  // T2260: the page by its menu name, "an unlisted page" without one (never its view label).
  const pageName = (pg) => {
    const it = description?.find(x => x.pageId === pg.pageId && x.icon === 'page');
    if (it) return it.pageTitle ? `"${it.pageTitle}"` : 'an unlisted page';
    return pg.config?.title || pg.pageId;
  };
  const cardOf = (tableId) => description?.find(it => it.kind === 'record_layout.save' && String(it.tableId) === String(tableId)) || null;
  const tableName = (tableId) => tables?.find?.(t => String(t.id) === String(tableId))?.name;
  return (
    <ProposedFormsContext.Provider value={forms}>
      {pages.filter(pg => pg.pending).map(pg => (
        <Card key={`pending-${pg.pageId}`} title={`Preview — ${pageName(pg)}`}>
          <p className="text-xs text-fg-muted" data-proposal-preview-pending>
            This page shows tables or fields that this same proposal creates, so there is no data to draw it from yet.
            Its widgets are listed above; the preview appears here once the proposal is applied. It arrives as a draft.
          </p>
        </Card>
      ))}
      {pages.filter(pg => !pg.pending).map(pg => (
        <Card key={pg.pageId}
              title={`${status === 'proposed' ? 'Before / after' : 'Preview'} — ${pageName(pg)}`}
              right={canDesign(user) ? (
                <span className="flex items-center gap-2 shrink-0">
                  <span className="text-2xs text-fg-muted hidden sm:inline-flex items-center gap-1">
                    <Eye size={12} /> {asRoles.length ? `as ${asRoles.map(r => roleLabel(r)).join(', ')}` : 'as you'}
                  </span>
                  <ViewAsMenu user={user} setPreviewMode={setPreviewMode} />
                </span>
              ) : null}>
          <ProposalBeforeAfter pageId={pg.pageId} config={pg.config} marks={marksOf(pg.pageId)}
                               compare={status === 'proposed'} />
          <p className="mt-2 text-2xs text-fg-muted">Real data, read-only. Nothing is saved while you look.</p>
        </Card>
      ))}

      {cards.map(cd => (
        <Card key={`card-${cd.tableId}`}
              title={`${status === 'proposed' ? 'Before / after' : 'Preview'} — record card of ${tableName(cd.tableId) ? `"${tableName(cd.tableId)}"` : 'this table'}`}>
          <ProposalCardBeforeAfter tableId={cd.tableId} config={cd.config} marks={cardOf(cd.tableId)?.marks || null}
                                   compare={status === 'proposed'} />
          <p className="mt-2 text-2xs text-fg-muted">A picture of the card on one real record. Nothing can be clicked and nothing is saved.</p>
        </Card>
      ))}
    </ProposedFormsContext.Provider>
  );
}

// T2519: a proposal for a whole small app -- the whole in one line, and one part taken
// out before applying (only when no later part needs it; otherwise the reason).
function PackageLine({ row, waiting }) {
  const line = packageLine(row?.package || row?.proposal?.package);
  if (!line) return null;
  return (
    <p className="text-sm text-fg font-medium" data-proposal-package style={{ overflowWrap: 'anywhere' }}>
      One proposal: {line}. {waiting ? 'Applied together with one approval, or not at all.' : ''}
    </p>
  );
}

function TakeOut({ part, index, busy, onDrop }) {
  if (!part) return null;
  const needed = part.needed.length > 0;
  return (
    <button type="button" className="text-2xs ml-auto shrink-0" data-proposal-drop={index}
            disabled={busy || needed} onClick={() => onDrop(index)} style={actionBtn(false, busy || needed)}
            title={needed ? `Cannot be taken out: ${part.needed.join('; ')}` : 'Take this part out of the proposal'}>
      <X size={12} /> Take out
    </button>
  );
}

function StaysIn({ part, index }) {
  if (!part?.needed.length) return null;
  return <p className="ml-6 text-2xs text-fg-muted" data-proposal-needed={index}>Stays in: {part.needed.join('; ')}.</p>;
}

export default function AiProposalPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const { user } = useAuth();
  const { setPreviewMode } = usePreview() || {};
  const [row, setRow] = useState(null);
  const [loadErr, setLoadErr] = useState('');
  const [tables, setTables] = useState([]);
  const [sidebarBefore, setSidebarBefore] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [rejecting, setRejecting] = useState(false);
  const [reason, setReason] = useState('');
  // T2113: the live impact of a high-risk op and the name the reviewer typed.
  const [impact, setImpact] = useState(null);
  const [impactErr, setImpactErr] = useState('');
  const [typed, setTyped] = useState('');
  // T2146: "I checked the data" -- the gate on applying a FAILED proposal again.
  const [checked, setChecked] = useState(false);
  // T2247: later proposals that carry some of this one's changes (waiting rows only).
  const [overlaps, setOverlaps] = useState(null);

  const reload = useCallback(async () => {
    try {
      setRow(await getProposal(id));
      setLoadErr('');
    } catch (e) {
      setLoadErr(e?.status === 404 ? 'This proposal does not exist in this workspace.' : friendlyError(e, { fallback: 'Could not load the proposal' }));
    }
  }, [id]);
  useEffect(() => { reload(); }, [reload]);
  // T2494: the author's own Claude can apply or undo this proposal while it is open here; the page went on saying "Waiting for review".
  useEffect(() => {
    let live = true;
    const follow = () => getProposal(id).then(r => { if (live) setRow(r); }, () => { /* the page keeps what it shows */ });
    window.addEventListener(AI_PROPOSAL_EVENT, follow);
    return () => { live = false; window.removeEventListener(AI_PROPOSAL_EVENT, follow); };
  }, [id]);

  const ops = useMemo(() => row?.proposal?.ops || [], [row]);

  // Names for the sentences, read once: the table list, the schema of each
  // table an op names, and the current menu (to tell new entries from old).
  // Failures here only make a sentence say "table 501" instead of a name.
  useEffect(() => {
    if (!ops.length) return;
    let off = false;
    (async () => {
      let list = [];
      try { list = await apiGet('/api/raw/tables'); } catch { list = []; }
      const wanted = [...new Set(ops.map(o => o?.target?.tableId).filter(v => v != null).map(String))];
      const withFields = await Promise.all((Array.isArray(list) ? list : []).map(async t => {
        if (!wanted.includes(String(t.id))) return t;
        try { const s = await apiGet(`/api/raw/tables/${t.id}/schema`); return { ...t, fields: s?.fields || [] }; }
        catch { return t; }
      }));
      if (!off) setTables(withFields);
      if (ops.some(o => o?.kind === 'sidebar.save')) {
        try { const sb = await apiGet('/api/sidebar/config?draft=1'); if (!off) setSidebarBefore(sb?.full ?? null); }
        catch { /* menu unknown: every entry reads as new, which over-reports rather than hides */ }
      }
    })();
    return () => { off = true; };
  }, [ops]);

  // T2248: the server's sentences when it sent them; else the browser's own summary.
  const served = Array.isArray(row?.description) && row.description.length === ops.length && ops.length > 0;
  const items = useMemo(
    () => (served ? row.description : summarizeOps(ops, { tables, sidebarBefore })),
    [served, row, ops, tables, sidebarBefore]);
  const highRisk = useMemo(() => isHighRisk({ ops }), [ops]);
  // T2519: which parts may still be taken out.
  const parts = status0(row) === 'proposed' && Array.isArray(row?.parts) && row.parts.length === items.length ? row.parts : null;

  // T2113: read the impact NOW -- not what it was when the proposal was made --
  // and only while there is a decision to make: after apply the object is in the
  // trash and the impact is history (the backup line says what was saved).
  const applyable = row?.status === 'proposed' || canApplyAgain(row);
  useEffect(() => {
    if (!highRisk || !row?.id || !applyable) return;
    let off = false;
    setImpact(null); setImpactErr('');
    getProposalImpact(row.id)
      .then(r => { if (!off) setImpact(r); })
      .catch(e => { if (!off) setImpactErr(e?.message || 'Could not read the impact of this change.'); });
    return () => { off = true; };
  }, [highRisk, row?.id, applyable]);

  useEffect(() => {
    setOverlaps(null);
    if (!row?.id || row.status !== 'proposed') return undefined;
    let off = false;
    proposalOverlaps(row.id).then(r => { if (!off) setOverlaps(r); }).catch(() => { /* older backend: no banner */ });
    return () => { off = true; };
  }, [row?.id, row?.status, row?.status_at]);

  if (!canDesign(user)) {
    return <div className="p-6 text-sm text-fg-muted">AI proposals are reviewed by a designer or the owner of this workspace.</div>;
  }
  if (loadErr) return <div className="p-6 text-sm" style={{ color: 'var(--danger, #dc2626)' }}>{loadErr}</div>;
  if (!row) return <Spinner />;

  const status = row.status;
  const previewing = !notPreviewing(user);

  async function run(fn, after) {
    setBusy(true); setError('');
    try {
      const r = await fn();
      if (r.message) setError(r.message);
      if (r.ok && after) { await after(r); return; }
      await reload();
    } finally {
      setBusy(false);
    }
  }
  const applyOnly = (rest) => run(() => applyStored(row, { confirmName: highRisk ? typed : '', rest }), async (r) => {
    showToast(highRisk ? 'Change applied — a backup was made first' : changesAccess(ops) ? 'Change applied' : 'Proposal applied to the draft', 'success');
    if (r.landing && !r.message) navigate(`/${encodeURIComponent(r.landing)}`);
    else await reload();
  });
  const onApply = () => applyOnly(false);
  const onApplyRest = () => applyOnly(true);
  const onApprove = () => run(() => approveStored(row, { confirmName: highRisk ? typed : '' }), async () => {
    showToast('Approved — the assistant can apply it now', 'success');
    await reload();
  });
  const onReject = () => run(() => rejectStored(row, reason), async () => { setRejecting(false); await reload(); });
  const onUndo = () => run(() => undoStored(row), async (r) => {
    if (!r.message) showToast(r.info ? `Proposal undone. ${r.info}` : 'Proposal undone', 'success');
    await reload();
  });
  const onDrop = (i) => run(() => dropStored(row, i), async () => { showToast('Taken out of the proposal', 'success'); await reload(); });
  const onRelease = () => run(() => releaseStored(row), async () => { showToast('Proposal released', 'success'); await reload(); });
  const onSupersede = (by) => run(() => supersedeStored(row, by), async () => { showToast('Proposal closed as superseded', 'success'); await reload(); });
  const again = canApplyAgain(row);

  const dropped = Array.isArray(row.dropped) ? row.dropped : [];
  const objectName = impact?.objectName || null;
  const nameOk = !!objectName && typed.trim() === String(objectName).trim();
  const switchOff = highRisk && impact && impact.highRiskEnabled === false;

  async function downloadBackup() {
    try {
      const b = await getProposalBackup(row.id);
      const blob = new Blob([JSON.stringify(b, null, 2)], { type: 'application/json' });
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = `edablo-backup-${row.id}.json`;
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 5000);
    } catch (e) {
      setError(e?.message || 'Could not download the backup');
    }
  }

  return (
    <div className="h-full overflow-y-auto overscroll-y-contain">
      <div className="p-4 sm:p-6 space-y-4 max-w-5xl mx-auto min-w-0" data-ai-proposal={row.id}>
        <Link to="/ai-proposals" className="inline-flex items-center gap-1 text-xs text-fg-muted">
          <ChevronLeft size={14} /> All AI proposals
        </Link>

        <header className="space-y-1 min-w-0">
          <div className="flex items-center gap-2 flex-wrap min-w-0">
            <Sparkles size={16} style={{ color: ACCENT, flexShrink: 0 }} />
            <h1 className="text-xl font-semibold text-fg min-w-0" style={{ overflowWrap: 'anywhere' }}>
              AI proposal — {whoLine(row)}
            </h1>
            <StatusChip status={status} stale={row.stale} />
            {status === 'proposed' && <FreshnessChip freshness={row.freshness} withReason />}
          </div>
          <p className="text-xs text-fg-muted">
            {fmtWhen(row.created_at)} · #{row.id}
            {row.status_at && status !== 'proposed' ? ` · ${STATUS_COPY[status] || status} ${fmtWhen(row.status_at)}${row.status_by ? ` by ${row.status_by}` : ''}` : ''}
          </p>
          {row.summary && <p className="text-sm text-fg" style={{ overflowWrap: 'anywhere' }}>{row.summary}</p>}
          <PackageLine row={row} waiting={status === 'proposed'} />
          <p className="text-2xs text-fg-muted flex items-center gap-2 flex-wrap" data-proposal-meta>
            <span>Source: {SOURCE_WORDS[row.source] || row.source || 'unknown'}</span>
            <span className="font-semibold rounded-full px-2 py-0.5" data-proposal-risk={row.risk || 'low'}
                  style={{ border: `1px solid ${row.risk === 'high' ? 'var(--danger, #dc2626)' : 'var(--line, #e5e7eb)'}`,
                           color: row.risk === 'high' ? 'var(--danger, #dc2626)' : 'var(--fg-muted)' }}>
              {row.risk === 'high' ? 'High risk' : row.risk === 'medium' ? 'Medium risk' : 'Low risk'}
            </span>
          </p>
        </header>

        {status === 'superseded' && <SupersededBy ids={row.superseded_by} />}
        {status === 'proposed' && !rejecting && (
          <SupersedeOffer overlaps={overlaps} lastAttemptFailed={!!row.error} busy={busy} onClose={onSupersede} />
        )}
        {status === 'superseded' && row.reject_reason && (
          <Card title="Why it was closed"><p className="text-sm" data-proposal-closed-reason>{row.reject_reason}</p></Card>
        )}
        {status === 'rejected' && row.reject_reason && (
          <Card title="Why it was rejected"><p className="text-sm">{row.reject_reason}</p></Card>
        )}
        {row.error && (status === 'failed' || status === 'proposed') && (
          <Card title="Last attempt">
            <p className="text-xs" style={{ color: 'var(--danger, #dc2626)' }}>{row.error}</p>
          </Card>
        )}

        {(row.notes || []).length > 0 && (
          <Card title="Before you apply">
            <ul className="space-y-1" data-proposal-notes>
              {row.notes.map((n, i) => (
                <li key={i} className="text-xs flex items-start gap-1" style={{ color: 'var(--danger, #dc2626)' }}>
                  <AlertTriangle size={12} style={{ flexShrink: 0, marginTop: 2 }} /> <span>{n.text}</span>
                </li>
              ))}
            </ul>
          </Card>
        )}

        <Card title="What will change">
          <ul className="space-y-2" data-proposal-changes>
            {items.map((it, i) => {
              const Ico = ICONS[it.icon] || CircleHelp;
              return (
                <li key={i} className="text-sm min-w-0">
                  <div className="flex items-start gap-2 min-w-0">
                    <span className="shrink-0 mt-0.5 text-fg-muted">
                      {it.fieldType ? <FieldTypeIconBr brType={it.fieldType} size={14} /> : <Ico size={14} />}
                    </span>
                    <span className="min-w-0" style={{ overflowWrap: 'anywhere', ...(it.highRisk ? { color: 'var(--danger, #dc2626)' } : {}) }}>
                      {it.text}
                      {it.fieldType && <span className="text-2xs text-fg-muted"> · {it.fieldType.replace(/_/g, ' ')}</span>}
                    </span>
                    <TakeOut part={parts?.[i]} index={i} busy={busy} onDrop={onDrop} />
                  </div>
                  <StaysIn part={parts?.[i]} index={i} />
                  {it.details?.length > 0 && (
                    <ul className="ml-6 mt-1 text-xs text-fg-muted space-y-0.5 list-disc pl-4" data-proposal-change-details>
                      {it.details.map((d, j) => <li key={j} style={{ overflowWrap: 'anywhere' }}>{d}</li>)}
                    </ul>
                  )}
                  {it.widgets?.length > 0 && (
                    <ul className="ml-6 mt-1 text-xs text-fg-muted space-y-0.5">
                      {it.widgets.map((w, j) => (
                        <li key={j}>{w.type}{w.title ? ` “${w.title}”` : ''}</li>
                      ))}
                    </ul>
                  )}
                  {it.menu?.added?.length > 0 && (
                    <ul className="ml-6 mt-1 text-xs text-fg-muted space-y-0.5">
                      {it.menu.added.map((m, j) => <li key={j}>{m.section} › {m.label}</li>)}
                    </ul>
                  )}
                </li>
              );
            })}
          </ul>
          {dropped.length > 0 && (
            <p className="mt-3 text-2xs flex items-start gap-1 text-fg-muted">
              <AlertTriangle size={12} style={{ color: ACCENT, flexShrink: 0, marginTop: 1 }} />
              {dropped.length} part(s) of the request were left out by validation and will not be applied.
            </p>
          )}
        </Card>

        {highRisk && (status === 'proposed' || again) && (
          <Card title="Impact — what this does to data">
            <ImpactBody impact={impact?.impact} err={impactErr} />
          </Card>
        )}

        <ProposalPreviews ops={ops} description={served ? row.description : null} status={status}
                          tables={tables} user={user} setPreviewMode={setPreviewMode} />

        <ProposalDecision
          row={row} ops={ops} busy={busy} error={error} setError={setError}
          previewing={previewing} highRisk={highRisk} switchOff={switchOff} impact={impact}
          objectName={objectName} nameOk={nameOk} typed={typed} setTyped={setTyped}
          rejecting={rejecting} setRejecting={setRejecting} reason={reason} setReason={setReason}
          checked={checked} setChecked={setChecked}
          onApply={onApply} onApplyRest={onApplyRest} onReject={onReject} onUndo={onUndo} onRelease={onRelease} onApprove={onApprove}
          downloadBackup={downloadBackup} />

        <Card>
          <details data-proposal-json>
            <summary className="text-xs text-fg-muted cursor-pointer">Technical details</summary>
            <pre className="mt-2 text-2xs overflow-x-auto p-2 rounded-lg"
                 style={{ background: 'var(--surface-2, #f8fafc)', maxHeight: 360 }}>
              {JSON.stringify({ ops, dropped }, null, 2)}
            </pre>
          </details>
        </Card>
      </div>
    </div>
  );
}
