// SPDX-License-Identifier: AGPL-3.0-or-later
// components/TemplateEntryButton.jsx — T1542 / T2294: the "From template" entry
// in the Sidebar Setup header.
//
// Since T2294 this button applies nothing itself: it opens the ONE template
// gallery (components/templates/TemplateGallery.jsx), the same one the Start
// screen opens. There used to be a second, smaller picker here that knew how to
// apply a page template into the setup's in-memory draft; two places that apply
// a template are two places that drift.
//
// WHY IT CLOSES THE SETUP FIRST. The gallery's apply writes the draft menu on
// the server (the page and its menu entry in one request). The Sidebar Setup
// holds its own copy of that menu and saves it on close -- left open, it would
// either be refused as stale or, worse, be the stale copy the reader keeps
// looking at. So the setup saves and closes (`onBeforeOpen` = its ordinary
// close), THEN the gallery opens.
import { useTranslation } from 'react-i18next';
import { LayoutTemplate } from 'lucide-react';
import { openTemplateGallery } from './templates/TemplateGallery';

export default function TemplateEntryButton({ onBeforeOpen }) {
  const { t } = useTranslation('templates');
  const open = async () => {
    await onBeforeOpen?.();
    openTemplateGallery();
  };
  return (
    <button onClick={open} title={t('start.entryTitle')} data-tour="template"
      className="flex items-center gap-1.5 rounded-lg border border-line px-2 py-1 text-xs text-fg-2 hover:border-accent hover:text-fg">
      <LayoutTemplate size={14} /> {t('start.entry')}
    </button>
  );
}
