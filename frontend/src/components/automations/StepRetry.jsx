// SPDX-License-Identifier: AGPL-3.0-or-later
// components/automations/StepRetry.jsx -- T2733: "If this step fails", under the settings
// of a step. Kept on the step itself (like its name) and saved at once. node.retry comes
// from backend/automation_retry.py; it is missing where the server cannot try again.
import { Select } from '../FieldPrimitives';
import { labelCls } from './StepCards';

const TIMES = [{ value: '0', label: 'Stop the run' },
  ...[1, 2, 3, 4, 5].map(n => ({ value: String(n), label: n === 1 ? 'Try 1 more time' : `Try up to ${n} more times` }))];
const ANSWERS = [
  { value: 'none', label: 'Only when there is no answer' },
  { value: 'busy', label: 'Also when the server is busy (429, 500 and above)' },
  { value: 'error', label: 'Also on every error answer (400 and above)' },
];

export default function StepRetry({ node, isMail, busy, onSave }) {
  const retry = node?.retry;
  if (!retry || !onSave) return null;
  const hasAnswer = node.type === 'http_request';
  const save = (patch) => {
    const times = patch.times ?? retry.times;
    // switched on for a step that calls an address: a busy server is the usual reason
    const answers = patch.answers ?? (hasAnswer && !retry.times && retry.answers === 'none' ? 'busy' : undefined);
    onSave(node.id, times && answers ? { times, answers } : { times });
  };
  return (
    <div className="mt-3 pt-3 border-t border-line space-y-2.5">
      <div>
        <label className={labelCls}>If this step fails</label>
        <Select density="form" className="w-full" value={String(retry.times)} disabled={busy}
          onChange={v => save({ times: Number(v) })} options={TIMES} />
      </div>
      {retry.times > 0 && hasAnswer && (
        <div>
          <label className={labelCls}>Try again when</label>
          <Select density="form" className="w-full" value={retry.answers} disabled={busy}
            onChange={v => v !== 'custom' && save({ answers: v })}
            options={retry.answers === 'custom' ? [...ANSWERS, { value: 'custom', label: 'Own condition, set in Baserow' }] : ANSWERS} />
        </div>
      )}
      {retry.times > 0 && (
        <p className="text-2xs text-fg-muted">
          The waits between the tries are 1, 1, 2, 3 and 6 seconds and cannot be changed. If the last try fails too, the run stops.
          {hasAnswer && !isMail && ' A request that got no answer may still have been carried out: use this for calls that may arrive twice.'}
        </p>
      )}
    </div>
  );
}
