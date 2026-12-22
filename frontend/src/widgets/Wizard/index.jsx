// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Wizard/index.jsx
// T1306: Multi-step form -- a record form of one table, embedded on a page,
// one SECTION per step. Nothing here is a second form engine: it is the very
// RecordFormModal a "+ New" button opens, rendered inline (no overlay) in
// wizard mode (step bar, Back / Next, per-step required check, submit on the
// last step). The designer shapes the steps in the layouts and forms manager
// -- each section of the form is one step, its title the step's name.
//
// config keys: tableId, formId ('' = the table's default form), plus the
//   CommonFields chrome. T1468: the form's own title bar is kept ONLY when this
//   widget shows no title of its own -- otherwise the two named the same thing
//   twice, above a step header that named it a third time.

import { useContext } from 'react';
import { PageIdContext } from '../../context/PageIdContext';
import RecordFormModal from '../../components/RecordFormModal';
import WidgetHeader from '../../components/WidgetHeader';
import { HEADING_SIZE } from '../../utils/textSizes';
import { ListChecks } from 'lucide-react';
import { useTranslation } from 'react-i18next';   // T1447
import { ViewState } from '../../components/WidgetStates';   // T1491: one empty/loading box, not twenty-two copies

export default function WizardWidget({ config = {}, widgetId = null }) {
  // T1639: pageId comes from the CONTEXT, exactly as in Timeline, ListView and
  // TableGrid. It was a prop with a null default for one commit -- and nothing
  // passes it, because InterfaceCanvas does not mention pageId at all, so every
  // wizard submit would have been refused. Adding a parameter to a signature
  // does not make a parent supply it (KL-881, from the other side).
  const pageId = useContext(PageIdContext);
  const { t } = useTranslation('common');   // T1447
  const {
    tableId, formId = '',
    title = '', titleMode = 'visible', titleIcon = null, headingSize = 'sm', align = 'left',
    description = '', descriptionMode = 'visible', descriptionIcon = null,
  } = config;
  const hasHeader = (titleMode !== 'off' && title) || (descriptionMode !== 'off' && description);
  return (
    <div className="h-full flex flex-col overflow-hidden bg-surface">
      {hasHeader && (
        <div className="px-2.5 pt-2 shrink-0">
          <WidgetHeader title={title} titleMode={titleMode} titleIcon={titleIcon}
            description={description} descriptionMode={descriptionMode} descriptionIcon={descriptionIcon}
            align={align} titleClassName={'font-semibold text-fg leading-tight whitespace-pre-wrap ' + (HEADING_SIZE[headingSize] ?? 'text-sm')} />
        </div>
      )}
      <div className="flex-1 min-h-0">
        {tableId
          ? <RecordFormModal key={String(tableId) + ':' + String(formId)} tableId={Number(tableId)} formId={formId || null} inline wizard printWidgetId={widgetId} pageId={pageId} widgetId={widgetId} hideTitleBar={hasHeader} />   /* T1639 */
          : <ViewState><ListChecks size={16} className="mr-1.5" />{t('wizard.setupEmpty')}</ViewState>}
      </div>
    </div>
  );
}
