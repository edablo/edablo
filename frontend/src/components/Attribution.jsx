// SPDX-License-Identifier: AGPL-3.0-or-later
// components/Attribution.jsx -- "Built on edablo by EDAB Automation", website, source and
// licence links (T2368, T2389). Small on purpose; shown in Settings > About, under the
// sign-in card and, when the server says so (edablo_mode.form_attribution), under a public form.
// The sentence itself is not translated: NOTICE quotes it word for word.
import { useTranslation } from 'react-i18next';
import { ATTRIBUTION_AUTHOR, LICENSE_URL, PROJECT_URL, SOURCE_URL, WEBSITE_URL } from '../config/attribution';

const link = { target: '_blank', rel: 'noopener noreferrer', className: 'underline-offset-2 hover:underline' };

export default function Attribution({ className = '' }) {
  const { t } = useTranslation('settings');
  return (
    <p className={`text-2xs text-fg-muted ${className}`} data-testid="attribution">
      Built on <a href={PROJECT_URL} {...link}>edablo</a> by {ATTRIBUTION_AUTHOR}
      {' · '}<a href={WEBSITE_URL} {...link}>{t('about.website')}</a>
      {' · '}<a href={SOURCE_URL} {...link}>{t('about.sourceCode')}</a>
      {' · '}<a href={LICENSE_URL} {...link}>{t('about.licence')}</a>
    </p>
  );
}
