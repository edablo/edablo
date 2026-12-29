// SPDX-License-Identifier: AGPL-3.0-or-later
// components/useKeyNotice.jsx -- T2703: after a change in Workspace → Users, the
// automations the owner has to publish are named in a box that stays until read.
import { useState } from 'react';
import ConfirmDialog from './ConfirmDialog';
import { keyNotice } from '../utils/automationKeyNotice';

export default function useKeyNotice(onDone, setBusy) {
  const [notice, setNotice] = useState('');
  const finish = (answers) => {
    const text = keyNotice(answers);
    if (text) { setBusy(false); setNotice(text); } else onDone();
  };
  // The box stands inside the user's modal: a press in it must not close that one.
  const noticeDialog = notice && (
    <div onMouseDown={e => e.stopPropagation()}>
      <ConfirmDialog message={notice} onConfirm={onDone} onCancel={onDone} confirmLabel="OK" />
    </div>
  );
  return { finish, noticeDialog };
}
