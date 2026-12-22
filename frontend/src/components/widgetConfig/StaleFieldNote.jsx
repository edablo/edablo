// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/StaleFieldNote.jsx
// T68: amber tombstone shown inside a view-config field picker when the field it
// points at is no longer a live field of the required kind (deleted, or its type
// changed away from what the picker needs). The caller owns the dead-state test
// (a field is "dead" when its stored id is absent from the picker's current,
// type-filtered option list); this component only renders the notice + an
// optional Clear action. `label` is the denormalized last-known field name
// stamped at save time -- absent on configs saved before stamping, hence the
// "a field" fallback. Single source so kanban / calendar / chart stay identical.
// i18n (T34 S2): builder-tenant chrome, namespace 'wcp'. `reason` stays a free-form
// prop for callers that pass a custom (already-translated) explanation; only the
// DEFAULT reason is translated here.
import { AlertTriangle } from "lucide-react";
import { useTranslation, Trans } from "react-i18next";

export default function StaleFieldNote({ label, reason, onClear }) {
  const { t } = useTranslation('wcp');
  const resolvedReason = reason ?? t('staleField.defaultReason');
  return (
    <div className="mt-1.5 flex items-start gap-1.5 rounded-lg border border-amber-200 bg-amber-50 px-2 py-1.5 text-xs text-amber-700">
      <AlertTriangle size={12} className="mt-0.5 shrink-0" />
      <div className="space-y-1">
        <div>
          <Trans t={t} i18nKey="staleField.body" values={{ label: label || t('staleField.aField'), reason: resolvedReason }} components={{ bold: <span className="font-medium" /> }} />
        </div>
        {onClear && (
          <button onClick={onClear} className="font-medium underline hover:text-amber-900">{t('staleField.clear')}</button>
        )}
      </div>
    </div>
  );
}
