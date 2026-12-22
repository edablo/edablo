// SPDX-License-Identifier: AGPL-3.0-or-later
// context/RecordReadContext.js -- T2405
// The page/widget a record view READS its row through (the host table widget
// that opened it). A silent formula button sends them with its fire-url call so
// the server reads the cell the same way the record view did -- a role whose
// access to the table comes only through that widget is otherwise refused.
// NOT the row itself: a nested surface (linked rows) shows OTHER tables' rows.
import { createContext } from 'react';
export const RecordReadContext = createContext({ pageId: null, widgetId: null });
