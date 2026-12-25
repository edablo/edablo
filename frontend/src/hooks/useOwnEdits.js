// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/useOwnEdits.js -- T2596: utils/ownEdits.js for a component. `onLate` is always the one of the last render.
import { useEffect, useRef, useState } from 'react';
import { pendingRowWrites } from '../api/baserow';
import { createOwnEdits } from '../utils/ownEdits';

export function useOwnEdits(onLate) {
  const lateRef = useRef(onLate);
  useEffect(() => { lateRef.current = onLate; });
  const [own] = useState(() => createOwnEdits({ onLate: (keys) => lateRef.current(keys), writing: () => pendingRowWrites() > 0 }));
  useEffect(() => () => own.clear(), [own]);
  return own;
}
