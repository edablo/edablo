// SPDX-License-Identifier: AGPL-3.0-or-later
// components/automations/StepCardBody.jsx — T1057.
// Which card edits which step. The Steps view and the Graph side panel each had
// their own copy of this chain; a new step type now has one place to go. The
// router is not here: its branches are drawn by the two views themselves.
import { Info } from 'lucide-react';
import { HttpCard, RowActionCard, ReadRowsCard, AggregateCard, EmailCard,
  EdabloEmailCard, IteratorCard } from './StepCards';
import AICard from './AiCard';
import StepRetry from './StepRetry';   // T2733
import { BatchRowsCard, CsvCard, StartWorkflowCard } from './NewStepCards';

// By the DRAFT's kind, not the node's: a mail step is an http_request underneath
// and only the draft knows it is mail (T1746).
const CARDS = {
  edablomail: EdabloEmailCard, http: HttpCard, row: RowActionCard, read: ReadRowsCard,
  ai: AICard, agg: AggregateCard, email: EmailCard, iter: IteratorCard,
  batch: BatchRowsCard, csv: CsvCard, start: StartWorkflowCard,
};

export default function StepCardBody({ node, draft, set, tables, fieldsByTable, vars, listSources, fileSources, workflowId, aiModels, busy, onRetry }) {
  const Card = draft ? CARDS[draft.kind] : null;
  const retry = <StepRetry node={node} isMail={draft?.kind === 'edablomail'} busy={busy} onSave={onRetry} />;
  if (!Card) {
    return (
      <>
      <div className="flex items-start gap-2 text-xs text-fg-faint">
        <Info size={14} className="mt-0.5 shrink-0" />
        <span>This block type is configured in Baserow ({String(node?.type || '')}). It is kept exactly as-is and still runs.</span>
      </div>
      {retry}
      </>
    );
  }
  return (
    <>
    <Card draft={draft} set={set} tables={tables} vars={vars}
      fields={fieldsByTable[String(draft.tableId)] || null}
      listSources={listSources} fileSources={fileSources} workflowId={workflowId} {...(draft.kind === 'ai' ? { aiModels } : {})} />
    {retry}
    </>
  );
}
