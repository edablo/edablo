// SPDX-License-Identifier: AGPL-3.0-or-later
// context/PageIdContext.js
// Provides current pageId to any widget deep in the tree
// without prop drilling.
import { createContext } from 'react';
export const PageIdContext = createContext(null);
