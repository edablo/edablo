// SPDX-License-Identifier: AGPL-3.0-or-later
// components/UpdateHow.jsx (T2711) -- how this installation is updated, for the notice at the
// top and Settings > About. A one-file installation gets its line, to copy as it is.
import { useTranslation } from 'react-i18next';
import { ONE_FILE_UPDATE } from '../utils/updateCommand';

export default function UpdateHow({ oneFile }) {
  const { t } = useTranslation('common');
  if (!oneFile) return t('update.how');
  return (
    <>
      {t('update.howOneFile')}{' '}
      <code data-update-command="1" className="block select-all break-all font-mono text-2xs">{ONE_FILE_UPDATE}</code>
    </>
  );
}
