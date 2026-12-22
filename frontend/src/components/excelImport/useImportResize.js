// SPDX-License-Identifier: AGPL-3.0-or-later
// components/excelImport/useImportResize.js -- moved out of ExcelImportModal (T2440, size cap)
import { useRef } from 'react';
import useModalResize from '../../hooks/useModalResize';

// T2079: bottom-right corner resize like every other modal (useModalResize).
// The mapping list and the review grid keep fixed caps of their own, so the
// extra height the user drags in is handed to them as --import-grow (0 while
// the box is untouched); the base is the box height at the first drag.
export default function useImportResize() {
  const { boxRef, size, sizeStyle, startResize } = useModalResize({ minW: 520, minH: 300 });
  const baseH = useRef(null);
  const onGrip = (e) => {
    if (baseH.current == null && boxRef.current) baseH.current = boxRef.current.getBoundingClientRect().height;
    startResize(e);
  };
  const grow = size.h && baseH.current ? Math.max(0, size.h - baseH.current) : 0;
  return { boxRef, onGrip, boxStyle: { ...(sizeStyle || {}), '--import-grow': `${grow}px` } };
}

// T2440: `canCreateFields` offers "+ Create field" for columns without one (the
// host passes the schema-edit capability; the SERVER re-checks on every create).
// `newTable` ({appId}) turns the modal into "New table -> From file": no target
// table yet, every column is a new field, and `onTableCreated(table)` tells the
// host where the rows went.
